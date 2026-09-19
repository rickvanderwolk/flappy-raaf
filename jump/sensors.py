"""Invoer: een ultrasoon afstandssensor onder het doek, of een gesimuleerde springer.

Allebei leveren ze hetzelfde op: Samples met de afstand tot het doek in cm, in
een thread-veilige buffer die je met drain() ophaalt. De BounceTracker maakt
daar landingen en sprongen van.
"""

import math
import random
import sys
import threading
import time

from .bounce import G, Sample


class Sensor:
    name = "sensor"
    detail = ""

    def __init__(self):
        self._lock = threading.Lock()
        self._buffer = []
        self._running = False
        self._thread = None
        self.distance = None      # laatste geldige meting in cm
        self.pings = 0
        self.misses = 0           # geen echo, of buiten bereik
        self.error = None         # laatste fout bij het meten, voor de monitor
        self.open_error = None    # waarom de sensor niet start, als dat zo is
        self._last_valid = 0.0

    def start(self):
        self._running = True
        self._last_valid = time.monotonic()

    @property
    def problem(self):
        """Wat er mis is, in een zin voor op het scherm. None als alles werkt."""
        if self.open_error:
            return self.open_error
        if self._running and time.monotonic() - self._last_valid > 2.0:
            return "de sensor ziet het doek niet (geen echo)"
        return None

    def stop(self):
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None

    def drain(self):
        with self._lock:
            samples, self._buffer = self._buffer, []
        return samples

    def handle_pygame_event(self, event):
        """Alleen de simulatie doet hier iets mee."""
        return False

    def describe(self):
        return self.name if not self.detail else "%s (%s)" % (self.name, self.detail)

    # -- intern -----------------------------------------------------------

    def _push(self, distance, t):
        self.distance = distance
        self._last_valid = time.monotonic()
        with self._lock:
            self._buffer.append(Sample(t, float(distance)))
            if len(self._buffer) > 5000:
                del self._buffer[:-2000]

    def _run_every(self, interval, measure):
        """Roep measure() aan op een vast ritme.

        measure() geeft (afstand, tijdstip) of None als het niet lukte.
        """
        next_at = time.monotonic()
        while self._running:
            try:
                result = measure()
            except Exception as error:
                # Niet stoppen: een spel dat stil zonder invoer doordraait is
                # erger dan een paar mislukte metingen. Wel een keer melden.
                if self.error is None:
                    print("  ! meten mislukt: %s" % error, file=sys.stderr)
                self.error = error
                result = None
            self.pings += 1
            # Een mislukte meting gooien we weg in plaats van hem door te
            # geven: een uitschieter naar "heel ver" of "heel dichtbij" zou
            # anders als landing tellen.
            if result is None:
                self.misses += 1
            else:
                self._push(*result)
            next_at += interval
            delay = next_at - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_at = time.monotonic()


