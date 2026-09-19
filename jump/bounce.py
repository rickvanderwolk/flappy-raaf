"""Van afstand tot het doek naar landingen en sprongen.

De sensor ligt onder de trampoline en meet steeds hoe ver het doek weg is.
Daar halen we uit:

  rustafstand   waar het doek hangt als er niemand op staat
  diepte        hoeveel cm het doek daar nu onder hangt
  Bounce        het diepste punt van een landing: het doek veert terug en je
                wordt gelanceerd. Draagt mee hoe diep het ging.
  Takeoff       je komt los van het doek.
  Flight        een hele sprong, van loskomen tot weer landen. De vluchttijd
                zegt precies hoe hoog je was, en dat hangt niet af van hoe
                zwaar je bent of hoe slap het doek is.
  standing      er staat iemand stil op het doek.

Vrij van pygame en GPIO, zodat het los te testen is.
"""

from collections import deque

G = 981.0   # cm/s^2


def median(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else None


class Sample:
    __slots__ = ("t", "value")

    def __init__(self, t, value):
        self.t = t
        self.value = value


class Bounce:
    """Het diepste punt van een landing.

    t is wanneer het gezien werd: pas als het doek alweer wat terugveert.
    bottom is wanneer het doek echt het diepst was, een meting of twee eerder.
    from_air: je kwam uit de lucht, dus je zet nu af voor een volgende sprong.
    Zo niet, dan stapte je op, of verplaats je je gewicht terwijl je stilstaat.
    """

    __slots__ = ("t", "depth", "bottom", "from_air")

    def __init__(self, t, depth, bottom=None, from_air=True):
        self.t = t
        self.depth = depth
        self.bottom = t if bottom is None else bottom
        self.from_air = from_air

    def __repr__(self):
        return "Bounce(t=%.3f, depth=%.1f, bottom=%.3f)" % (self.t, self.depth, self.bottom)


class Takeoff:
    """Je komt los van het doek.

    from_standing: je stond stil, of stapte net op, en zette vanuit stilstand
    af. Die eerste sprong is een aanloopje, geen bedoeling om te zakken.
    """

    __slots__ = ("t", "speed", "from_standing")

    def __init__(self, t, speed, from_standing=False):
        self.t = t
        self.speed = speed
        self.from_standing = from_standing


class Flight:
    """Een sprong: loskomen op takeoff, weer landen op landing (seconden).

    depth is hoe diep de afzet ging waarmee deze sprong begon, speed hoe snel
    het doek vlak voor het loskomen omhoog kwam (cm/s). Met die snelheid ga
    je de lucht in: h = v^2 / 2g. Alleen gemeten, nog niet gebruikt.
    from_standing: zie Takeoff.
    """

    __slots__ = ("takeoff", "landing", "depth", "speed", "from_standing")

    def __init__(self, takeoff, landing, depth, speed=None, from_standing=False):
        self.takeoff = takeoff
        self.landing = landing
        self.depth = depth
        self.speed = speed
        self.from_standing = from_standing

    @property
    def duration(self):
        return self.landing - self.takeoff

    @property
    def height(self):
        # Omhoog en omlaag duren elk de helft: h = g/2 * (t/2)^2
        return G * self.duration ** 2 / 8.0

    def __repr__(self):
        return "Flight(%.2fs, %.1f cm hoog, afzet %.1f cm)" % (
            self.duration, self.height, self.depth)


def _zero_crossing(before, after):
    """Waar komt de lijn door deze twee metingen op diepte 0 uit?

    Op 30 metingen per seconde zit er 33 ms tussen, en 33 ms op een vlucht van
    een halve seconde scheelt al 13% in spronghoogte. Dus rekenen we terug naar
    het moment dat het doek door zijn rustpunt ging, maar nooit verder dan een
    meting voorbij de twee punten.
    """
    (t1, d1), (t2, d2) = before, after
    if d1 == d2:
        return t2
    t = t1 - d1 * (t2 - t1) / (d2 - d1)
    span = t2 - t1
    return max(t1 - span, min(t2 + span, t))


class BounceTracker:
    """Volgt het doek en meldt landingen (Bounce) en sprongen (Flight).

    Alles wat per trampoline verschilt stelt hij zelf bij: waar het doek in
    rust hangt, en hoe hard het natrilt. Wat vast staat zijn drie drempels in
    cm, en die hangen alleen af van hoe onrustig de sensor meet:

    contact_cm     dieper dan dit staat er iemand op het doek
    release_cm     binnen dit stuk van de rustafstand is het doek weer vrij.
                   Ook: zoveel moet het terugveren voor het diepste punt telt.
    min_bounce_cm  ondieper is nooit een landing
    """

    MAX_FLIGHT_S = 1.1      # 1.5 m hoog; langer is een gemiste landing of eraf gestapt
    REST_WINDOW_S = 10.0    # hierover bepalen we waar het doek in rust hangt
    SPIKE_CM = 8.0          # een losse meting die zoveel van allebei zijn buren afwijkt
    VIBRATION_S = 0.3       # natrillen komt binnen zoveel na het loskomen
    VIBRATION_SHARE = 0.4   # en blijft ondieper dan dit deel van de afzet
    HISTORY = 5             # zoveel laatste metingen bewaren we voor het loskomen
    STILL = 4               # zoveel metingen binnen release_cm: je staat stil
    STANDING_REST_S = 30.0  # zo lang telt stilstaan niet mee voor de rustafstand
    REST_MIN_SAMPLES = 150  # en de rust wordt nooit over minder metingen bepaald

    def __init__(self, contact_cm=3.0, release_cm=1.5, min_bounce_cm=4.0):
        self.contact_cm = float(contact_cm)
        self.release_cm = min(float(release_cm), self.contact_cm * 0.9)
        self.min_bounce_cm = max(float(min_bounce_cm), self.contact_cm)

        self.baseline = None
        self.depth = 0.0
        self.on_mat = False
        self.last_bounce = None
        self.last_flight = None
        self.landings = deque(maxlen=50)
        self.spikes = 0             # weggegooide uitschieters
        self.rejected = 0           # weggegooide sprongen die te lang duurden

        self._held = None           # een meting wacht op zijn opvolger (uitschieters)
        self._accepted = None
        self._recent = deque()      # (t, afstand) over REST_WINDOW_S
        self._farther = []          # opeenvolgende metingen verder weg dan rust

        self._hist = deque(maxlen=self.HISTORY)   # laatste metingen als (t, diepte)
        self._before = None         # laatste meting voor het doek inzakte
        self._entry = None          # eerste meting op het doek
        self._touch_t = None        # wanneer het doek begon in te zakken
        self._peak = 0.0
        self._peak_t = None
        self._landed = False        # deze indruk is diep genoeg voor een landing
        self._from_air = False      # en je kwam uit de lucht, niet opgestapt
        self._stood = False         # je stond even stil in deze indruk
        self._bottom_sent = False
        self._takeoff = None        # (tijd, afzetdiepte, snelheid, vanuit stilstand)
        self._free_t = None         # laatste meting waarop het doek zeker vrij hing
        self.standing = False       # er staat nu iemand stil op het doek
        self._standing_since = None

    def feed(self, samples):
        """Verwerk metingen (cm tot het doek), geef Bounce en Flight terug.

        Een meting die ver van de vorige ligt, wacht op de volgende: is het een
        verdwaalde echo, of beweegt het doek echt zo snel? Een verdwaalde echo
        die als landing telt kost je een sprong van de raaf. Een meting dicht
        bij de vorige kan nooit zo'n uitschieter zijn, en telt meteen. Dat
        scheelt bij bijna elke meting 33 ms.
        """
        events = []
        for sample in samples:
            held, self._held = self._held, None
            if held is not None:
                if self._is_spike(held, sample):
                    self.spikes += 1
                else:
                    self._accept(held, events)
            if self._accepted is not None and self._close_to_accepted(sample):
                self._accept(sample, events)
            else:
                self._held = sample
        return events

    def _accept(self, sample, events):
        self._accepted = sample
        self._feed_one(sample.t, sample.value, events)

    def _close_to_accepted(self, sample):
        before = self._accepted
        return abs(sample.value - before.value) <= self.SPIKE_CM + 150.0 * (sample.t - before.t)

    def _is_spike(self, sample, after):
        before = self._accepted
        if before is None:
            return False
        rise = sample.value - before.value
        fall = sample.value - after.value
        # Bij een gemiste meting ertussen mag het doek verder bewogen hebben
        gap = max(sample.t - before.t, after.t - sample.t)
        limit = self.SPIKE_CM + 150.0 * gap
        return abs(rise) > limit and abs(fall) > limit and (rise > 0) == (fall > 0)

    def _feed_one(self, t, value, events):
        if self.baseline is None:
            self.baseline = value
        self._track_rest(t, value)

        depth = self.baseline - value
        now = (t, depth)
        prev = self._hist[-1] if self._hist else None
        self._hist.append(now)
        self.depth = depth
        self._track_standing(t)

        if not self.on_mat:
            if depth <= self.release_cm:
                self._free_t = t
            if depth < self.contact_cm:
                return
            self.on_mat = True
            self._before, self._entry = prev, now
            self._touch_t = None
            self._peak, self._peak_t = depth, t
            self._landed = False
            self._from_air = False
            self._stood = False
            self._bottom_sent = False
        elif self._touch_t is None:
            self._touch_t = self._estimate_touch(now)

        if depth > self._peak:
            self._peak, self._peak_t = depth, t
        leaving = depth <= self.release_cm
        if leaving and self._touch_t is None:
            self._touch_t = self._estimate_touch(None)

        if not self._landed and self._touch_t is not None and self._peak >= self._landing_depth():
            # Pas nu weten we zeker dat het een landing is en geen natrillen.
            # Het moment van landen is wel al eerder: toen het doek begon te zakken.
            self._landed = True
            self.landings.append(self._touch_t)
            if self._takeoff is not None:
                takeoff_t, takeoff_depth, speed, from_standing = self._takeoff
                flight = Flight(takeoff_t, self._touch_t, takeoff_depth, speed, from_standing)
                if flight.duration > self.MAX_FLIGHT_S:
                    self.rejected += 1
                else:
                    self.last_flight = flight
                    self._from_air = True
                    events.append(flight)
            self._takeoff = None

        if self._landed and not self._bottom_sent and depth <= self._peak - self.release_cm:
            self._emit_bottom(t, events)

        if leaving:
            self.on_mat = False
            if self._landed:
                if not self._bottom_sent:
                    self._emit_bottom(t, events)
                takeoff, speed = self._estimate_takeoff()
                from_standing = self._stood or not self._from_air
                self._takeoff = (takeoff, self._peak, speed, from_standing)
                events.append(Takeoff(takeoff, speed, from_standing))

    def _landing_depth(self):
        """Hoe diep moet het doek nu zakken om als landing te tellen?

        Na een lancering trilt het doek na. Hoe hard verschilt per trampoline,
        dus geen vaste drempel, maar een verhouding: vlak na het loskomen telt
        alleen een indruk die in de buurt komt van de afzet. Een echte landing
        die zo snel komt is een klein hupje, en ook dat drukt het doek nog
        ruim half zo diep in als een gewone afzet.
        """
        if self._takeoff is not None and self._touch_t - self._takeoff[0] < self.VIBRATION_S:
            return max(self.min_bounce_cm, self.VIBRATION_SHARE * self._takeoff[1])
        return self.min_bounce_cm

    def _shift_baseline(self, rest):
        """Nieuwe rustafstand, en alle onthouden diepten schuiven mee."""
        shift = rest - self.baseline
        self.baseline = rest
        self.depth += shift
        self._peak += shift
        self._hist = deque(((t, d + shift) for t, d in self._hist), maxlen=self.HISTORY)
        for name in ("_before", "_entry"):
            point = getattr(self, name)
            if point is not None:
                setattr(self, name, (point[0], point[1] + shift))

    def _track_rest(self, t, value):
        """Waar hangt het doek als er niemand op staat?

        Het doek kan wel ingedrukt worden, maar nooit lang verder weg hangen dan
        in rust. Dus is rust het verste stuk van de laatste tien seconden: het
        80e percentiel. Tijdens het springen hangt het doek zeker een vijfde
        van de tijd vrij, dus dat klopt ook dan. Zo loopt de rust mee als de
        sensor verschuift of langzaam wegzakt, zonder er ooit naar te vragen.

        Iemand die stilstaat telt niet mee, anders is dat na acht seconden de
        rust: wie daarna gaat springen, wordt verkeerd gemeten. Staat er langer
        dan STANDING_REST_S iets stil, dan is het geen mens maar is de sensor
        verschoven, en telt het wel.

        Hing het doek toch verder weg dan rust (bijvoorbeeld omdat er bij het
        opstarten al iemand op stond), dan is er de tweede regel: een derde
        seconde verder weg dan rust betekent dat de rust niet klopte.
        """
        if self.standing and t - self._standing_since < self.STANDING_REST_S:
            return
        self._recent.append((t, value))
        # Nooit minder dan REST_MIN_SAMPLES: na een tijd stilstaan zijn de
        # oude metingen op tijd verlopen, en dan zou die ene meting waarop
        # iemand even niet stil leek te staan de rust bepalen.
        while len(self._recent) > self.REST_MIN_SAMPLES and \
                t - self._recent[0][0] > self.REST_WINDOW_S:
            self._recent.popleft()

        if value > self.baseline + self.release_cm:
            self._farther.append(value)
            if len(self._farther) >= 10:
                self._shift_baseline(median(self._farther))
                self._farther = []
                # Wat ervoor zat was de verkeerde rust: niet meer meetellen,
                # anders trekt het percentiel hem meteen weer terug.
                self._recent = deque(list(self._recent)[-10:])
            return
        self._farther = []

        values = sorted(v for _, v in self._recent)
        rest = values[int(0.8 * (len(values) - 1))]
        if abs(rest - self.baseline) > 0.5:
            self._shift_baseline(rest)

    # Het landen en loskomen schatten we uit metingen OP het doek. Die aan de
    # kant van de vlucht zeggen niets: daar hangt het doek gewoon stil, en een
    # lijn van zo'n meting naar de eerste op het doek legt de landing tot een
    # hele meting te vroeg. Dat kostte in de simulatie 9% spronghoogte.

    def _estimate_touch(self, after):
        (entry_t, entry_d), before = self._entry, self._before
        if after is not None and after[1] > entry_d:
            touch = _zero_crossing(self._entry, after)
        elif before is not None:
            touch = _zero_crossing(before, self._entry)
        else:
            touch = entry_t
        if before is not None:
            touch = max(touch, before[0])
        return min(touch, entry_t)

    def _estimate_takeoff(self):
        """(wanneer je loskwam, hoe snel het doek toen omhoog ging in cm/s).

        Uit het laatste stuk waarin het doek met jou erop omhoog kwam: twee
        metingen die allebei nog op het doek zaten. Vlak na het loskomen trilt
        het doek na, en kan het een meting of twee net boven release_cm blijven
        hangen. Wie daaruit rekent legt het loskomen tot 66 ms te laat: de
        sprong lijkt een kwart lager, en de snelheid bijna nul.
        """
        points = list(self._hist)
        last = points[-1]
        for a, b in reversed(list(zip(points, points[1:]))):
            if a[1] >= self.contact_cm and self.release_cm < b[1] < a[1]:
                takeoff = _zero_crossing(a, b)
                speed = (a[1] - b[1]) / (b[0] - a[0])
                return max(b[0], min(last[0], takeoff)), speed
        # Nooit duidelijk omhoog gezien (bijvoorbeeld van het doek gestapt)
        prev = points[-2] if len(points) > 1 else last
        return max(prev[0], min(last[0], _zero_crossing(prev, last))), 0.0

    def in_flight(self):
        """(loskomen, zo lang al in de lucht) tijdens een sprong, anders None.

        Alleen tot de laatste meting waarop het doek zeker vrij hing: wat
        daarna komt kan al een landing zijn. Zo is het een ondergrens voor de
        vluchttijd, op de paar ms na die het doek over de eerste 1.5 cm doet.
        """
        if self.on_mat or self._takeoff is None or self._free_t is None:
            return None
        takeoff = self._takeoff[0]
        airtime = self._free_t - takeoff
        if airtime > self.MAX_FLIGHT_S:
            return None      # eraf gestapt, of een gemiste landing
        return takeoff, max(0.0, airtime)

    def _track_standing(self, t):
        """Staat er iemand stil op het doek? Een paar metingen vlak bij elkaar.

        Onderin een sprong staat het doek ook even bijna stil, maar vier
        metingen (een tiende seconde) is daar te lang voor. Op een stug doek
        zakt iemand die stilstaat maar net verder dan contact_cm: daarom telt
        het gemiddelde, niet elke meting. Een verschoven sensor waardoor het
        vrije doek net boven release_cm hangt, is zo geen stilstaand mens.
        """
        depths = [d for _, d in self._hist][-self.STILL:]
        still = (self.on_mat and len(depths) == self.STILL
                 and sum(depths) / self.STILL >= self.contact_cm
                 and max(depths) - min(depths) <= self.release_cm)
        # Sinds wanneer je stilstaat, zolang je op het doek blijft: even
        # bewegen zet die klok niet terug.
        if not self.on_mat:
            self._standing_since = None
        elif still and self._standing_since is None:
            self._standing_since = t
        self.standing = still
        if still:
            self._stood = True

    @property
    def empty(self):
        """Er staat niemand op het doek, en er is ook niemand midden in een sprong."""
        return not self.on_mat and self.in_flight() is None

    def _emit_bottom(self, t, events):
        self._bottom_sent = True
        self.last_bounce = Bounce(t, self._peak, self._peak_t, self._from_air)
        events.append(self.last_bounce)

    def jumps_per_minute(self, now, window=10.0):
        recent = [t for t in self.landings if now - t <= window]
        return len(recent) * 60.0 / window


def make_tracker(config):
    return BounceTracker(
        contact_cm=config.get("detection.contact_cm", 3.0),
        release_cm=config.get("detection.release_cm", 1.5),
        min_bounce_cm=config.get("detection.min_bounce_cm", 4.0),
    )
