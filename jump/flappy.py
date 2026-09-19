"""Het spel: een Flappy Bird variant waarin je op de trampoline de raaf bestuurt.

Elke sprong is een wipje van de raaf: omhoog als jij omhoog gaat, omlaag als
jij valt. Hoe hoog je sprong was, vergeleken met je normale sprong, verschuift
waar hij hangt: hoger springen is stijgen, lager springen is zakken. Wie stopt
met springen, ziet hem rustig zakken en kan hem met een sprong weer opvangen.

Alles wordt getekend met vormen, er zijn geen plaatjes of fonts nodig.
De tekencode werkt op een vaste 1280x720 "logische" resolutie; pygame schaalt
dat zelf naar het scherm (SCALED), dus het vult elk beeldscherm netjes.
"""

import json
import math
import os
import random
import sys
import time
from collections import deque

import pygame

from .bounce import G, Bounce, Flight, Takeoff, median
from .layout import BIRD_R, BIRD_X, GROUND_H, HEIGHT, PIPE_W, WIDTH
from .sound import Sounds
from .theme import get_theme

WHITE = (255, 255, 255)

HIGHSCORE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "highscore.json")

# Waar de raaf hangt bij hoogte 0.0 en 1.0. Op 0.0 zweeft hij nog net boven de
# grond: te zacht springen is laag vliegen, pas wie ophoudt zakt eronder en
# raakt de grond.
GROUND_Y = HEIGHT - GROUND_H - BIRD_R
TOP_Y = BIRD_R + 16
FLOOR_Y = GROUND_Y - 30

# Zo lang duurt een sprong zolang we jouw ritme nog niet kennen
DEFAULT_PERIOD_S = 0.65

# Zo lang doet de raaf erover om op zijn valsnelheid te komen. Stoppen is ook
# een manier om te zakken: eerst rustig, steeds iets sneller. Kort stoppen kost
# een beetje hoogte, echt stoppen alles, en je hebt tijd om hem met een sprong
# weer op te vangen.
FALL_SPEEDUP_S = 1.5

# Vangnet: zoveel sprongtijden geen afzet, en ook niet in de lucht, dan zakt
# hij. Meestal zegt de tracker al eerder dat je stilstaat of weg bent.
FALL_AFTER_PERIODS = 2.0

# Een sprong die zoveel keer zo hoog of zo laag is als normaal geeft het
# grootste zetje.
MAX_CLIMB_DOUBLINGS = 1.2

# Een sprong van meer dan zoveel keer je normale hoogte is een meetfout: een
# gemiste landing, of iemand die eraf stapt terwijl een ander opstapt. Die
# telt niet, en wat hij in de lucht al opleverde gaat terug.
IMPLAUSIBLE = 3.0

# In de lucht krijgt de raaf hooguit het zetje van een sprong zoveel keer zo
# hoog als normaal. Een echte sprong komt daar zelden boven, en de rest komt
# bij het landen; een meetfout schiet zo niet de hele hoogte in.
LIFT_MAX = 2.0

# Lager dan dit is geen sprong maar een wiebel
MIN_HEIGHT_CM = 3.0

# Klaar met meten als je laatste drie sprongen hooguit zoveel keer van elkaar
# verschillen
WARMUP_STEADY = 1.2

# Je normale sprong is de mediaan van zoveel laatste sprongen. Een paar keer
# harder of zachter om te sturen verschuift die niet, maar wie moe wordt of er
# net in komt wel. Anders zakt of stijgt de raaf bij elke sprong een stukje,
# terwijl je gewoon doorspringt.
NORMAL_OVER_JUMPS = 15

# Na game over zo lang niemand op het doek: dan is wie daarna springt een
# nieuwe speler, ook als die snel is. Anders krijgt een kind de afstelling
# van de volwassene voor hem. Langer dan een sprong in de lucht duurt.
LEFT_MAT_S = 1.0

# Zo lang na game over zonder dat er iemand springt, en het spel gaat terug
# naar het beginscherm. Anders ziet de volgende bezoeker de score van de vorige.
BACK_TO_MENU_S = 30.0


def level_to_y(level):
    return FLOOR_Y - level * (FLOOR_Y - TOP_Y)


def y_to_level(y):
    return (FLOOR_Y - y) / float(FLOOR_Y - TOP_Y)


def load_highscore():
    try:
        with open(HIGHSCORE_FILE, "r", encoding="utf-8") as handle:
            return int(json.load(handle).get("best", 0))
    except Exception:
        return 0


def save_highscore(best):
    try:
        with open(HIGHSCORE_FILE, "w", encoding="utf-8") as handle:
            json.dump({"best": int(best)}, handle)
    except Exception:
        pass


def cm(value):
    return "-" if value is None else "%.0f cm" % value