class UltrasonicSensor(Sensor):
    """HY-SRF05 (of HC-SR04) op de grond onder de trampoline, kijkend naar het doek.

    Meten gaat zo: een korte puls op TRIG, de module stuurt een piep en houdt
    ECHO hoog tot het geluid terug is. Die pulsbreedte is de afstand. Hij moet
    op 0,1 ms nauwkeurig: 1 ms is al 17 cm. Een tijdstip opnemen in Python zelf
    is daar te grof voor, dus nemen we de tijdstempels die gpiozero bij de flank
    meegeeft; met lgpio (standaard op de Pi) komen die uit de kernel.
    """

    name = "ultrasoon"

    # cm/s bij 20 graden. Bij 5 graden is het 3% minder; het spel merkt daar
    # niets van, dat kijkt naar verschillen met de rustafstand en naar tijd.
    SPEED_OF_SOUND = 34300.0

    def __init__(self, trigger_pin=23, echo_pin=24, sample_rate_hz=30,
                 max_distance_cm=200, min_distance_cm=2):
        super().__init__()
        self.trigger_pin = int(trigger_pin)
        self.echo_pin = int(echo_pin)
        # De module wil tussen twee metingen de oude echo's laten uitsterven.
        # Onder een trampoline zijn de afstanden kort, 30 per seconde kan ruim;
        # veel hoger en hij hoort de vorige piep nog terugkaatsen.
        self.sample_rate_hz = max(5, min(60, int(sample_rate_hz)))
        self.max_distance_cm = float(max_distance_cm)
        self.min_distance_cm = float(min_distance_cm)
        # Heen en terug over de maximale afstand, plus marge voor de piep zelf
        self.timeout = 2.0 * self.max_distance_cm / self.SPEED_OF_SOUND + 0.02
        self.detail = "HY-SRF05 trig GPIO%d, echo GPIO%d" % (self.trigger_pin, self.echo_pin)
        self._trigger = None
        self._echo = None
        self._rise = None
        self._fall = None
        self._done = threading.Event()

    def start(self):
        super().start()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        # Lukt openen niet (pinnen bezet, gpiozero ontbreekt), dan blijven we
        # het proberen in plaats van op te geven: stopt de monitor die de
        # pinnen vasthield, dan werkt het spel vanzelf weer.
        while self._running and not self._open():
            for _ in range(20):
                if not self._running:
                    return
                time.sleep(0.1)
        self._run_every(1.0 / self.sample_rate_hz, self._ping)

    def _open(self):
        try:
            from gpiozero import InputDevice, OutputDevice

            self._trigger = OutputDevice(self.trigger_pin, initial_value=False)
            self._echo = InputDevice(self.echo_pin, pull_up=False)
            pin = self._echo.pin
            pin.edges = "both"
            pin.bounce = None
            pin.when_changed = self._on_echo
        except Exception as error:
            self._close_devices()
            message = "sensor start niet: %s" % error
            if "busy" in str(error).lower():
                message += " (draait het spel nog?)"
            self.open_error = message
            return False
        self.open_error = None
        self._last_valid = time.monotonic()
        return True

    def _on_echo(self, ticks, state):
        """Aangeroepen door gpiozero, met de tijdstempel van de flank."""
        if state:
            self._rise = ticks
            self._fall = None
        elif self._rise is not None:
            self._fall = ticks
            self._done.set()

    def _ping(self):
        """Een meting. Geeft (afstand in cm, tijdstip), of None als het niet lukte."""
        # Zonder echo houdt de module ECHO zo'n 30 ms hoog, en zolang negeert
        # hij de trigger. Dan eerst uitwachten.
        echo = self._echo.pin
        wait_until = time.monotonic() + 0.06
        while echo.state and time.monotonic() < wait_until:
            time.sleep(0.002)
        if echo.state:
            return None

        self._rise = None
        self._fall = None
        self._done.clear()
        self._trigger.pin.state = True
        time.sleep(0.00001)                 # minstens 10 us
        self._trigger.pin.state = False
        # De piep vertrekt op de dalende flank van TRIG. Het tijdstip pas hier
        # nemen: time.sleep geeft de GIL vrij, en die terugkrijgen kan een paar
        # ms duren terwijl pygame tekent.
        sent = time.monotonic()

        if not self._done.wait(self.timeout):
            return None
        rise, fall = self._rise, self._fall
        if rise is None or fall is None:
            return None
        seconds = self._echo.pin_factory.ticks_diff(fall, rise)
        distance = seconds * self.SPEED_OF_SOUND / 2.0
        if not self.min_distance_cm <= distance <= self.max_distance_cm:
            return None
        return distance, sent + seconds / 2.0

    def _close_devices(self):
        for device in (self._echo, self._trigger):
            if device is not None:
                try:
                    device.close()
                except Exception:
                    pass
        self._echo = None
        self._trigger = None

    def stop(self):
        super().stop()
        self._close_devices()


