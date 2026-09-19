"""Het spel: een Flappy Bird variant waarin je op de trampoline de raaf bestuurt.

Elke sprong is een wipje van de raaf: omhoog als jij omhoog gaat, omlaag als
jij valt. Hoe hoog je sprong was, vergeleken met je normale sprong, verschuift
waar hij hangt: hoger springen is stijgen, lager springen is zakken. Wie stopt
met springen, ziet hem rustig zakken en kan hem met een sprong weer opvangen.

Alles wordt getekend met vormen, er zijn geen plaatjes of fonts nodig: de
tekst staat in blokletters in pixelfont.py. De tekencode werkt op een vaste
1280x720 "logische" resolutie; pygame schaalt dat zelf naar het scherm
(SCALED), dus het vult elk beeldscherm netjes.

Om het leuk te houden zit er van alles omheen: 3-2-1-GO bij de start, een
eigen geluid voor een lage, gewone en hoge sprong, een aanmoediging bij een
superprong, en "OEF!" als je er op het nippertje doorheen kwam. De raaf
knippert met zijn ogen, kijkt blij bij een punt, en is na een botsing even
duizelig. Lief en grappig, voor alle leeftijden: geen flitsen, geen harde
klappen, en doodgaan is vooral om te lachen.
"""

import json
import math
import os
import random
import sys
import time
from collections import deque

import pygame

from . import pixelfont
from .bounce import G, Bounce, Flight, Takeoff, median
from .layout import BIRD_R, BIRD_X, GROUND_H, HEIGHT, PIPE_W, WIDTH
from .sound import RATE, Sounds
from .theme import get_theme

WHITE = (255, 255, 255)

HIGHSCORE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "highscore.json")
# Elk potje een regel: leuk om terug te zien, en handig om af te stellen (eindigen
# de meeste potjes op 2 punten, dan is het te moeilijk) of iets raars te vinden
GAMES_FILE = os.path.join(os.path.dirname(HIGHSCORE_FILE), "games.jsonl")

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

# Een voorschot bij het loskomen. Hoe hoog je gaat weten we pas zeker als je
# landt, een hele vlucht later: bij een harde sprong ging de raaf pas ~350 ms
# na je afzet omhoog, als jij alweer neerkwam. Maar hoe snel het doek je
# lanceert, zegt het al grof: op de mini-trampoline gemeten meestal 30%
# ernaast. Te grof om op te sturen, wel genoeg om te zien of een sprong
# duidelijk hoger wordt. Vanaf 1,3 keer je normale afzetsnelheid gaat de raaf
# alvast omhoog, met de helft van wat de voorspelling zou opleveren; bij het
# landen wordt het precies. In een meting van 42 sprongen gebeurde dat bij 7
# van de 12 hoge sprongen, en bij geen van de 16 gewone.
#
# Alleen omhoog. Een voorschot omlaag ving in dezelfde meting ook de lage
# sprongen, maar in de simulatie gaf een verkeerd gemeten afzet (0,3 keer
# normaal bij een gewone sprong) om de paar tientallen sprongen een dip die
# nergens op sloeg. En een lage sprong landt toch al snel.
EARLY_UP = 1.3
EARLY_SHARE = 0.5
EARLY_MAX_UP_PX = 80.0

# Klaar met meten als je laatste drie sprongen hooguit zoveel keer van elkaar
# verschillen
WARMUP_STEADY = 1.2

# Je normale sprong is de mediaan van zoveel laatste sprongen. Een paar keer
# harder of zachter om te sturen verschuift die niet, maar wie moe wordt of er
# net in komt wel. Anders zakt of stijgt de raaf bij elke sprong een stukje,
# terwijl je gewoon doorspringt.
NORMAL_OVER_JUMPS = 15

# Na game over: op het doek blijven is dezelfde speler, eraf gaan betekent dat
# je beurt voorbij is. Een leeg doek meet de sensor betrouwbaar (een paar cm
# tegen 0,3 cm ruis). Hangt het zo lang leeg, dan is wie daarna springt een
# nieuwe speler, ook als die snel opstapt: anders krijgt een kind de
# afstelling van de volwassene voor hem. Langer dan een sprong in de lucht
# duurt (op de mini-trampoline hooguit ~0,5 s), maar kort genoeg voor
# kinderen die snel wisselen.
LEFT_MAT_S = 0.7

# Op een grotere trampoline kan een hoge sprong langer dan 0,7 s duren. Dus
# telt "eraf" pas na anderhalf keer je langste vlucht van je laatste sprongen,
# en nooit korter dan LEFT_MAT_S.
LEFT_MAT_FLIGHTS = 1.5

# Zelfcorrectie in de aanloop. Denkt het spel dat je dezelfde speler bent
# (niemand stapte eraf), dan zijn je eerste sprongen na de herstart een
# controle: na het aftellen duurt het nog even voor de eerste toren er is, en
# zolang stuurt niemand. Liggen er drie zoveel naast je onthouden normale
# sprong, dan was het een wissel die het doek niet zag (de volgende stapte al
# op terwijl de vorige er nog stond), en neemt het spel ze over. Een vergissing
# kost zo hooguit drie sprongen. Je sprong varieert uit zichzelf ~12%, het
# gemiddelde van drie nog minder: 35% is ruim veilig.
CHECK_JUMPS = 3
CHECK_OFF = 1.35

# Zo lang leeg, en het spel gaat terug naar het beginscherm, met de raaf die
# de volgende lokt. Lang genoeg om vanaf de kant je score nog te lezen.
EMPTY_TO_MENU_S = 8.0

# Vangnet: zo lang niemand gesprongen, en het spel gaat hoe dan ook terug naar
# het beginscherm. Wie lang stilstaat, telt na ~30 s toch als leeg doek (zie
# STANDING_REST_S in bounce.py); dit is voor iets dat op het doek blijft liggen.
BACK_TO_MENU_S = 60.0

# 3, 2, 1, GO!: zo lang staat elk getal in beeld. De eerste toren is dan nog
# ver weg, dus het spel hoeft er niet voor stil te staan.
COUNT_STEP_S = 0.65

# Zoveel keer je normale sprong is een superprong: dat verdient een juichkreet.
# Die komt al bij het loskomen als het voorschot een duidelijk hardere afzet
# zag, want dan gaat de raaf ook al omhoog; anders bij het landen.
SUPER_JUMP = 1.6
CHEER_EVERY_S = 2.5
CHEERS = ["HOGER!", "WOEHOE!", "HOPPA!", "JAAA!", "LEKKER!"]
PRAISE = ["TOP!", "GAAF!", "KNAP!", "SUPER!", "WAUW!"]