class Pipe:
    def __init__(self, x, gap_y, gap):
        self.x = float(x)
        self.gap_y = float(gap_y)
        self.gap = float(gap)
        self.scored = False

    @property
    def top_rect(self):
        return pygame.Rect(int(self.x), 0, PIPE_W, int(self.gap_y - self.gap / 2))

    @property
    def bottom_rect(self):
        top = int(self.gap_y + self.gap / 2)
        return pygame.Rect(int(self.x), top, PIPE_W, HEIGHT - GROUND_H - top)


class FlappyGame:
    def __init__(self, config, sensor, tracker):
        self.config = config
        self.sensor = sensor
        self.tracker = tracker

        self.flap_px = float(config.get("control.flap_px", 40))
        self.climb_px = float(config.get("control.climb_px", 170))
        # binnen zoveel procent van je normale sprong blijft de raaf op hoogte
        self.steady = math.log(1.0 + float(config.get("control.steady_pct", 20)) / 100.0, 2)
        # Van het midden tot de grond in fall seconden: eerst FALL_SPEEDUP_S
        # op gang komen, dan met vaste snelheid.
        fall = max(FALL_SPEEDUP_S + 0.1, float(config.get("control.fall_ms", 2200)) / 1000.0)
        self.fall_speed = (GROUND_Y - level_to_y(0.5)) / (fall - FALL_SPEEDUP_S / 2.0)
        self.fall_g = self.fall_speed / FALL_SPEEDUP_S
        self.response = max(0.05, float(config.get("control.response_ms", 150)) / 1000.0)
        self.warmup_jumps = max(2, int(config.get("control.warmup_jumps", 5)))
        self.warmup_timeout = float(config.get("control.warmup_timeout_ms", 20000)) / 1000.0
        self.default_reference = float(config.get("control.default_reference_cm", 12))
        self.same_player = float(config.get("control.same_player_ms", 5000)) / 1000.0

        self.base_speed = float(config.get("game.pipe_speed", 150))
        self.base_gap = float(config.get("game.pipe_gap", 260))
        self.spacing = float(config.get("game.pipe_spacing", 460))
        self.max_gap_step = float(config.get("game.max_gap_step", 170))
        self.gap_margin = float(config.get("game.gap_margin", 50))
        self.speed_per_point = float(config.get("game.speed_per_point", 1.5))
        self.max_speed = float(config.get("game.max_pipe_speed", 260))
        self.gap_shrink = float(config.get("game.gap_shrink_per_point", 0.8))
        self.min_gap = float(config.get("game.min_pipe_gap", 200))
        self.restart_delay = float(config.get("game.restart_delay_ms", 3000)) / 1000.0

        self.theme = get_theme(config.get("display.theme", "ravenstein"))
        self.show_debug = bool(config.get("display.show_debug", False))
        self.fps = int(config.get("display.fps", 60))
        self.fullscreen = bool(config.get("display.fullscreen", True))

        self.screen = None
        self.clock = None
        self.running = True
        self.state = "menu"
        self.score = 0
        self.best = load_highscore()
        self.toast = ""
        self.toast_until = 0.0
        self.flash = 0.0
        self.scroll = 0.0
        self.dead_at = 0.0

        self.bird_y = level_to_y(0.5)
        self.bird_vy = 0.0
        self.last_flap_t = -99.0
        self.last_activity = -99.0
        self.last_flight_at = -99.0
        self.last_height = None        # laatst gemeten sprong, cm
        self.reference = None          # je normale sprong, cm
        self._normal = deque(maxlen=NORMAL_OVER_JUMPS)
        # De raaf hangt op float_y, die soepel naar base_y schuift, en maakt
        # daarbovenop bij elke sprong een wipje.
        self.last_climb = None         # hoeveel px de laatste sprong opleverde
        self.base_y = level_to_y(0.5)
        self.float_y = self.bird_y
        self.float_vy = 0.0
        self.hop_start = -99.0         # het wipje loopt van hop_start tot hop_end
        self.hop_end = -98.0
        self.period = DEFAULT_PERIOD_S # hoe lang jouw sprongen duren, afzet tot afzet
        self._intervals = deque(maxlen=3)
        self._last_bottom = None
        self._falling = True
        self._takeoff = None           # (loskomen, base_y toen) van de sprong in de lucht
        self._free_since = None        # sinds wanneer het doek vrij hangt
        self._left_after_death = False
        self.run_best_height = 0.0
        self.meter_peak = 0.0
        self.reported_problem = None
        self.pipes = []
        self._warmup_heights = []
        self._warmup_started = 0.0

    # -- opstarten ---------------------------------------------------------

    def setup_display(self):
        if sys.platform == "darwin":
            # Zonder dit verhuist macOS een fullscreen venster naar een eigen
            # Space. Je terminal blijft dan gewoon in beeld en het lijkt alsof
            # er niets gebeurt, terwijl het spel op een ander bureaublad draait.
            os.environ.setdefault("SDL_VIDEO_MAC_FULLSCREEN_SPACES", "0")
        pygame.init()
        pygame.display.set_caption("Flappy Raaf")
        flags = pygame.SCALED
        if self.fullscreen:
            flags |= pygame.FULLSCREEN
        self.screen = self._open_window(flags)
        if self.config.get("display.hide_mouse", True):
            pygame.mouse.set_visible(False)
        self.clock = pygame.time.Clock()
        self.background = self.theme.make_background()
        self.bird_frames = [f.convert_alpha() for f in self.theme.make_bird_frames()]
        self._rotated = {}          # gedraaide vogels onthouden per hoek
        self.font_huge = pygame.font.Font(None, 120)
        self.font_big = pygame.font.Font(None, 64)
        self.font = pygame.font.Font(None, 36)
        self.font_small = pygame.font.Font(None, 26)
        self.sounds = Sounds(self.config.get("sound.enabled", True),
                             self.config.get("sound.style", "trampoline"))

    def _open_window(self, flags):
        """Open het venster, met steeds simpelere pogingen als het niet lukt."""
        attempts = (
            lambda: pygame.display.set_mode((WIDTH, HEIGHT), flags, vsync=1),
            lambda: pygame.display.set_mode((WIDTH, HEIGHT), flags),
            lambda: pygame.display.set_mode((WIDTH, HEIGHT)),
        )

        def try_all():
            problem = None
            for attempt in attempts:
                try:
                    return attempt(), None
                except pygame.error as error:
                    problem = error
            return None, problem

        screen, problem = try_all()
        if screen is not None:
            return screen

        # Een van buitenaf opgelegde SDL_VIDEODRIVER die hier niet bestaat
        # (bijvoorbeeld kmsdrm op een Mac) blokkeert alles. Weggooien en de
        # standaard van SDL laten kiezen.
        driver = os.environ.pop("SDL_VIDEODRIVER", None)
        if driver:
            print("  ! SDL_VIDEODRIVER=%s werkt hier niet (%s), val terug op de standaard"
                  % (driver, problem))
            pygame.display.quit()
            pygame.display.init()
            screen, problem = try_all()
            if screen is not None:
                return screen
        raise problem

    # -- spelverloop -------------------------------------------------------

    def reset(self):
        """Een nieuwe beurt, meteen spelen."""
        self.score = 0
        self.run_best_height = 0.0
        # Na game over ligt de raaf op de grond; daar zou hij meteen weer dood zijn
        self.bird_y = min(self.bird_y, FLOOR_Y)
        self.bird_vy = 0.0
        self.pipes = [Pipe(WIDTH + 200, self.random_gap_y(self.base_gap, level_to_y(0.5)),
                           self.base_gap)]
        self.state = "playing"
        # Vanaf waar hij ligt meteen een wipje, op weg naar het midden. Anders
        # valt hij terug voor je eerste afzet er is.
        self.base_y = level_to_y(0.5)
        self._takeoff = None
        self._falling = True
        now = time.monotonic()
        self.hop(now, now + self.period)

    def begin_run(self, now, pause):
        """Start een beurt. Een nieuwe speler meten we eerst even."""
        if self.reference is not None and pause <= self.same_player and not self._left_after_death:
            # Dezelfde speler die na game over gewoon doorsprong: die hoeft
            # niet opnieuw in te springen.
            self.reset()
            return
        self.reference = None
        self.score = 0
        self.pipes = []
        self.base_y = level_to_y(0.5)
        self._warmup_heights = []
        self._warmup_started = now
        self.state = "warmup"

    def warmed_up(self):
        """Genoeg gemeten: je laatste drie sprongen liggen dicht bij elkaar.

        Wie begint, bouwt nog op. Meet je dat mee, dan is je normaal te laag,
        en stijgt de raaf bij je eerste echte sprongen meteen een flink stuk.
        Wie wisselvallig blijft springen, wacht niet eindeloos.
        """
        heights = self._warmup_heights
        if len(heights) >= 2 * self.warmup_jumps:
            return True
        if len(heights) < self.warmup_jumps:
            return False
        last = heights[-3:]
        return max(last) <= WARMUP_STEADY * median(last) and min(last) * WARMUP_STEADY >= median(last)

    def finish_warmup(self):
        # De eerste sprongen zijn opbouwen: alleen de laatste drie tellen
        heights = self._warmup_heights[-3:]
        self._normal.clear()
        self._normal.extend(heights)
        if heights:
            self.reference = median(heights)
            self.set_toast("jouw normale sprong: %d cm" % round(self.reference), 2.5)
        else:
            # Niemand sprong echt: dan maar een gewone sprong op een mini-trampoline
            self.reference = self.default_reference
        self.reset()

    def random_gap_y(self, gap, previous=None):
        """Kies de hoogte van het volgende gat.

        Je spronghoogte verander je niet in een keer: van je normale sprong naar
        twee keer zo hoog kost een paar stuiters opbouwen. Daarom mag het gat
        maar een beperkt stuk verspringen ten opzichte van de vorige.
        """
        low = self.gap_margin + gap / 2
        high = max(low + 1, HEIGHT - GROUND_H - self.gap_margin - gap / 2)
        if previous is not None and self.max_gap_step > 0:
            low = max(low, previous - self.max_gap_step)
            high = min(high, previous + self.max_gap_step)
            if high <= low:
                high = low + 1
        return random.uniform(low, high)

    @property
    def speed(self):
        return min(self.max_speed, self.base_speed + self.speed_per_point * self.score)

    @property
    def gap(self):
        return max(self.min_gap, self.base_gap - self.gap_shrink * self.score)

    def on_event(self, event):
        if isinstance(event, Flight):
            self.on_flight(event)
        elif isinstance(event, Takeoff):
            self.on_takeoff(event)
        elif isinstance(event, Bounce):
            self.on_bounce(event)

    def on_bounce(self, bounce):
        """Het diepste punt van een landing: je zet af, de raaf begint zijn wipje."""
        if not bounce.from_air:
            # opgestapt, of je gewicht verplaatst terwijl je stilstaat
            self._last_bottom = None
            return
        now = time.monotonic()
        self.last_activity = now
        self.track_period(bounce.bottom)
        if self.state in ("warmup", "playing"):
            # Het wipje begint nu, maar eindigt op het ritme van het echte
            # diepste punt, dat een meting of twee eerder was. Zo loopt het
            # gelijk met jou, zonder dat de raaf een stuk omhoog schiet.
            self.hop(now, max(now + 0.5 * self.period, bounce.bottom + self.period))

    def track_period(self, bottom):
        """Hoe lang duurt een sprong bij jou, van diepste punt tot diepste punt?"""
        if self._last_bottom is not None and 0.25 <= bottom - self._last_bottom <= 1.5:
            # langer is een pauze, geen sprong
            self._intervals.append(bottom - self._last_bottom)
            self.period = median(self._intervals)
        self._last_bottom = bottom

    def hop(self, now, end):
        """Een wipje dat op end eindigt: op zijn hoogst halverwege, als jij."""
        if self._falling:
            # vanaf waar hij nu is verder
            self._falling = False
            self.float_y, self.float_vy = self.bird_y, 0.0
        self.last_flap_t = now
        self.hop_start, self.hop_end = now, end

    def on_takeoff(self, takeoff):
        """Je komt los van het doek. Telt nog niet als springen: dat doet pas
        de landing, want van het doek stappen lijkt hier ook op."""
        now = time.monotonic()
        if self.state not in ("warmup", "playing"):
            return
        self.sounds.play("flap")
        if self._falling:
            # Los zonder dat we een afzet zagen: de eerste sprong vanuit
            # stilstaan. Dan nu het wipje, zodat je hem meteen opvangt.
            self.hop(now, now + self.period)
        if self.state == "playing":
            self._takeoff = (takeoff.t, self.base_y)

    def lift(self):
        """Hang je langer in de lucht dan normaal, dan stijgt de raaf al mee.

        Hoe hoog je gaat is pas bekend als je landt. Maar wie na een normale
        vluchttijd nog in de lucht is, springt hoger dan normaal: minstens
        g/8 * t^2. Dat stuk krijgt de raaf meteen. Duurt het langer dan een
        echte sprong kan, dan is het een meetfout, en gaat hij terug naar waar
        hij bij het loskomen was.
        """
        flight = self.tracker.in_flight()
        if flight is None or self._takeoff is None or flight[0] != self._takeoff[0]:
            return
        at_least = G * flight[1] ** 2 / 8.0
        if at_least > IMPLAUSIBLE * self.reference:
            self.set_base(self._takeoff[1])
            return
        credit = self.climb(min(at_least, LIFT_MAX * self.reference))
        self.set_base(self._takeoff[1] - max(0.0, credit))

    def on_flight(self, flight):
        """Je bent geland: nu weten we precies hoe hoog de sprong was."""
        now = time.monotonic()
        self.last_activity = now
        # Alleen echte sprongen tellen hier. Wie net op het doek is gestapt en
        # nog stilstaat is geen speler die doorsprong.
        pause, self.last_flight_at = now - self.last_flight_at, now
        self.last_height = flight.height

        if self.state == "dead" and (now - self.dead_at) < self.restart_delay:
            return
        if self.state in ("menu", "dead"):
            self.begin_run(now, pause)
            return
        if self.state == "warmup":
            # een sprong vanuit stilstaan is een aanloopje, geen normale sprong
            if flight.height >= MIN_HEIGHT_CM and not flight.from_standing:
                self._warmup_heights.append(flight.height)
            if self.warmed_up():
                self.finish_warmup()
        elif self.state == "playing":
            self.steer(flight)

    def steer(self, flight):
        """Geland: de raaf schuift met hoe hoog deze sprong was, t.o.v. je normale sprong.

        Gemeten aan de vluchttijd. De diepte van het doek bij de afzet zegt te
        weinig over hoe hoog je gaat.
        """
        start = self.base_y
        if self._takeoff is not None and self._takeoff[0] == flight.takeoff:
            start = self._takeoff[1]    # wat hij in de lucht al kreeg, telt nu opnieuw
        self._takeoff = None
        if flight.height > IMPLAUSIBLE * self.reference:
            self.set_base(start)
            self.last_climb = 0.0
            return
        self.run_best_height = max(self.run_best_height, flight.height)
        self.last_climb = self.climb(flight.height)
        if flight.from_standing:
            # het aanloopje vanuit stilstaan: wie weer begint, zakt daar niet van
            self.last_climb = max(0.0, self.last_climb)
        self.set_base(start - self.last_climb)
        if flight.height >= MIN_HEIGHT_CM and not flight.from_standing:
            self._normal.append(flight.height)
            self.reference = median(self._normal)

    def set_base(self, y):
        # niet hoger dan dat het wipje nog onder de bovenkant past
        self.base_y = max(TOP_Y + self.flap_px, y)

    def climb(self, height):
        """Hoeveel px een sprong van height cm de raaf hoger brengt (negatief: lager).

        Een verhouding met je normale sprong, dus een kind speelt net zo als een
        volwassene. Tot steady_pct hoger of lager is normaal: je sprong
        varieert uit zichzelf al zo'n 12%, en daar mag de raaf niet van
        wegdwalen. Daarboven climb_px per verdubbeling: twee keer zo hoog als
        normaal is bij 20% marge zo'n 125 px.
        """
        doublings = math.log(max(1.0, height) / self.reference, 2)
        doublings = max(-MAX_CLIMB_DOUBLINGS, min(MAX_CLIMB_DOUBLINGS, doublings))
        beyond = max(0.0, abs(doublings) - self.steady)
        return math.copysign(self.climb_px * beyond, doublings)

    def die(self):
        if self.state != "playing":
            return
        self.state = "dead"
        self.dead_at = time.monotonic()
        self._left_after_death = False
        self.bird_vy = 0.0
        self.flash = 1.0
        self.sounds.play("crash")
        if self.score > self.best:
            self.best = self.score
            save_highscore(self.best)

    # -- hoofdlus ----------------------------------------------------------

    # De beweging loopt in vaste stapjes, los van de framerate. Anders speelt
    # het spel op 30 fps meetbaar anders dan op 60.
    PHYSICS_DT = 1.0 / 120.0

    def run(self):
        self.setup_display()
        opgespaard = 0.0
        try:
            while self.running:
                dt = self.clock.tick(self.fps) / 1000.0
                dt = min(dt, 0.25)   # na een hapering niet eindeloos inhalen
                self.handle_events()
                self.handle_sensor(dt)

                opgespaard += dt
                while opgespaard >= self.PHYSICS_DT:
                    self.update(self.PHYSICS_DT)
                    opgespaard -= self.PHYSICS_DT

                self.draw()
                pygame.display.flip()
        finally:
            pygame.quit()

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                continue

            if self.sensor.handle_pygame_event(event):
                continue

            if event.type != pygame.KEYDOWN:
                continue

            if event.key in (pygame.K_ESCAPE, pygame.K_q):
                self.running = False
            elif event.key == pygame.K_d:
                self.show_debug = not self.show_debug
            elif event.key == pygame.K_f:
                pygame.display.toggle_fullscreen()

    def handle_sensor(self, dt):
        for event in self.tracker.feed(self.sensor.drain()):
            self.on_event(event)
        self.meter_peak = max(self.tracker.depth, self.meter_peak - 60.0 * dt)
        problem = self.sensor.problem
        if problem != self.reported_problem:
            # ook in het logboek, zodat je het achteraf nog terugvindt
            print("  ! %s" % problem if problem else "  sensor werkt weer")
            self.reported_problem = problem

    def set_toast(self, text, seconds=2.0):
        self.toast = text
        self.toast_until = time.monotonic() + seconds

    def nobody_jumping(self, now):
        """Springt er niemand meer? Dat weet de tracker: je staat stil op het
        doek, of er is niemand. Als vangnet: veel te lang geen afzet, terwijl
        je ook niet in de lucht hangt."""
        if self.tracker.in_flight() is not None:
            return False
        return (self.tracker.standing or self.tracker.empty
                or now - self.hop_start > FALL_AFTER_PERIODS * self.period)

    def fly(self, dt, now):
        """Een wipje per sprong, bovenop een hoogte die soepel meeschuift."""
        if not self._falling and self.nobody_jumping(now):
            # Blijven staan, of van het doek af: het wipje houdt op, en hij zakt
            # vanaf waar hij nu is.
            self._falling = True
            self.float_y, self.float_vy = self.bird_y, min(0.0, self.bird_vy)
        if self._falling:
            if self.float_vy < 0.0:
                # Nog aan het stijgen van zijn laatste wipje: uitstijgen zoals
                # een wipje dat doet, niet ineens omlaag.
                hop_g = 8.0 * self.flap_px / self.period ** 2
                self.float_vy = min(0.0, self.float_vy + hop_g * dt)
            else:
                self.float_vy = min(self.fall_speed, self.float_vy + self.fall_g * dt)
            # wat hij zakt is hij kwijt
            self.float_y += self.float_vy * dt
            self.bird_y, self.bird_vy = self.float_y, self.float_vy
            if self.state == "playing":
                self.base_y = max(self.base_y, self.float_y)
            return
        # Een kritisch gedempte veer naar base_y: zo vlot mogelijk erheen zonder
        # door te schieten. Na response seconden is hij er voor 95%.
        omega = 4.74 / self.response
        accel = omega * omega * (self.base_y - self.float_y) - 2.0 * omega * self.float_vy
        self.float_vy += accel * dt
        self.float_y += self.float_vy * dt
        # Een parabool: omhoog als jij omhoog gaat, omlaag als jij valt. Duurt
        # deze sprong langer dan de vorige, dan wacht hij onderaan op je
        # afzet: harder springen mag hem nooit eerst laten zakken.
        span = self.hop_end - self.hop_start
        s = min(1.0, (now - self.hop_start) / span)
        self.bird_y = self.float_y - 4.0 * self.flap_px * s * (1.0 - s)
        self.bird_vy = self.float_vy
        if s < 1.0:
            self.bird_vy -= 4.0 * self.flap_px * (1.0 - 2.0 * s) / span

    def update(self, dt):
        now = time.monotonic()
        self.scroll += self.speed * dt
        self.flash = max(0.0, self.flash - dt * 2.5)

        if self.state == "menu":
            # onder het menupaneel, zodat het vogeltje er niet achter verdwijnt
            self.bird_y = 566 + 14 * math.sin(now * 3.0)
            return

        # Van het doek stappen lijkt voor de sensor op een sprong: daarom op
        # hoe lang het doek vrij hangt, niet op of er iemand in de lucht is.
        if self.tracker.on_mat:
            self._free_since = None
        elif self._free_since is None:
            self._free_since = now

        if self.state == "dead":
            if self._free_since is not None and now - self._free_since > LEFT_MAT_S:
                self._left_after_death = True
            self.bird_vy = min(700.0, self.bird_vy + 1800.0 * dt)
            self.bird_y = min(GROUND_Y, self.bird_y + self.bird_vy * dt)
            if now - max(self.dead_at, self.last_activity) > BACK_TO_MENU_S:
                self.state = "menu"
                self.pipes = []
            return

        if self.state == "playing":
            self.lift()
        self.fly(dt, now)

        if self.state == "warmup":
            # Tijdens het meten geen pijpen en niet doodgaan: je bent nog aan
            # het inkomen.
            if self.bird_y < TOP_Y or self.bird_y > FLOOR_Y:
                self.bird_y = max(TOP_Y, min(FLOOR_Y, self.bird_y))
                self.bird_vy = 0.0
            if now - self._warmup_started >= self.warmup_timeout:
                self.finish_warmup()
            return

        for pipe in self.pipes:
            pipe.x -= self.speed * dt

        self.pipes = [p for p in self.pipes if p.x + PIPE_W > -20]
        if not self.pipes or (WIDTH - self.pipes[-1].x) >= self.spacing:
            previous = self.pipes[-1].gap_y if self.pipes else level_to_y(0.5)
            self.pipes.append(Pipe(WIDTH + 40, self.random_gap_y(self.gap, previous), self.gap))

        for pipe in self.pipes:
            if not pipe.scored and pipe.x + PIPE_W < BIRD_X - BIRD_R:
                pipe.scored = True
                self.score += 1
                self.sounds.play("score")

        if self.bird_y < TOP_Y:
            self.bird_y = TOP_Y
            self.bird_vy = max(0.0, self.bird_vy)
        if self.bird_y >= GROUND_Y:
            self.bird_y = GROUND_Y
            self.die()
            return

        bird_rect = pygame.Rect(0, 0, BIRD_R * 2 - 8, BIRD_R * 2 - 8)
        bird_rect.center = (BIRD_X, int(self.bird_y))
        for pipe in self.pipes:
            if bird_rect.colliderect(pipe.top_rect) or bird_rect.colliderect(pipe.bottom_rect):
                self.die()
                return

    # -- tekenen -----------------------------------------------------------

    def draw(self):
        screen = self.screen
        screen.blit(self.background, (0, 0))
        self.theme.draw_far(screen, self.scroll)

        for pipe in self.pipes:
            self.theme.draw_obstacle(screen, pipe)

        self.theme.draw_ground(screen, self.scroll)
        self.draw_bird(screen)

        if self.state == "playing":
            self.draw_score(screen)
        elif self.state == "menu":
            self.draw_menu(screen)
        elif self.state == "warmup":
            self.draw_warmup(screen)
        else:
            self.draw_gameover(screen)

        if self.flash > 0:
            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((255, 255, 255, int(180 * self.flash)))
            screen.blit(overlay, (0, 0))

        if self.show_debug:
            self.draw_debug(screen)

        if self.reported_problem:
            self.draw_problem(screen, self.reported_problem)

        if self.toast and self.state == "playing" and time.monotonic() < self.toast_until:
            # onder de score, en alleen tijdens het spelen: anders valt hij
            # over de score of over het game-over-paneel
            label = self.font.render(self.toast, True, WHITE)
            box = label.get_rect(midtop=(WIDTH // 2, 190))
            pygame.draw.rect(screen, self.theme.ink, box.inflate(28, 16), border_radius=8)
            screen.blit(label, box)

    def draw_problem(self, screen, problem):
        """Op de trampoline staat geen toetsenbord: zeg in beeld wat er mis is."""
        label = self.font.render(problem, True, WHITE)
        box = label.get_rect(center=(WIDTH // 2, HEIGHT - GROUND_H // 2))
        pygame.draw.rect(screen, (190, 40, 40), box.inflate(36, 20), border_radius=10)
        screen.blit(label, box)

    def draw_bird(self, screen):
        angle = max(-70.0, min(25.0, -self.bird_vy * 0.08))
        if self.state == "menu":
            angle = 0.0
        # net na een landing de slag omlaag, dan omhoog, daarna zweven
        since = time.monotonic() - self.last_flap_t
        frame = 1 if since < 0.10 else 2 if since < 0.24 else 0
        # de hoek afronden op 5 graden, dan hoeft hij maar een keer per stand
        # gedraaid te worden in plaats van elk frame opnieuw
        key = (frame, int(round(angle / 5.0)))
        rotated = self._rotated.get(key)
        if rotated is None:
            rotated = pygame.transform.rotate(self.bird_frames[frame], key[1] * 5.0)
            self._rotated[key] = rotated
        screen.blit(rotated, rotated.get_rect(center=(BIRD_X, int(self.bird_y))))

    def _text(self, screen, font, text, center, color=None, shadow=True):
        color = self.theme.text if color is None else color
        if shadow:
            shadow = self.theme.ink
            label = font.render(text, True, shadow)
            screen.blit(label, label.get_rect(center=(center[0] + 3, center[1] + 3)))
        label = font.render(text, True, color)
        screen.blit(label, label.get_rect(center=center))

    def draw_score(self, screen):
        self._text(screen, self.font_huge, str(self.score), (WIDTH // 2, 90))
        if self.last_height is not None:
            self._text(screen, self.font, "sprong %d cm" % round(self.last_height),
                       (WIDTH // 2, 150), self.theme.text_dim)

    def draw_panel(self, screen, rect):
        panel = pygame.Surface(rect.size, pygame.SRCALPHA)
        panel.fill(self.theme.panel)
        screen.blit(panel, rect.topleft)
        pygame.draw.rect(screen, WHITE, rect, 3, border_radius=14)

    @property
    def simulated(self):
        return self.sensor.name == "simulatie"

    def draw_menu(self, screen):
        rect = pygame.Rect(0, 0, 760, 320)
        rect.center = (WIDTH // 2, HEIGHT // 2 - 70)
        self.draw_panel(screen, rect)
        self._text(screen, self.font_big, self.theme.title, (WIDTH // 2, rect.top + 66))
        prompt = "SPATIE om te gaan springen" if self.simulated else "SPRING om te starten"
        self._text(screen, self.font, prompt, (WIDTH // 2, rect.top + 130))
        self._text(screen, self.font_small, "hoger springen is stijgen, lager springen is zakken",
                   (WIDTH // 2, rect.top + 170), self.theme.text_dim, False)
        how = ("simulatie: spatie = springen, pijltjes = hoger / lager" if self.simulated
               else "een sensor onder het doek meet hoe hoog je springt")
        self._text(screen, self.font_small, how,
                   (WIDTH // 2, rect.top + 206), self.theme.text_dim, False)
        self._text(screen, self.font_small, "beste score: %d" % self.best,
                   (WIDTH // 2, rect.top + 236), self.theme.text_dim, False)
        self._text(screen, self.font_small, "D = meter   F = volledig scherm   Esc = stoppen",
                   (WIDTH // 2, rect.top + 278), self.theme.text_faint, False)

    def draw_warmup(self, screen):
        # rechts van de raaf: die moet je juist zien meewippen bij elke sprong
        rect = pygame.Rect(0, 0, 720, 236)
        rect.center = (WIDTH // 2 + 150, HEIGHT // 2 - 60)
        self.draw_panel(screen, rect)
        self._text(screen, self.font_big, "even je sprong meten", (rect.centerx, rect.top + 60))
        self._text(screen, self.font, "spring zoals je normaal springt",
                   (rect.centerx, rect.top + 122))

        # bolletjes die vollopen, zodat je ziet hoe lang het nog duurt
        done = len(self._warmup_heights)
        step, radius = 36, 10
        left = rect.centerx - (self.warmup_jumps - 1) * step // 2
        y = rect.top + 180
        for i in range(self.warmup_jumps):
            middle = (left + i * step, y)
            if i < done:
                pygame.draw.circle(screen, self.theme.text, middle, radius)
            else:
                pygame.draw.circle(screen, self.theme.text_faint, middle, radius, 2)

    def draw_gameover(self, screen):
        rect = pygame.Rect(0, 0, 620, 300)
        rect.center = (WIDTH // 2, HEIGHT // 2 - 20)
        self.draw_panel(screen, rect)
        self._text(screen, self.font_big, "GAME OVER", (WIDTH // 2, rect.top + 62))
        self._text(screen, self.font_huge, str(self.score), (WIDTH // 2, rect.top + 150))
        stats = "beste score: %d" % self.best
        if self.run_best_height:
            stats += "   hoogste sprong: %d cm" % round(self.run_best_height)
        self._text(screen, self.font_small, stats,
                   (WIDTH // 2, rect.top + 210), self.theme.text_dim, False)
        wait = self.restart_delay - (time.monotonic() - self.dead_at)
        if wait > 0:
            self._text(screen, self.font, "even wachten...", (WIDTH // 2, rect.top + 258))
        else:
            prompt = "SPRING om opnieuw te spelen"
            if self.simulated and not self.sensor.jumping:
                prompt = "SPATIE om opnieuw te spelen"
            self._text(screen, self.font, prompt, (WIDTH // 2, rect.top + 258))

    def draw_debug(self, screen):
        tracker, sensor = self.tracker, self.sensor
        now = time.monotonic()
        rust = "-" if tracker.baseline is None else "%.1f cm" % tracker.baseline
        zetje = "-" if self.last_climb is None else "%+.0f px" % self.last_climb
        staat = "stilstaan" if tracker.standing else "leeg" if tracker.empty else ""
        lines = [
            "invoer: %s" % sensor.describe(),
            "fps: %d   sprongen/min: %.0f" % (self.clock.get_fps(), tracker.jumps_per_minute(now)),
            "doek: %s in rust   metingen %d, mislukt %d" % (rust, sensor.pings, sensor.misses),
            "sprong: %s   zetje: %s" % (cm(self.last_height), zetje),
            "normaal: %s   ritme: %.2f s   %s" % (cm(self.reference), self.period, staat),
            "hoogte: %.2f   na deze sprong: %.2f" % (y_to_level(self.bird_y), y_to_level(self.base_y)),
        ]

        rect = pygame.Rect(0, 0, 500, 68 + 24 * len(lines))
        rect.bottomleft = (24, HEIGHT - 24)
        self.draw_panel(screen, rect)
        y = rect.top + 16
        for line in lines:
            label = self.font_small.render(line, True, WHITE)
            screen.blit(label, (rect.left + 18, y))
            y += 24

        # De diepte van het doek, met streepjes op de twee drempels
        bar = pygame.Rect(rect.left + 18, rect.bottom - 58, rect.width - 36, 26)
        pygame.draw.rect(screen, (10, 14, 20), bar, border_radius=6)
        scale = max(40.0, self.meter_peak * 1.1)
        level_w = int(bar.width * max(0.0, min(1.0, tracker.depth / scale)))
        color = (240, 96, 84) if tracker.on_mat else (120, 210, 140)
        if level_w > 0:
            pygame.draw.rect(screen, color, (bar.left, bar.top, level_w, bar.height), border_radius=6)
        for mark, mark_color in ((tracker.contact_cm, WHITE),
                                 (tracker.min_bounce_cm, (250, 220, 120))):
            x = bar.left + int(bar.width * min(1.0, mark / scale))
            pygame.draw.line(screen, mark_color, (x, bar.top - 4), (x, bar.bottom + 4), 3)
        pygame.draw.rect(screen, WHITE, bar, 2, border_radius=6)

        label = self.font_small.render("diepte %.1f cm   wit = contact, geel = landing" % tracker.depth,
                                       True, self.theme.text_faint)
        screen.blit(label, (rect.left + 18, rect.bottom - 26))
