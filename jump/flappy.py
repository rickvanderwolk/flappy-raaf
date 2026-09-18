"""Het spel: een Flappy Bird variant waarin je op de trampoline de raaf bestuurt.

Twee manieren van besturen (control.mode):

  flap   zoals Flappy Bird: elke sprong geeft de raaf een zetje omhoog, en
         daartussen valt hij. Springen zoals je normaal doet houdt hem op
         hoogte, harder springen laat hem stijgen, zachter zakken, en wie
         ophoudt valt naar beneden.
  level  hoe hoog je springt is hoe hoog de raaf hangt. Je normale sprong is
         het midden van het scherm.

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

from .bounce import G, Flight
from .height import JumpModel, median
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

# Bij elke landing een klein wipje, zodat je ziet dat je sprong gezien is
HOP_S = 0.3

# Flap: zo lang duurt een sprong zolang we jouw ritme nog niet kennen
DEFAULT_PERIOD_S = 0.65

# Zo lang na het landen komt het diepste punt van een afzet hooguit. Wie
# later nog wat indrukt staat stil op het doek en verplaatst zijn gewicht.
CONTACT_MAX_S = 0.6

# Flap: zo lang doet de raaf erover om op zijn valsnelheid te komen. Stoppen
# is ook een manier om te zakken: eerst rustig, steeds iets sneller. Kort
# stoppen kost een beetje hoogte, echt stoppen alles, en je hebt tijd om hem
# met een sprong weer op te vangen.
FALL_SPEEDUP_S = 1.5

# Flap: een sprong die zoveel keer zo hoog of zo laag is als normaal geeft
# het grootste zetje. Nog verder weg is een misser, geen bedoeling.
MAX_CLIMB_DOUBLINGS = 1.5

# Flap: je normale sprong is de mediaan van zoveel laatste sprongen. Een paar
# keer harder of zachter om te sturen verschuift die niet, maar wie moe wordt
# of er net in komt wel. Anders zakt of stijgt de raaf bij elke sprong een
# stukje, terwijl je gewoon doorspringt.
NORMAL_OVER_JUMPS = 15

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

        self.model = JumpModel(height_range=config.get("control.height_range", 2.0))
        self.mode = "level" if config.get("control.mode", "flap") == "level" else "flap"
        self.flap_px = float(config.get("control.flap_px", 40))
        self.climb_px = float(config.get("control.climb_px", 130))
        self.climb_curve = float(config.get("control.climb_curve", 1.5))
        # Van het midden tot de grond in fall seconden: eerst FALL_SPEEDUP_S
        # op gang komen, dan met vaste snelheid.
        fall = max(FALL_SPEEDUP_S + 0.1, float(config.get("control.fall_ms", 2200)) / 1000.0)
        self.fall_speed = (GROUND_Y - level_to_y(0.5)) / (fall - FALL_SPEEDUP_S / 2.0)
        self.fall_g = self.fall_speed / FALL_SPEEDUP_S
        self.predict = bool(config.get("control.predict", True))
        self.response = max(0.05, float(config.get("control.response_ms", 150)) / 1000.0)
        self.hop_px = float(config.get("control.hop_px", 16))
        self.idle_after = float(config.get("control.idle_after_ms", 1500)) / 1000.0
        self.idle_sink = float(config.get("control.idle_sink", 0.6))
        self.warmup_jumps = max(2, int(config.get("control.warmup_jumps", 5)))
        self.warmup_timeout = float(config.get("control.warmup_timeout_ms", 20000)) / 1000.0
        self.default_reference = float(config.get("control.default_reference_cm", 30))
        self.same_player = float(config.get("control.same_player_ms", 5000)) / 1000.0

        self.base_speed = float(config.get("game.pipe_speed", 150))
        self.base_gap = float(config.get("game.pipe_gap", 260))
        self.spacing = float(config.get("game.pipe_spacing", 460))
        self.max_gap_step = float(config.get("game.max_gap_step", 130))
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
        self.level_target = 0.5
        self.last_flap_t = -99.0
        self.last_activity = -99.0
        self.last_flight_at = -99.0
        self.last_height = None        # laatst gemeten sprong, cm
        self.last_prediction = None
        # Flap: de raaf hangt op float_y, die soepel naar base_y schuift, en
        # maakt daarbovenop bij elke afzet een wipje.
        self.last_climb = None         # hoeveel px de laatste sprong opleverde
        self.base_y = level_to_y(0.5)
        self.float_y = self.bird_y
        self.float_vy = 0.0
        self.hop_start = -99.0         # het wipje loopt van hop_start tot hop_start + period
        self.period = DEFAULT_PERIOD_S # hoe lang jouw sprongen duren, afzet tot afzet
        self._falling = True
        self._launched = False         # na het diepste punt van dit wipje ben je ook losgekomen
        self._launch_delay = 0.2       # zo lang duurt dat bij jou meestal
        self._last_bounce_t = None
        self._landed_at = None         # wanneer je uit de lucht op het doek kwam
        self._lift = 0.0               # zoveel px heeft de sprong in de lucht al opgeleverd
        self._lift_for = None          # bij de sprong die op dit moment loskwam
        self._normal = deque(maxlen=NORMAL_OVER_JUMPS)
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
        self.level_target = 0.5
        # Na game over ligt de raaf op de grond; daar zou hij meteen weer dood zijn
        self.bird_y = min(self.bird_y, FLOOR_Y)
        self.bird_vy = 0.0
        self.pipes = [Pipe(WIDTH + 200, self.random_gap_y(self.base_gap, level_to_y(0.5)),
                           self.base_gap)]
        self.state = "playing"
        if self.mode == "flap":
            # Vanaf waar hij ligt meteen een wipje, op weg naar het midden.
            # Anders valt hij terug voor je eerste afzet er is.
            self.base_y = level_to_y(0.5)
            self._falling = True
            self._lift_for, self._lift = None, 0.0
            self.flap(time.monotonic())

    def begin_run(self, now, pause):
        """Start een beurt. Een nieuwe speler meten we eerst even."""
        if self.model.reference is not None and pause <= self.same_player:
            # Dezelfde speler die na game over gewoon doorsprong: die hoeft
            # niet opnieuw in te springen.
            self.reset()
            return
        self.model.forget()
        self.score = 0
        self.pipes = []
        self.level_target = 0.5
        self.base_y = level_to_y(0.5)
        self._warmup_heights = []
        self._warmup_started = now
        self.state = "warmup"

    def finish_warmup(self):
        # De eerste sprong is meestal een aanloopje, die telt niet mee
        heights = self._warmup_heights
        if len(heights) > 2:
            heights = heights[1:]
        self._normal.clear()
        self._normal.extend(heights)
        if heights:
            self.model.reference = median(heights)
            self.set_toast("jouw normale sprong: %d cm" % round(self.model.reference), 2.5)
        else:
            # Niemand sprong echt: dan maar een gemiddelde volwassene
            self.model.reference = self.default_reference
        self.reset()

    def random_gap_y(self, gap, previous=None):
        """Kies de hoogte van het volgende gat.

        Je spronghoogte verander je niet in een keer: van je normale sprong naar
        twee keer zo hoog kost een paar stuiters opbouwen. Daarom mag het gat
        maar een beperkt stuk verspringen ten opzichte van de vorige.
        """
        margin = 90
        low = margin + gap / 2
        high = max(low + 1, HEIGHT - GROUND_H - margin - gap / 2)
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

    def on_bounce(self, bounce):
        """Het diepste punt van een landing: je wordt nu gelanceerd."""
        now = time.monotonic()
        self.last_activity = now
        # Alleen vlak na een landing uit de lucht is het een afzet. Opstappen,
        # of stilstaan en je gewicht verplaatsen, drukt het doek ook in.
        jumped = self._landed_at is not None and bounce.t - self._landed_at < CONTACT_MAX_S
        self._landed_at = None
        self.track_period(bounce.bottom if jumped else None)
        if self.state not in ("warmup", "playing"):
            return
        if self.mode == "flap":
            if jumped:
                # vanaf het echte diepste punt, dan loopt het wipje gelijk met jou
                self.launch(now, min(now, bounce.bottom))
            return
        self.last_flap_t = now
        self.sounds.play("flap")
        # Hier zit het trucje. Hoe diep je het doek indrukt zegt al hoe hoog je
        # zo gaat, dus de raaf kan meteen mee omhoog. Wachten op de gemeten
        # vluchttijd kan pas bij je volgende landing, en dan gaat de raaf
        # omhoog terwijl jij naar beneden komt.
        self.last_prediction = self.model.predict(bounce.depth)
        if self.state == "playing" and self.predict and self.last_prediction is not None:
            self.level_target = self.model.level(self.last_prediction)

    def track_period(self, t):
        """Hoe lang duurt een sprong bij jou, van afzet tot afzet? None: geen afzet."""
        if t is not None and self._last_bounce_t is not None and \
                0.25 <= t - self._last_bounce_t <= 1.5:
            # langer is een pauze, geen sprong
            self.period = t - self._last_bounce_t
        self._last_bounce_t = t

    def launch(self, now, start):
        self.last_flap_t = now
        self.sounds.play("flap")
        self.flap(start)

    def flap(self, start):
        """Een afzet: de raaf begint aan een wipje, net zo lang als jouw sprong.

        Dan is hij op zijn hoogste punt als jij dat bent.
        """
        if self._falling:
            # vanaf waar hij nu is verder
            self._falling = False
            self.float_y, self.float_vy = self.bird_y, 0.0
        self.hop_start = start
        self._launched = False

    def steer_flap(self, flight):
        """Geland: de hoogte van de raaf schuift met hoe deze sprong ging.

        Gemeten aan de vluchttijd, en meteen bij het landen. De diepte van het
        doek bij de afzet zegt te weinig over hoe hoog je gaat.
        """
        # wat hij in de lucht al kreeg, niet nog een keer
        already = self._lift if flight.takeoff == self._lift_for else 0.0
        self._lift_for, self._lift = None, 0.0
        self.last_climb = self.climb(flight.height)
        self.raise_base(self.last_climb - already)
        if flight.height >= self.model.min_height:
            self._normal.append(flight.height)
            self.model.reference = median(self._normal)

    def lift(self):
        """Hang je langer in de lucht dan normaal, dan stijgt de raaf al mee.

        Hoe hoog je gaat is pas bekend als je landt. Maar wie na een normale
        vluchttijd nog in de lucht is, springt hoger dan normaal: minstens
        g/8 * t^2. Dat stuk krijgt de raaf meteen, niet pas bij het landen.
        """
        flight = self.tracker.in_flight()
        if flight is None or not self.model.reference:
            return
        takeoff, airtime = flight
        if takeoff != self._lift_for:
            self._lift_for, self._lift = takeoff, 0.0
        credit = max(0.0, self.climb(G * airtime * airtime / 8.0))
        if credit > self._lift:
            self.raise_base(credit - self._lift)
            self._lift = credit

    def raise_base(self, px):
        # niet hoger dan dat het wipje nog onder de bovenkant past
        self.base_y = max(TOP_Y + self.flap_px, self.base_y - px)

    def climb(self, height):
        """Hoeveel px een sprong van height cm de raaf hoger brengt (negatief: lager).

        Een verhouding met je normale sprong: twee keer zo hoog is climb_px
        erbij, half zo hoog climb_px eraf. Zo speelt een kind net zo als een
        volwassene.
        """
        doublings = math.log(max(1.0, height) / self.model.reference, 2)
        doublings = max(-MAX_CLIMB_DOUBLINGS, min(MAX_CLIMB_DOUBLINGS, doublings))
        return self.climb_px * math.copysign(abs(doublings) ** self.climb_curve, doublings)

    def on_flight(self, flight):
        """Je bent geland: nu weten we precies hoe hoog de sprong was."""
        now = time.monotonic()
        self.last_activity = now
        self._landed_at = flight.landing
        # Alleen echte sprongen tellen hier. Wie net op het doek is gestapt en
        # nog stilstaat is geen speler die doorsprong.
        pause, self.last_flight_at = now - self.last_flight_at, now
        self.last_height = flight.height

        if self.state == "dead" and (now - self.dead_at) < self.restart_delay:
            self.model.learn(flight)
            return
        if self.state in ("menu", "dead"):
            self.begin_run(now, pause)
            self.model.learn(flight)
            return

        self.model.learn(flight)
        if self.state == "warmup":
            if flight.height >= self.model.min_height:
                self._warmup_heights.append(flight.height)
            if len(self._warmup_heights) >= self.warmup_jumps:
                self.finish_warmup()
        elif self.state == "playing":
            self.run_best_height = max(self.run_best_height, flight.height)
            if self.mode == "flap":
                self.steer_flap(flight)
            elif not self.predict or self.model.spring is None:
                self.level_target = self.model.level(flight.height)

    def die(self):
        if self.state != "playing":
            return
        self.state = "dead"
        self.dead_at = time.monotonic()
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
            if isinstance(event, Flight):
                self.on_flight(event)
            else:
                self.on_bounce(event)
        self.meter_peak = max(self.tracker.depth, self.meter_peak - 60.0 * dt)
        problem = self.sensor.problem
        if problem != self.reported_problem:
            # ook in het logboek, zodat je het achteraf nog terugvindt
            print("  ! %s" % problem if problem else "  sensor werkt weer")
            self.reported_problem = problem

    def set_toast(self, text, seconds=2.0):
        self.toast = text
        self.toast_until = time.monotonic() + seconds

    @property
    def bird_draw_y(self):
        """Waar de raaf nu echt hangt: zijn hoogte plus het wipje van de landing."""
        since = time.monotonic() - self.last_flap_t
        # bij flap zit het wipje al in bird_y
        if self.mode == "level" and 0.0 <= since < HOP_S:
            return self.bird_y - self.hop_px * math.sin(math.pi * since / HOP_S)
        return self.bird_y

    def steer(self, dt, now):
        if now - self.last_activity > self.idle_after:
            # Er springt niemand meer: de raaf zakt, en onder de 0 raakt hij
            # de grond.
            self.level_target = max(-0.3, self.level_target - self.idle_sink * dt)
        # Een kritisch gedempte veer naar de doelhoogte: zo vlot mogelijk erheen
        # zonder door te schieten. Na response seconden is hij er voor 95%.
        omega = 4.74 / self.response
        target = level_to_y(self.level_target)
        accel = omega * omega * (target - self.bird_y) - 2.0 * omega * self.bird_vy
        self.bird_vy += accel * dt
        self.bird_y += self.bird_vy * dt

    def bounce_coming(self, now):
        """Net geland: het diepste punt, en dus je afzet, komt er zo aan.

        Dat zien we pas als het doek alweer wat terugveert, tot een tiende
        seconde na het echte diepste punt.
        """
        return self._landed_at is not None and now - self._landed_at < CONTACT_MAX_S

    def fly(self, dt, now):
        """Flap: een wipje per sprong, bovenop een hoogte die soepel meeschuift."""
        since = now - self.hop_start
        flight = self.tracker.in_flight()
        if flight is not None and flight[0] > self.hop_start and not self._launched:
            if self._falling:
                # Los, zonder dat we een afzet zagen: de eerste sprong vanuit
                # stilstaan, of een trage afzet. Dan nu het wipje, zodat je hem
                # meteen opvangt.
                self.launch(now, now)
            else:
                self._launch_delay += 0.3 * (flight[0] - self.hop_start - self._launch_delay)
            self._launched = True
        if not self._falling:
            # ruim na wanneer je normaal loskomt, plus twee metingen om het te zien
            if not self._launched and since > 1.3 * self._launch_delay + 0.1:
                # Wel ingedrukt, niet losgekomen: je bent blijven staan. Het
                # wipje houdt op, en hij zakt verder vanaf waar hij nu is.
                self._falling = True
                self.float_y, self.float_vy = self.bird_y, min(0.0, self.bird_vy)
            elif since >= self.period and flight is None and not self.bounce_coming(now):
                # Het wipje is klaar en er komt geen afzet: meteen gaan zakken,
                # rustig op gang. Hang je nog in de lucht, dan spring je hoger
                # dan de vorige keer, en ben je net geland, dan zet je zo af:
                # dan wacht hij.
                self._falling = True
                self.float_vy = max(0.0, self.float_vy)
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
        # Dezelfde veer als bij level, maar dan naar base_y
        omega = 4.74 / self.response
        accel = omega * omega * (self.base_y - self.float_y) - 2.0 * omega * self.float_vy
        self.float_vy += accel * dt
        self.float_y += self.float_vy * dt
        # Een parabool: omhoog als jij omhoog gaat, omlaag als jij valt. Duurt
        # deze sprong langer dan de vorige, dan wacht hij onderaan op je
        # afzet: harder springen mag hem nooit eerst laten zakken.
        s = min(1.0, since / self.period)
        self.bird_y = self.float_y - 4.0 * self.flap_px * s * (1.0 - s)
        self.bird_vy = self.float_vy
        if s < 1.0:
            self.bird_vy -= 4.0 * self.flap_px * (1.0 - 2.0 * s) / self.period

    def update(self, dt):
        now = time.monotonic()
        self.scroll += self.speed * dt
        self.flash = max(0.0, self.flash - dt * 2.5)

        if self.state == "menu":
            # onder het menupaneel, zodat het vogeltje er niet achter verdwijnt
            self.bird_y = 566 + 14 * math.sin(now * 3.0)
            return

        if self.state == "dead":
            self.bird_vy = min(700.0, self.bird_vy + 1800.0 * dt)
            self.bird_y = min(GROUND_Y, self.bird_y + self.bird_vy * dt)
            if now - max(self.dead_at, self.last_activity) > BACK_TO_MENU_S:
                self.state = "menu"
                self.pipes = []
            return

        if self.mode == "flap":
            if self.state == "playing":
                self.lift()
            self.fly(dt, now)
        else:
            self.steer(dt, now)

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

        # Het wipje bij een landing telt niet mee voor botsingen: je zou anders
        # een toren raken die je met je sprong wel haalde.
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
        y = self.bird_y if self.state == "menu" else self.bird_draw_y
        screen.blit(rotated, rotated.get_rect(center=(BIRD_X, int(y))))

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
        uitleg = ("harder springen is stijgen, zachter springen is zakken" if self.mode == "flap"
                  else "hoe hoger je springt, hoe hoger de raaf vliegt")
        self._text(screen, self.font_small, uitleg,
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
        tracker, sensor, model = self.tracker, self.sensor, self.model
        now = time.monotonic()
        rust = "-" if tracker.baseline is None else "%.1f cm" % tracker.baseline
        lines = [
            "invoer: %s" % sensor.describe(),
            "fps: %d   sprongen/min: %.0f" % (self.clock.get_fps(), tracker.jumps_per_minute(now)),
            "doek: %s in rust   metingen %d, mislukt %d" % (rust, sensor.pings, sensor.misses),
        ]
        if self.mode == "flap":
            zetje = "-" if self.last_climb is None else "%+.0f px" % self.last_climb
            lines += [
                "sprong: %s   zetje: %s" % (cm(self.last_height), zetje),
                "normaal: %s   ritme: %.2f s" % (cm(model.reference), self.period),
                "hoogte: %.2f   na deze sprong: %.2f   flap" % (y_to_level(self.bird_y),
                                                              y_to_level(self.base_y)),
            ]
        else:
            lines += [
                "sprong: %s   voorspeld: %s" % (cm(self.last_height), cm(self.last_prediction)),
                "normaal: %s   veer c: %s" % (cm(model.reference),
                                              "-" if model.spring is None else "%.3f" % model.spring),
                "hoogte: %.2f   doel: %.2f   %s" % (y_to_level(self.bird_y), self.level_target,
                                                    "voorspellen" if self.predict else "meten"),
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