class SimulatedSensor(Sensor):
    """Een gesimuleerde springer op een gesimuleerd doek, om zonder trampoline te testen.

    Levert dezelfde afstanden als de echte sensor, met ruis en af en toe een
    mislukte meting, zodat alles erachter precies zo werkt als in het echt.

      spatie     gaan springen / stil blijven staan
      pijl op    hoger springen   (in de monitor: +)
      pijl neer  lager springen   (in de monitor: -)

    Het doek is een veer: tijdens contact beweeg je als een massa aan een veer
    rond je evenwichtsdiepte, in de lucht val je vrij. Een mens past zijn
    spronghoogte niet in een keer aan: elke sprong gaat een deel (adapt) van
    de weg naar de gewenste hoogte, en geen twee sprongen zijn precies even
    hoog (spread: 0.2 is 20% heen of terug).

    Standaard een volwassene op een tuintrampoline. mini() geeft de
    mini-trampoline uit de meting: sensor 28 cm onder het doek, 11 cm hoog
    springen drukt het doek 14 cm in, een normale sprong varieert 9 tot 14 cm,
    en van normaal naar hard ging in een of twee sprongen (11 naar 21 cm).
    """

    name = "simulatie"
    REST = 70.0        # cm van sensor tot doek
    SPRING = 0.05      # c uit h + A = c * A^2: een volwassene op een tuintrampoline

    @classmethod
    def mini(cls, **kwargs):
        kwargs.setdefault("spread", 0.2)
        kwargs.setdefault("adapt", 0.7)
        sim = cls(**kwargs)
        sim.REST, sim.SPRING = 28.0, 0.128
        sim.target_height = 11.0
        return sim

    def __init__(self, source="pygame", sample_rate_hz=30, noise_cm=0.3,
                 miss_rate=0.02, seed=None, spread=0.08, adapt=0.5):
        super().__init__()
        self.spread = float(spread)
        self.adapt = float(adapt)
        self.source = source
        self.sample_rate_hz = int(sample_rate_hz)
        self.noise_cm = float(noise_cm)
        self.miss_rate = float(miss_rate)
        self.random = random.Random(seed)
        self.detail = ("spatie = springen, pijltjes = hoger/lager" if source == "pygame"
                       else "spatie = springen, + en - = hoger/lager")
        self.last_key = None

        self.jumping = False
        self.target_height = 30.0
        self.natril_cm = 1.5           # hoe ver het doek naveert na een lancering
        self.height = 0.0              # hoogte van de sprong waar hij nu mee bezig is
        self.flights = []              # (loskomen, landen, hoogte): de echte waarden
        self._phase = "leeg"           # leeg | staan | contact | vlucht
        self._phase_t = 0.0
        self._clock = 0.0
        self._contact = None
        self._flight_s = 0.0
        self._takeoff_at = 0.0

    # -- besturen ---------------------------------------------------------

    def toggle(self):
        self.jumping = not self.jumping
        if self.jumping and self._phase in ("leeg", "staan"):
            self.height = 5.0
            self._start_contact()

    def higher(self):
        self.target_height = min(150.0, self.target_height * 1.25)

    def lower(self):
        self.target_height = max(3.0, self.target_height / 1.25)

    def handle_pygame_event(self, event):
        import pygame

        if event.type != pygame.KEYDOWN:
            return False
        action = {pygame.K_SPACE: self.toggle, pygame.K_UP: self.higher,
                  pygame.K_DOWN: self.lower}.get(event.key)
        if action is None:
            return False
        action()
        return True

    # -- natuurkunde ------------------------------------------------------

    def _start_contact(self):
        """Een landing die afzet voor een sprong van self.height cm."""
        omega = math.sqrt(2.0 * self.SPRING * G)
        rest_depth = 1.0 / (2.0 * self.SPRING)          # waar je stil zou staan
        speed = math.sqrt(2.0 * G * max(0.1, self.height))
        swing = math.hypot(rest_depth, speed / omega)
        phase = math.asin(rest_depth / swing)
        duration = (math.pi + 2.0 * phase) / omega
        self._contact = (omega, rest_depth, swing, phase, duration)
        self._phase = "contact"
        self._phase_t = 0.0

    def _bottom_at(self):
        """Hoe lang na het neerkomen je het diepst in het doek zit."""
        omega, _, _, phase, _ = self._contact
        return (0.5 * math.pi + phase) / omega

    def step(self, dt):
        """Zet de simulatie dt verder, geef de diepte van het doek in cm."""
        self._clock += dt
        self._phase_t += dt

        if self._phase == "contact" and self._phase_t >= self._contact[4]:
            if self.jumping:
                self._phase_t -= self._contact[4]
                self._phase = "vlucht"
                self._flight_s = math.sqrt(8.0 * self.height / G)
                self._takeoff_at = self._clock - self._phase_t
            else:
                self._phase, self._phase_t = "staan", 0.0
        elif self._phase == "vlucht" and self._phase_t >= self._flight_s:
            self._phase_t -= self._flight_s
            self.flights.append((self._takeoff_at, self._clock - self._phase_t, self.height))
            if self.jumping:
                self.height += self.adapt * (self.target_height - self.height)
                self.height = max(1.0, self.height * (1.0 + self.random.uniform(-self.spread,
                                                                                  self.spread)))
                elapsed = self._phase_t
                self._start_contact()
                self._phase_t = elapsed
            else:
                # Neerkomen en blijven staan: je zakt nog diep het doek in en
                # vangt het dan op met je benen.
                elapsed = self._phase_t
                self._start_contact()
                self._phase, self._phase_t = "neerkomen", elapsed
        elif self._phase == "neerkomen" and self._phase_t >= self._bottom_at() + 0.6:
            self._phase, self._phase_t = "staan", 0.0

        if self._phase == "neerkomen":
            omega, rest_depth, swing, phase, _ = self._contact
            bottom = self._bottom_at()
            if self._phase_t < bottom:
                return rest_depth + swing * math.sin(omega * self._phase_t - phase)
            return rest_depth + swing * math.exp(-(self._phase_t - bottom) / 0.12)
        if self._phase == "contact":
            omega, rest_depth, swing, phase, _ = self._contact
            return rest_depth + swing * math.sin(omega * self._phase_t - phase)
        if self._phase == "vlucht":
            # het doek trilt na terwijl jij in de lucht hangt
            wave = math.sin(2 * math.pi * 6 * self._phase_t) * math.exp(-8 * self._phase_t)
            return self.natril_cm * wave
        if self._phase == "staan":
            return 1.0 / (2.0 * self.SPRING) + 0.4 * math.sin(2 * math.pi * 0.7 * self._clock)
        return 0.0

    def measure(self, dt):
        """Een meting zoals de echte sensor hem zou geven, of None."""
        depth = self.step(dt)
        if self.random.random() < self.miss_rate:
            return None
        return self.REST - depth + self.random.gauss(0.0, self.noise_cm)

    def samples(self, seconds, start=0.0):
        """Een hele reeks metingen in een keer, zonder klok. Voor tests."""
        dt = 1.0 / self.sample_rate_hz
        out = []
        for index in range(int(round(seconds * self.sample_rate_hz))):
            distance = self.measure(dt)
            if distance is not None:
                out.append(Sample(start + self._clock, distance))
        return out

    # -- draaien ----------------------------------------------------------

    def start(self):
        super().start()
        previous = [time.monotonic()]

        def tick():
            now = time.monotonic()
            dt, previous[0] = now - previous[0], now
            distance = self.measure(dt)
            return None if distance is None else (distance, now)

        self._thread = threading.Thread(
            target=self._run_every, args=(1.0 / self.sample_rate_hz, tick), daemon=True)
        self._thread.start()
        if self.source == "stdin":
            threading.Thread(target=self._read_stdin, daemon=True).start()

    def _read_stdin(self):
        try:
            import termios
            import tty
        except ImportError:  # pragma: no cover - alleen op exotische platforms
            return
        if not sys.stdin.isatty():
            return
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            while self._running:
                char = sys.stdin.read(1)
                if not char:
                    break
                self.last_key = char
                if char in ("q", "\x03"):
                    break
                action = {" ": self.toggle, "+": self.higher, "=": self.higher,
                          "-": self.lower, "_": self.lower}.get(char)
                if action:
                    action()
        except Exception:
            pass
        finally:
            try:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
            except Exception:
                pass


def create_sensor(config, backend=None, keyboard_source="pygame"):
    """Maak de sensor die in de config staat. Geeft (sensor, meldingen) terug.

    Nooit stilletjes terugvallen op de simulatie: op de trampoline staat geen
    toetsenbord. Werkt de sensor niet, dan zegt sensor.problem waarom, en dat
    komt in beeld.
    """
    backend = (backend or config.get("input.backend", "ultrasonic")).lower()
    notes = []
    if backend == "sim":
        sensor = SimulatedSensor(source=keyboard_source)
    else:
        if backend != "ultrasonic":
            # bijvoorbeeld "gpio" uit een config van de piezo-versie
            notes.append("backend '%s' bestaat niet meer, ik gebruik ultrasonic" % backend)
        sensor = UltrasonicSensor(
            trigger_pin=config.get("input.ultrasonic.trigger_pin", 23),
            echo_pin=config.get("input.ultrasonic.echo_pin", 24),
            sample_rate_hz=config.get("input.ultrasonic.sample_rate_hz", 30),
            max_distance_cm=config.get("input.ultrasonic.max_distance_cm", 200),
        )
    sensor.start()
    return sensor, notes