# Het toeval voor de effecten, los van dat van de torens: veren en sterretjes
# mogen het spel niet veranderen.
FX = random.Random()

# Zo krap (px tussen raaf en toren) is op het nippertje: OEF!
NEAR_MISS_PX = 12

# Zo lang wiebelt het beeld even als je geraakt wordt
SHAKE_S = 0.25

# Zo lang zie je eerst de botsing (de raaf die valt, stuitert en duizelig
# wordt) voor het game-over-paneel komt
CRASH_S = 1.0

# Zo lang kijkt de raaf blij na een punt, en zo vaak knippert hij (seconden)
HAPPY_S = 0.5
BLINK_S = 0.14
BLINK_EVERY_S = (2.5, 5.5)

# Wat de raaf in het beginscherm zegt, om mensen te lokken, en wat hij zegt
# als hij beduusd op de kade zit
GREETINGS = ["HOI!", "SPRING MAAR!", "KOM JE?", "IK WACHT..."]
OUCH = ["OEPS!", "AU!", "OEI!", "HOPLA!"]

# Het sprongmetertje links, zoals de kop van Jut op de kermis: hoe hoog was je
# laatste sprong, vergeleken met je normale sprong? In het middenvak blijft de
# raaf op hoogte, in het groen erboven stijgt hij, in het blauw eronder zakt
# hij. Zo leer je snel hoe hard je moet springen. Bij een superprong gaat de bel.
METER = pygame.Rect(24, 196, 72, 328)
METER_UP = (84, 168, 92)
METER_NORMAL = (206, 200, 224)
METER_DOWN = (78, 116, 196)
BELL = [
    "....K....",
    "...KYK...",
    "..KYYWK..",
    "..KYYYK..",
    ".KYYYYYK.",
    "KYYYYYYYK",
    "KKKKKKKKK",
    "....K....",
]

# De raaf veert mee als hij afzet: eerst plat, dan lang, dan weer gewoon.
# (tijd sinds de afzet, breedte, hoogte)
SQUASH = [(0.0, 1.2, 0.82), (0.07, 0.9, 1.12), (0.18, 1.0, 1.0)]


def level_to_y(level):
    return FLOOR_Y - level * (FLOOR_Y - TOP_Y)


def y_to_level(y):
    return (FLOOR_Y - y) / float(FLOOR_Y - TOP_Y)


def today():
    """De datum van vandaag, voor de beste score van de dag."""
    return time.strftime("%Y-%m-%d")


def load_highscore():
    """(beste ooit, dag, beste van die dag). Een oud bestand zonder dag kan ook."""
    try:
        with open(HIGHSCORE_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        day = data.get("today") or {}
        return int(data.get("best", 0)), day.get("date"), int(day.get("best", 0))
    except Exception:
        return 0, None, 0


def save_highscore(best, day, best_today):
    try:
        with open(HIGHSCORE_FILE, "w", encoding="utf-8") as handle:
            json.dump({"best": int(best), "today": {"date": day, "best": int(best_today)}}, handle)
    except Exception:
        pass


def log_game(entry):
    """Een potje achteraan in games.jsonl. Lukt dat niet, dan speelt het spel gewoon door."""
    try:
        with open(GAMES_FILE, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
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
        self.closest = float("inf")    # hoe krap de raaf erlangs kwam, px

    @property
    def top_rect(self):
        return pygame.Rect(int(self.x), 0, PIPE_W, int(self.gap_y - self.gap / 2))

    @property
    def bottom_rect(self):
        top = int(self.gap_y + self.gap / 2)
        return pygame.Rect(int(self.x), top, PIPE_W, HEIGHT - GROUND_H - top)


class Particle:
    """Een blokje dat even rondvliegt: een veer, een stofwolkje, een sterretje."""

    __slots__ = ("x", "y", "vx", "vy", "age", "life", "color", "w", "h", "gravity", "sway")

    def __init__(self, x, y, vx, vy, life, color, w=4, h=4, gravity=0.0, sway=0.0):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.age, self.life = 0.0, life
        self.color, self.w, self.h = color, w, h
        self.gravity, self.sway = gravity, sway

    def update(self, dt):
        self.age += dt
        self.vy += self.gravity * dt
        if self.sway:
            # een veer dwarrelt: heen en weer, en valt dan langzamer
            self.vy = min(self.vy, 90.0)
            self.x += math.sin(self.age * 7.0 + self.life * 10.0) * self.sway * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        return self.age < self.life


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

        self.theme = get_theme(config.get("display.theme", "arcade"))
        self.show_debug = bool(config.get("display.show_debug", False))
        self.fps = int(config.get("display.fps", 60))
        self.fullscreen = bool(config.get("display.fullscreen", True))

        self.screen = None
        self.clock = None
        self.running = True
        self.state = "menu"
        self.score = 0
        # de beste ooit, en de beste van vandaag: die laatste is voor de meeste
        # bezoekers haalbaar, en dat houdt het spannend
        self.best, self.day, self.best_today = load_highscore()
        self.new_today = False
        self.toast = ""
        self.toast_until = 0.0
        self.scroll = 0.0
        self.dead_at = 0.0

        self.bird_y = level_to_y(0.5)
        self.bird_vy = 0.0
        self.last_flap_t = -99.0
        self.last_activity = -99.0
        self.last_height = None        # laatst gemeten sprong, cm
        self.reference = None          # je normale sprong, cm
        self._normal = deque(maxlen=NORMAL_OVER_JUMPS)
        self._normal_speed = deque(maxlen=NORMAL_OVER_JUMPS)   # en je afzetsnelheid, cm/s
        self._cheered = False          # deze sprong werd al bij het loskomen gevierd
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
        self._takeoff = None           # (loskomen, base_y toen, voorschot px) van de sprong in de lucht
        self._free_since = None        # sinds wanneer het doek vrij hangt
        self._left_after_death = False
        self.run_best_height = 0.0
        self.run_started = 0.0         # voor het logboek: wanneer deze beurt begon,
        self.run_jumps = 0             # hoeveel sprongen,
        self.run_early = 0             # en hoe vaak het voorschot aansloeg
        self.meter_peak = 0.0
        self.reported_problem = None
        self.pipes = []
        self._warmup_heights = []
        self._warmup_speeds = []
        self._warmup_started = 0.0

        # alles wat het leuk maakt om naar te kijken
        self.sounds = Sounds(enabled=False)
        self.particles = []
        self.floaters = []             # teksten die even opstijgen: HOGER!, OEF!
        self.shake_until = -99.0
        self.score_pop_at = -99.0
        self.count_start = None        # 3, 2, 1, GO!
        self.count_stage = -1
        self.daytime = 0.0             # loopt op met de score: van ochtend naar nacht
        self.new_record = False
        self.ouch = OUCH[0]
        self.last_ratio = 1.0          # laatste sprong gedeeld door je normale sprong
        self.last_cheer = -99.0
        self._check = None             # sprongen ter controle na een herstart, zie CHECK_JUMPS
        self._flight_times = deque(maxlen=NORMAL_OVER_JUMPS)   # voor LEFT_MAT_FLIGHTS
        self.meter = 0.0               # waar het blokje in het metertje staat, in verdubbelingen
        self.meter_target = 0.0        # en waar het naartoe gaat
        self.bell_at = -99.0
        self._bell = None
        self._bird_cache = {}
        self._panels = {}
        self.blink_until = -99.0
        self.next_blink = 0.0
        self.face_frames = {}
        self.star = None

    # -- opstarten ---------------------------------------------------------

    def setup_display(self):
        if sys.platform == "darwin":
            # Zonder dit verhuist macOS een fullscreen venster naar een eigen
            # Space. Je terminal blijft dan gewoon in beeld en het lijkt alsof
            # er niets gebeurt, terwijl het spel op een ander bureaublad draait.
            os.environ.setdefault("SDL_VIDEO_MAC_FULLSCREEN_SPACES", "0")
        # Voor pygame.init(): die opent de mixer anders al in stereo op 44,1 kHz.
        # Een kleine buffer (256 samples, 12 ms) zodat het fluitje klinkt als
        # je springt, niet een tel later. Zonder mixer (of geluidskaart) speelt
        # het spel gewoon stil.
        try:
            pygame.mixer.pre_init(RATE, -16, 1, 256)
        except (AttributeError, NotImplementedError, pygame.error):
            pass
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
        dead = self.theme.make_dead_frame()
        self.dead_frame = dead.convert_alpha() if dead is not None else None
        for face in ("blink", "happy", "dazed"):
            frames = self.theme.make_face_frames(face)
            if frames:
                self.face_frames[face] = [f.convert_alpha() for f in frames]
        self.star = self.theme.make_star()
        # Als het scherm schudt, eerst hierop tekenen en dan verschoven neerzetten
        self.canvas = pygame.Surface((WIDTH, HEIGHT)).convert()
        self.sounds = Sounds(self.config.get("sound.enabled", True),
                             music=self.config.get("sound.music", True),
                             music_volume=self.config.get("sound.music_volume", 0.2))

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

    def reset(self, count_delay=0.0, check=False):
        """Een nieuwe beurt, meteen spelen. De eerste toren is nog ver weg: in
        die tijd telt het spel af. check: controleer in die aanloop of je
        normale sprong nog klopt (zie CHECK_JUMPS)."""
        self._check = [] if check else None
        self.score = 0
        self.new_record = self.new_today = False
        self.run_best_height = 0.0
        self.run_started = time.monotonic()
        self.run_jumps = self.run_early = 0
        self.meter = self.meter_target = 0.0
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
        self.count_start = now + count_delay
        self.count_stage = -1
        self.sounds.music_on()

    def begin_run(self, now):
        """Start een beurt. Een nieuwe speler meten we eerst even."""
        self.sounds.play("coin")
        self.sounds.music_on()
        if self.reference is not None and not self._left_after_death:
            # Dezelfde speler: bleef na game over op het doek, en springt
            # weer. Die hoeft niet opnieuw in te springen, ook niet als hij
            # eerst rustig zijn score las. Wel even controleren.
            self.reset(check=True)
            return
        self._flight_times.clear()
        self.reference = None
        self.score = 0
        self.pipes = []
        self.base_y = level_to_y(0.5)
        self._warmup_heights = []
        self._warmup_speeds = []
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
        self._normal_speed.clear()
        self._normal_speed.extend(v for v in self._warmup_speeds[-3:] if v)
        if heights:
            self.reference = median(heights)
            self.set_toast("jouw normale sprong: %d cm" % round(self.reference), 2.5)
        else:
            # Niemand sprong echt: dan maar een gewone sprong op een mini-trampoline
            self.reference = self.default_reference
        self.sounds.play("ready")
        # Eerst het akkoordje, dan pas aftellen. Werd er te weinig gemeten
        # (het meten duurde te lang), dan in de aanloop nog even controleren.
        self.reset(count_delay=0.6, check=len(heights) < 3)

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
        if self.state in ("warmup", "playing"):
            # een wolkje lucht onder de vleugels
            for _ in range(3):
                self.particles.append(Particle(
                    BIRD_X - 24 + FX.uniform(-8, 8), self.bird_y + 20,
                    FX.uniform(-110, -40), FX.uniform(10, 70),
                    FX.uniform(0.25, 0.4), (236, 240, 255)))

    def on_takeoff(self, takeoff):
        """Je komt los van het doek. Telt nog niet als springen: dat doet pas
        de landing, want van het doek stappen lijkt hier ook op."""
        now = time.monotonic()
        if self.state not in ("warmup", "playing"):
            return
        if self._falling:
            # Los zonder dat we een afzet zagen: de eerste sprong vanuit
            # stilstaan. Dan nu het wipje, zodat je hem meteen opvangt.
            self.hop(now, now + self.period)
        if self.state == "playing":
            early = self.early_climb(takeoff)
            self._takeoff = (takeoff.t, self.base_y, early)
            self.run_early += early > 0
            # het feestje nu al, terwijl je de lucht in gaat, en het blokje in
            # het metertje schiet alvast omhoog
            self._cheered = early > 0
            if self._cheered:
                guess = 2.0 * math.log(takeoff.speed / median(self._normal_speed), 2)
                self.meter_target = max(self.meter_target, min(MAX_CLIMB_DOUBLINGS, guess))
                self.celebrate(now)

    def early_climb(self, takeoff):
        """Het voorschot in px, uit hoe snel het doek je lanceerde.

        Alleen als de sprong duidelijk hoger wordt dan normaal, zie EARLY_UP.
        Met een voorspelde hoogte van (snelheid / normaal)^2 keer je normale
        sprong: h = v^2 / 2g.
        """
        if takeoff.from_standing or not takeoff.speed or len(self._normal_speed) < 3:
            return 0.0
        ratio = takeoff.speed / median(self._normal_speed)
        if ratio < EARLY_UP:
            return 0.0
        guess = EARLY_SHARE * self.climb(self.reference * ratio ** 2)
        return max(0.0, min(EARLY_MAX_UP_PX, guess))

    def lift(self):
        """De raaf gaat al mee terwijl je in de lucht hangt.

        Hoe hoog je gaat is pas zeker als je landt. Maar er is een voorschot
        uit je afzetsnelheid (zie early_climb), en wie na een normale
        vluchttijd nog in de lucht is, springt sowieso hoger dan normaal:
        minstens g/8 * t^2. Van die twee krijgt de raaf meteen het meeste.
        Duurt het langer dan een echte sprong kan, dan is het een meetfout, en
        gaat hij terug naar waar hij bij het loskomen was.
        """
        flight = self.tracker.in_flight()
        if flight is None or self._takeoff is None or flight[0] != self._takeoff[0]:
            return
        start, early = self._takeoff[1], self._takeoff[2]
        at_least = G * flight[1] ** 2 / 8.0
        if at_least > IMPLAUSIBLE * self.reference:
            self.set_base(start)
            return
        airtime = self.climb(min(at_least, LIFT_MAX * self.reference))
        self.set_base(start - max(early, airtime, 0.0))

    def on_flight(self, flight):
        """Je bent geland: nu weten we precies hoe hoog de sprong was."""
        now = time.monotonic()
        self.last_activity = now
        # Alleen echte sprongen tellen hier. Wie net op het doek is gestapt en
        # nog stilstaat is geen speler die doorsprong.
        self.last_height = flight.height

        if self.state == "dead" and (now - self.dead_at) < self.restart_delay:
            return
        if self.state in ("menu", "dead"):
            self.begin_run(now)
            return
        if self.state == "warmup":
            # een sprong vanuit stilstaan is een aanloopje, geen normale sprong
            if flight.height >= MIN_HEIGHT_CM and not flight.from_standing:
                self._warmup_heights.append(flight.height)
                self._warmup_speeds.append(flight.speed)
                self._flight_times.append(flight.duration)
                # elke gemeten sprong een toon hoger
                self.sounds.warmup_note(len(self._warmup_heights) - 1)
            else:
                self.sounds.play("jump")
            if self.warmed_up():
                self.finish_warmup()
        elif self.state == "playing":
            self.steer(flight)
            self.jump_feedback(flight, now)

    def jump_feedback(self, flight, now):
        """Hoor (en soms zie) je hoe je sprong was: lager, gewoon, hoger of super.

        Werd de sprong bij het loskomen al gevierd, dan niet nog een keer.
        """
        cheered, self._cheered = self._cheered, False
        if cheered and self.last_climb > 0:
            return
        if self.last_ratio >= SUPER_JUMP and not flight.from_standing and self.last_climb > 0:
            self.celebrate(now)
        elif self.last_climb > 0:
            self.sounds.play("jump_high")
        elif self.last_climb < 0:
            self.sounds.play("jump_low")
        else:
            self.sounds.play("jump")

    def celebrate(self, now):
        """Een superprong: een lang fluitje omhoog, sterretjes, een juichkreet, en
        de bel van het metertje."""
        self.sounds.play("jump_super")
        self.bell_at = now
        for _ in range(8):
            self.particles.append(Particle(
                BIRD_X + FX.uniform(-30, 30), self.bird_y + FX.uniform(-20, 30),
                FX.uniform(-60, 60), FX.uniform(40, 140),
                FX.uniform(0.3, 0.55), FX.choice([(255, 208, 64), (255, 255, 255)])))
        if now - self.last_cheer > CHEER_EVERY_S:
            self.last_cheer = now
            self.float_text(FX.choice(CHEERS), BIRD_X + 150, self.bird_y - 70, self.theme.gold)

    def steer(self, flight):
        """Geland: de raaf schuift met hoe hoog deze sprong was, t.o.v. je normale sprong.

        Gemeten aan de vluchttijd. De diepte van het doek bij de afzet zegt te
        weinig over hoe hoog je gaat.
        """
        self.last_ratio = flight.height / self.reference
        start = self.base_y
        if self._takeoff is not None and self._takeoff[0] == flight.takeoff:
            start = self._takeoff[1]    # wat hij in de lucht al kreeg, telt nu opnieuw
        self._takeoff = None
        if flight.height > IMPLAUSIBLE * self.reference:
            self.set_base(start)
            self.last_climb = 0.0
            return
        self.run_best_height = max(self.run_best_height, flight.height)
        self.run_jumps += 1
        doublings = math.log(max(0.05, self.last_ratio), 2)
        self.meter_target = max(-MAX_CLIMB_DOUBLINGS, min(MAX_CLIMB_DOUBLINGS, doublings))
        self.last_climb = self.climb(flight.height)
        if flight.from_standing:
            # het aanloopje vanuit stilstaan: wie weer begint, zakt daar niet van
            self.last_climb = max(0.0, self.last_climb)
        self.set_base(start - self.last_climb)
        if flight.height >= MIN_HEIGHT_CM and not flight.from_standing:
            self._normal.append(flight.height)
            self._flight_times.append(flight.duration)
            self.reference = median(self._normal)
            if flight.speed:
                self._normal_speed.append(flight.speed)
            self.check_normal(flight)

    def check_normal(self, flight):
        """Klopt je normale sprong nog? Zie CHECK_JUMPS. Alleen in de aanloop
        na een herstart, voor de eerste punt."""
        if self._check is None:
            return
        if self.score > 0:
            self._check = None
            return
        self._check.append(flight)
        if len(self._check) < CHECK_JUMPS:
            return
        heights = [f.height for f in self._check]
        seen = median(heights)
        off = max(seen / self.reference, self.reference / seen)
        if off > CHECK_OFF:
            # een andere speler dan we dachten: zijn sprongen worden de nieuwe normaal
            self._normal.clear()
            self._normal.extend(heights)
            self._normal_speed.clear()
            self._normal_speed.extend(f.speed for f in self._check if f.speed)
            self._flight_times.clear()
            self._flight_times.extend(f.duration for f in self._check)
            self.reference = seen
            self.set_base(level_to_y(0.5))
            self.set_toast("jouw normale sprong: %d cm" % round(seen), 2.5)
        self._check = None

    def left_mat_s(self):
        """Zo lang moet het doek leeg zijn voor het "eraf" is, zie LEFT_MAT_FLIGHTS."""
        longest = max(self._flight_times) if self._flight_times else 0.0
        return max(LEFT_MAT_S, LEFT_MAT_FLIGHTS * longest)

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
        self.bird_vy = -180.0          # een klein sprongetje van schrik
        self.count_start = None
        self.floaters = []
        self.shake_until = self.dead_at + SHAKE_S
        self.new_day()
        self.new_record = self.score > self.best
        self.new_today = not self.new_record and self.score > max(0, self.best_today)
        self.ouch = FX.choice(OUCH)
        self.sounds.music_off()
        self.sounds.play("record" if self.new_record or self.new_today else "gameover")
        # een paar veertjes die rustig naar beneden dwarrelen
        colors = [(52, 50, 80), (92, 90, 140)]
        for _ in range(6):
            self.particles.append(Particle(
                BIRD_X + FX.uniform(-16, 16), self.bird_y + FX.uniform(-12, 12),
                FX.uniform(-90, 90), FX.uniform(-170, -50),
                FX.uniform(1.6, 2.4), FX.choice(colors), w=8, h=4,
                gravity=260.0, sway=FX.uniform(50, 90)))
        if self.bird_y >= GROUND_Y - 1:
            self.dust(BIRD_X, GROUND_Y + BIRD_R)
        if self.new_record or self.new_today:
            self.best = max(self.best, self.score)
            self.best_today = self.score
            save_highscore(self.best, self.day, self.best_today)
        log_game({
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "score": self.score,
            "seconds": round(self.dead_at - self.run_started, 1),
            "jumps": self.run_jumps,
            "normal_cm": round(self.reference or 0.0, 1),
            "highest_cm": round(self.run_best_height, 1),
            "early": self.run_early,
            "record": self.new_record,
            "best_today": self.new_today,
            "sensor": self.sensor.name,
        })

    def new_day(self):
        """Is het een nieuwe dag, dan begint de beste van vandaag weer bij nul.
        Het spel draait op de Pi dagen achter elkaar door."""
        if self.day != today():
            self.day, self.best_today = today(), 0

    def dust(self, x, y):
        for _ in range(10):
            self.particles.append(Particle(
                x + FX.uniform(-20, 20), y - 4, FX.uniform(-180, 180),
                FX.uniform(-200, -40), FX.uniform(0.35, 0.7), (214, 198, 168),
                gravity=600.0))

    def float_text(self, text, x, y, color, life=1.0):
        """Een tekst die even opstijgt en dan weg is."""
        self.floaters.append([text, float(x), float(y), time.monotonic(), life, color])

    def on_score(self, pipe):
        """Door een gat heen: muntje, en af en toe wat extra's."""
        now = time.monotonic()
        self.score_pop_at = now
        if self.score % 10 == 0:
            self.sounds.play("milestone")
            self.float_text(FX.choice(PRAISE), BIRD_X + 150, self.bird_y - 70, self.theme.gold)
        else:
            self.sounds.play("score")
        if pipe.closest < NEAR_MISS_PX:
            self.sounds.play("phew")
            self.float_text("OEF!", BIRD_X + 110, self.bird_y + 60, WHITE, life=0.8)
        for _ in range(6):
            angle = FX.uniform(0, 2 * math.pi)
            speed = FX.uniform(80, 200)
            self.particles.append(Particle(
                BIRD_X + 10, self.bird_y, math.cos(angle) * speed, math.sin(angle) * speed,
                FX.uniform(0.25, 0.45), (255, 208, 64), gravity=300.0))

    def update_effects(self, dt, now):
        """Deeltjes, de tijd van de dag en het aftellen. Los van het spel zelf."""
        if self.particles:
            self.particles = [p for p in self.particles if p.update(dt)][-200:]
        if self.floaters:
            self.floaters = [f for f in self.floaters if now - f[3] < f[4]]
        target = self.score if self.state in ("playing", "dead") else 0.0
        self.daytime += (target - self.daytime) * min(1.0, dt * 1.5)
        self.meter += (self.meter_target - self.meter) * min(1.0, dt * 14.0)
        if now >= self.next_blink:
            self.blink_until = now + BLINK_S
            self.next_blink = now + FX.uniform(*BLINK_EVERY_S)
        if self.count_start is not None and now >= self.count_start:
            stage = int((now - self.count_start) // COUNT_STEP_S)
            if stage > self.count_stage:
                self.count_stage = stage
                if stage < 3:
                    self.sounds.play("count")
                elif stage == 3:
                    self.sounds.play("go")
                else:
                    self.count_start = None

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

                self.sounds.tick()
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
        self.update_effects(dt, now)

        if self.state == "menu":
            # onder het menupaneel, zodat het vogeltje er niet achter verdwijnt
            self.bird_y = 578 + 10 * math.sin(now * 3.0)
            return

        # Van het doek stappen lijkt voor de sensor op een sprong: daarom op
        # hoe lang het doek vrij hangt, niet op of er iemand in de lucht is.
        if self.tracker.on_mat:
            self._free_since = None
        elif self._free_since is None:
            self._free_since = now

        if self.state == "dead":
            if self._free_since is not None and now - self._free_since > self.left_mat_s():
                self._left_after_death = True
            if self.bird_y < GROUND_Y or self.bird_vy < 0:
                self.bird_vy = min(700.0, self.bird_vy + 1800.0 * dt)
                self.bird_y += self.bird_vy * dt
            if self.bird_y >= GROUND_Y:
                # op de kade: een keer stuiteren, dan blijft hij duizelig zitten
                self.bird_y = GROUND_Y
                if self.bird_vy > 250.0:
                    self.dust(BIRD_X, GROUND_Y + BIRD_R)
                    self.bird_vy = -self.bird_vy * 0.35
                else:
                    self.bird_vy = 0.0
            empty_long = self._free_since is not None and now - self._free_since > EMPTY_TO_MENU_S
            if empty_long or now - max(self.dead_at, self.last_activity) > BACK_TO_MENU_S:
                self.state = "menu"
                self.pipes = []
                self._left_after_death = True     # wie nu springt, is een nieuwe bezoeker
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
                self.on_score(pipe)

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
            if bird_rect.right > pipe.x and bird_rect.left < pipe.x + PIPE_W:
                pipe.closest = min(pipe.closest, bird_rect.top - pipe.top_rect.bottom,
                                   pipe.bottom_rect.top - bird_rect.bottom)

    # -- tekenen -----------------------------------------------------------

    def draw(self):
        now = time.monotonic()
        screen = self.screen
        shaking = now < self.shake_until
        world = self.canvas if shaking else screen

        self.theme.set_daytime(self.daytime)
        self.theme.draw_sky(world, self.background, self.scroll)
        self.theme.draw_far(world, self.scroll)
        for pipe in self.pipes:
            self.theme.draw_obstacle(world, pipe)
        self.theme.draw_ground(world, self.scroll)
        self.draw_bird(world)
        for p in self.particles:
            world.fill(p.color, (int(p.x), int(p.y), p.w, p.h))
        if self.state == "dead":
            self.draw_dizzy(world, now)

        if shaking:
            # een kort wiebeltje heen en weer, twee blokjes ver en uitdempend
            left = (self.shake_until - now) / SHAKE_S
            dx = 4 * int(round(math.sin(now * 70.0) * 2.0 * min(1.0, left * 1.5)))
            screen.fill(self.theme.ink)
            screen.blit(self.canvas, (dx, 0))

        if self.state == "playing":
            self.draw_meter(screen, now)
            self.draw_score(screen)
            self.draw_countdown(screen, now)
        elif self.state == "menu":
            self.draw_menu(screen, now)
        elif self.state == "warmup":
            self.draw_warmup(screen)
        elif now - self.dead_at < CRASH_S:
            self.draw_score(screen)
        else:
            self.draw_gameover(screen, now)
        if self.state == "dead" and self.bird_y >= GROUND_Y and self.bird_vy == 0.0:
            self.draw_bubble(screen, self.ouch, (BIRD_X + 64, int(self.bird_y) - 12))
        self.draw_floaters(screen, now)

        if self.show_debug:
            self.draw_debug(screen)

        if self.reported_problem:
            self.draw_problem(screen, self.reported_problem)

        if self.toast and self.state == "playing" and now < self.toast_until:
            # onder de score, en alleen tijdens het spelen: anders valt hij
            # over de score of over het game-over-paneel
            label = pixelfont.render(self.toast, 3, WHITE, outline=None)
            box = label.get_rect(midtop=(WIDTH // 2, 184))
            self.draw_panel(screen, box.inflate(40, 28))
            screen.blit(label, box)

    def draw_problem(self, screen, problem):
        """Op de trampoline staat geen toetsenbord: zeg in beeld wat er mis is."""
        label = pixelfont.render(problem, 3, WHITE, outline=None)
        box = label.get_rect(center=(WIDTH // 2, HEIGHT - GROUND_H // 2))
        screen.fill(self.theme.accent, box.inflate(40, 24))
        screen.fill((150, 24, 32), box.inflate(32, 16))
        screen.blit(label, box)

    def draw_dizzy(self, screen, now):
        """Sterretjes die rond zijn kop draaien, zoals in een tekenfilm."""
        if self.star is None or self.bird_y < GROUND_Y or self.bird_vy != 0.0:
            return
        center_x, center_y = BIRD_X + 20, self.bird_y - 34
        for i in range(3):
            angle = now * 3.0 + i * 2.0 * math.pi / 3.0
            x = center_x + math.cos(angle) * 44
            y = center_y + math.sin(angle) * 12
            screen.blit(self.star, self.star.get_rect(center=(int(x) // 4 * 4, int(y) // 4 * 4)))

    def squash(self, now):
        """Hoeveel breder en lager de raaf is: hij veert mee met je afzet."""
        if self.state not in ("warmup", "playing") or self._falling:
            return 1.0, 1.0
        t = now - self.hop_start
        for (t0, w0, h0), (t1, w1, h1) in zip(SQUASH, SQUASH[1:]):
            if t0 <= t < t1:
                f = (t - t0) / (t1 - t0)
                return w0 + (w1 - w0) * f, h0 + (h1 - h0) * f
        return 1.0, 1.0

    def bird_face(self, now):
        """Welk gezicht: blij na een punt of een superprong, anders af en toe knipperen."""
        if self.state == "dead":
            return "dazed"
        if self.state == "playing" and (now - self.score_pop_at < HAPPY_S or
                                        now - self.last_cheer < HAPPY_S):
            return "happy"
        if self.state == "menu" and self.waving(now):
            return "happy"
        if now < self.blink_until:
            return "blink"
        return None

    @staticmethod
    def waving(now):
        """In het beginscherm zwaait de raaf af en toe met zijn vleugel."""
        return now % 4.0 < 0.9

    def draw_bird(self, screen):
        now = time.monotonic()
        angle = max(-70.0, min(25.0, -self.bird_vy * 0.08))
        # net na een landing de slag omlaag, dan omhoog, daarna zweven
        since = now - self.last_flap_t
        frame = 1 if since < 0.10 else 2 if since < 0.24 else 0
        if self.state == "menu":
            angle = 0.0
            frame = (2, 0)[int(now * 7) % 2] if self.waving(now) else 0
        face = self.bird_face(now)
        if self.state == "dead" and (self.bird_y < GROUND_Y or self.dead_frame is None
                                     or "dazed" not in self.face_frames):
            # tijdens de val: vleugels omhoog van schrik
            face, frame = "dead", 0
        elif self.state == "dead":
            angle, frame = 0.0, 0     # beduusd op de kade
        if face == "dead":
            base = self.dead_frame if self.dead_frame is not None else self.bird_frames[0]
        elif face in self.face_frames:
            base = self.face_frames[face][frame]
        else:
            base = self.bird_frames[frame]
        sx, sy = self.squash(now)
        size = (max(1, int(round(base.get_width() * sx))), max(1, int(round(base.get_height() * sy))))
        halo = self.theme.bird_halo()
        # de hoek afronden op 5 graden, dan hoeft hij maar een keer per stand
        # gedraaid te worden in plaats van elk frame opnieuw
        key = (face, frame, int(round(angle / 5.0)), size, halo)
        bird = self._bird_cache.get(key)
        if bird is None:
            if size != base.get_size():
                base = pygame.transform.scale(base, size)
            if halo:
                base = with_halo(base, halo)
            # Eerst draaien, dan pas opblazen: zo blijft ook een schuine raaf
            # uit hele blokjes bestaan.
            bird = pygame.transform.rotate(base, key[2] * 5.0)
            pixel = self.theme.pixel
            if pixel > 1:
                bird = pygame.transform.scale(bird, (bird.get_width() * pixel, bird.get_height() * pixel))
            if len(self._bird_cache) > 400:
                self._bird_cache.clear()
            self._bird_cache[key] = bird
        screen.blit(bird, bird.get_rect(center=(BIRD_X, int(self.bird_y))))

    def say(self, screen, text, pos, size, color=None, anchor="center", shadow=None):
        color = self.theme.text if color is None else color
        return pixelfont.draw(screen, text, pos, size, color, anchor=anchor,
                              outline=self.theme.ink, shadow=shadow)

    @staticmethod
    def bob(now, speed=3.5):
        """Zacht op en neer deinen, in hele blokjes: vriendelijker dan knipperen."""
        return 4 * int(round(math.sin(now * speed)))

    def draw_score(self, screen):
        pop = (time.monotonic() - self.score_pop_at) / 0.25
        size = 12 + (int(round(3 * (1.0 - pop))) if pop < 1.0 else 0)
        self.say(screen, str(self.score), (WIDTH // 2, 84), size, shadow=self.theme.shadow)
        if self.last_height is not None:
            self.say(screen, "sprong %d cm" % round(self.last_height), (WIDTH // 2, 158), 3,
                     self.theme.text_dim)

    def draw_meter(self, screen, now):
        """Het sprongmetertje: je laatste sprong ten opzichte van je normale."""
        rect = METER
        self.draw_panel(screen, rect)
        track = pygame.Rect(rect.left + 20, rect.top + 56, 32, rect.height - 76)
        half = track.height / 2.0

        def y_of(doublings):
            return int(track.centery - doublings / MAX_CLIMB_DOUBLINGS * half) // 4 * 4

        top, bottom = y_of(self.steady), y_of(-self.steady)
        screen.fill(METER_UP, (track.left, track.top, track.width, top - track.top))
        screen.fill(METER_NORMAL, (track.left, top, track.width, bottom - top))
        screen.fill(METER_DOWN, (track.left, bottom, track.width, track.bottom - bottom))
        # pijltjes: omhoog in het groen, omlaag in het blauw
        for center_y, up in (((track.top + top) // 2, True), ((bottom + track.bottom) // 2, False)):
            for i in range(3):
                row = center_y - 6 + 4 * i if up else center_y + 6 - 4 * i
                screen.fill(WHITE, (track.centerx - 2 - 4 * i, row, 4 + 8 * i, 4))

        # het blokje, zoals het gewicht van de kop van Jut
        puck = pygame.Rect(0, 0, track.width + 16, 16)
        puck.center = (track.centerx, y_of(self.meter))
        screen.fill(self.theme.ink, puck)
        screen.fill(self.theme.accent, puck.inflate(-8, -8))
        screen.fill(WHITE, (puck.left + 4, puck.top + 4, 8, 4))

        # de bel: rinkelt bij een superprong
        if self._bell is None:
            colors = {"K": self.theme.ink, "Y": self.theme.gold, "W": WHITE}
            small = pygame.Surface((len(BELL[0]), len(BELL)), pygame.SRCALPHA)
            for y, row in enumerate(BELL):
                for x, cell in enumerate(row):
                    if cell != ".":
                        small.set_at((x, y), colors[cell])
            self._bell = pygame.transform.scale(small, (small.get_width() * 4, small.get_height() * 4))
        age = now - self.bell_at
        shake = 0
        if age < 0.7:
            shake = 4 * int(round(math.sin(age * 45.0) * 2.0 * (1.0 - age / 0.7)))
            for side in (-1, 1):       # ding-streepjes
                x = rect.centerx + side * 26
                screen.fill(self.theme.gold, (x - 2, rect.top + 18, 4, 8))
                screen.fill(self.theme.gold, (x + side * 6 - 2, rect.top + 12, 4, 4))
        screen.blit(self._bell, self._bell.get_rect(midtop=(rect.centerx + shake, rect.top + 12)))

    def draw_countdown(self, screen, now):
        if self.count_start is None or now < self.count_start:
            return
        elapsed = now - self.count_start
        stage = int(elapsed // COUNT_STEP_S)
        if stage > 3:
            return
        # elk getal wipt even op en zakt dan terug
        f = (elapsed % COUNT_STEP_S) / COUNT_STEP_S
        size = 18 + int(round(4 * (1.0 - f) ** 2))
        text, color = ("GO!", self.theme.gold) if stage == 3 else (str(3 - stage), WHITE)
        self.say(screen, text, (WIDTH // 2, HEIGHT // 2 + 10), size, color, shadow=self.theme.shadow)

    def draw_floaters(self, screen, now):
        for text, x, y, born, life, color in self.floaters:
            age = now - born
            size = 6 if age > 0.08 else 7
            self.say(screen, text, (x, y - 60 * age), size, color, shadow=self.theme.shadow)

    def draw_panel(self, screen, rect):
        """Een paneel met een zachte rand en ronde hoekjes."""
        panel = self._panels.get(rect.size)
        if panel is None:
            w, h = rect.size
            panel = pygame.Surface(rect.size, pygame.SRCALPHA)
            panel.fill(self.theme.panel, (4, 8, w - 8, h - 16))
            panel.fill(self.theme.panel, (8, 4, w - 16, h - 8))
            edge = self.theme.panel_edge
            for part in ((8, 0, w - 16, 4), (8, h - 4, w - 16, 4), (0, 8, 4, h - 16), (w - 4, 8, 4, h - 16),
                         (4, 4, 4, 4), (w - 8, 4, 4, 4), (4, h - 8, 4, 4), (w - 8, h - 8, 4, 4)):
                panel.fill(edge, part)
            if len(self._panels) > 40:
                self._panels.clear()
            self._panels[rect.size] = panel
        screen.blit(panel, rect.topleft)

    def draw_bubble(self, screen, text, bottomleft):
        """Een tekstwolkje, met een puntje naar de raaf."""
        label = pixelfont.render(text, 3, self.theme.ink, outline=None)
        box = label.get_rect(bottomleft=bottomleft).inflate(32, 24)
        box.bottomleft = bottomleft
        edge, fill = self.theme.ink, self.theme.bubble
        screen.fill(edge, box.inflate(0, -8))
        screen.fill(edge, box.inflate(-8, 0))
        screen.fill(fill, box.inflate(-8, -16))
        screen.fill(fill, box.inflate(-16, -8))
        # het puntje, linksonder
        for i, width in enumerate((16, 12, 8, 4)):
            screen.fill(edge, (box.left + 12, box.bottom - 4 + i * 4, width + 4, 4))
            screen.fill(fill, (box.left + 16, box.bottom - 4 + i * 4, width - 4, 4))
        screen.blit(label, label.get_rect(center=box.center))

    @property
    def simulated(self):
        return self.sensor.name == "simulatie"

    def draw_menu(self, screen, now):
        self.say(screen, self.theme.title, (WIDTH // 2, 124), 13, shadow=self.theme.accent)
        rect = pygame.Rect(0, 0, 880, 300)
        rect.midtop = (WIDTH // 2, 220)
        self.draw_panel(screen, rect)
        prompt = "SPATIE om te beginnen" if self.simulated else "SPRING om te beginnen"
        self.say(screen, prompt, (WIDTH // 2, rect.top + 64 + self.bob(now)), 5, self.theme.gold)
        self.say(screen, "hoger springen = stijgen", (WIDTH // 2, rect.top + 130), 4, self.theme.text_dim)
        self.say(screen, "lager springen = zakken", (WIDTH // 2, rect.top + 170), 4, self.theme.text_dim)
        self.new_day()
        self.say(screen, "beste vandaag: %d   ooit: %d" % (self.best_today, self.best),
                 (WIDTH // 2, rect.top + 236), 4)
        how = ("simulatie: spatie = springen, pijltjes = hoger / lager" if self.simulated
               else "D = meter   F = volledig scherm   Esc = stoppen")
        self.say(screen, how, (WIDTH // 2, HEIGHT - 28), 2, self.theme.text_faint)
        if self.waving(now):
            greeting = GREETINGS[int(now // 4.0) % len(GREETINGS)]
            self.draw_bubble(screen, greeting, (BIRD_X + 44, int(self.bird_y) - 36))

    def draw_warmup(self, screen):
        # rechts van de raaf: die moet je juist zien meewippen bij elke sprong
        now = time.monotonic()
        rect = pygame.Rect(0, 0, 720, 250)
        rect.center = (WIDTH // 2 + 160, HEIGHT // 2 - 60)
        self.draw_panel(screen, rect)
        self.say(screen, "even je sprong meten", (rect.centerx, rect.top + 62), 5)
        if len(self._warmup_heights) >= self.warmup_jumps:
            # Genoeg sprongen, maar de laatste drie liggen nog niet dicht bij
            # elkaar (je bouwt nog op). Zeg dat, anders lijkt het vast te zitten.
            self.say(screen, "nog een paar, steeds even hoog", (rect.centerx, rect.top + 124 + self.bob(now)),
                     3, self.theme.gold)
        else:
            self.say(screen, "spring zoals je normaal springt", (rect.centerx, rect.top + 124), 3,
                     self.theme.text_dim)

        # hartjes die vollopen, zodat je ziet hoe lang het nog duurt
        done = len(self._warmup_heights)
        step = 56
        left = rect.centerx - (self.warmup_jumps - 1) * step // 2
        for i in range(self.warmup_jumps):
            if i < done:
                self.say(screen, "\u2665", (left + i * step, rect.top + 190), 6, self.theme.accent)
            else:
                self.say(screen, "\u2661", (left + i * step, rect.top + 190), 6, self.theme.text_faint)

    def draw_gameover(self, screen, now):
        rect = pygame.Rect(0, 0, 780, 460)
        rect.center = (WIDTH // 2, HEIGHT // 2 - 44)
        self.draw_panel(screen, rect)
        self.say(screen, "GAME OVER", (WIDTH // 2, rect.top + 66), 9, self.theme.accent)
        self.say(screen, str(self.score), (WIDTH // 2, rect.top + 196), 14, shadow=self.theme.shadow)
        if self.new_record:
            # goud en rood om en om, en deinen: dit mag gezien worden
            color = self.theme.gold if now % 0.5 < 0.25 else self.theme.accent
            self.say(screen, "nieuw record!", (WIDTH // 2, rect.top + 300 + self.bob(now, 6.0)), 5,
                     color, shadow=self.theme.ink)
        elif self.new_today:
            self.say(screen, "beste van vandaag!", (WIDTH // 2, rect.top + 300 + self.bob(now, 6.0)), 5,
                     self.theme.gold, shadow=self.theme.accent)
        else:
            self.say(screen, "beste vandaag: %d   ooit: %d" % (self.best_today, self.best),
                     (WIDTH // 2, rect.top + 300), 4, self.theme.text_dim)
        if self.run_best_height:
            self.say(screen, "hoogste sprong: %d cm" % round(self.run_best_height),
                     (WIDTH // 2, rect.top + 352), 3, self.theme.text_faint)
        wait = self.restart_delay - (now - self.dead_at)
        if wait > 0:
            self.say(screen, "even uitrusten...", (WIDTH // 2, rect.top + 404), 4, self.theme.text_faint)
        else:
            # Van het doek gestapt: dan mag de volgende. Anders ben jij het nog.
            key = "SPATIE" if self.simulated and not self.sensor.jumping else "SPRING"
            if self._left_after_death:
                prompt = "volgende speler: %s maar!" % key
            else:
                prompt = "%s om opnieuw te spelen" % key
            self.say(screen, prompt, (WIDTH // 2, rect.top + 404 + self.bob(now)), 4, self.theme.gold)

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

        rect = pygame.Rect(0, 0, 760, 84 + 22 * len(lines))
        rect.bottomleft = (24, HEIGHT - 24)
        self.draw_panel(screen, rect)
        y = rect.top + 20
        for line in lines:
            self.say(screen, line, (rect.left + 22, y), 2, anchor="topleft")
            y += 22

        # De diepte van het doek, met streepjes op de twee drempels
        bar = pygame.Rect(rect.left + 22, rect.bottom - 64, rect.width - 44, 24)
        screen.fill((10, 14, 20), bar)
        scale = max(40.0, self.meter_peak * 1.1)
        level_w = int(bar.width * max(0.0, min(1.0, tracker.depth / scale)))
        color = (240, 96, 84) if tracker.on_mat else (120, 210, 140)
        if level_w > 0:
            screen.fill(color, (bar.left, bar.top, level_w, bar.height))
        for mark, mark_color in ((tracker.contact_cm, WHITE),
                                 (tracker.min_bounce_cm, (250, 220, 120))):
            x = bar.left + int(bar.width * min(1.0, mark / scale))
            screen.fill(mark_color, (x - 2, bar.top - 4, 4, bar.height + 8))

        self.say(screen, "diepte %.1f cm   wit = contact, geel = landing" % tracker.depth,
                 (rect.left + 22, rect.bottom - 30), 2, self.theme.text_faint, anchor="topleft")


def with_halo(sprite, color):
    """Een lichtrand van een blokje om de vogel, zodat hij 's nachts niet wegvalt."""
    silhouette = pygame.mask.from_surface(sprite).to_surface(setcolor=color, unsetcolor=(0, 0, 0, 0))
    out = pygame.Surface((sprite.get_width() + 2, sprite.get_height() + 2), pygame.SRCALPHA)
    for dx, dy in ((0, 1), (2, 1), (1, 0), (1, 2)):
        out.blit(silhouette, (dx, dy))
    out.blit(sprite, (1, 1))
    return out
