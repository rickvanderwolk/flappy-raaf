"""Arcade: Flappy Raaf in blokjes, zoals op een oude spelcomputer.

Alles is pixel art op een raster van 320x180, vier keer zo groot neergezet
zonder vervagen. De plaatjes worden een keer opgeblazen en daarna op gewone
posities getekend: zo blijft het blokkerig, maar schuift het wel soepel. Een
toren die met 150 px per seconde voorbij komt, zou anders in stapjes van vier
pixels schokken.

De wereld is de Maas bij Ravenstein, subtiel in de verte: de koepelkerk, de
Maaspoort, molen De Nijverheid, het raadhuis en het theehuisje, met aan de
overkant een dijk met populieren. Soms vaart er een binnenvaartschip langs.

Hoe verder je komt, hoe later het wordt: bij elk punt schuift de lucht een
stukje op, van ochtend via een gouden middag en zonsondergang naar de nacht
met sterren en verlichte ramen, en dan weer ochtendrood. Een goede beurt voelt
zo als een reis.

Lief en grappig, met een arcade-randje. Het rood van de trampoline komt
terug in de sjaal van de raaf, de vaantjes, de randen van de panelen en de
schaduw onder de grote teksten.
"""

import math
import random
import time

import pygame

from .layout import GROUND_H, HEIGHT, PIPE_W, WIDTH

PX = 4                             # zoveel schermpixels is een blokje
LW, LH = WIDTH // PX, HEIGHT // PX  # het raster: 320 x 180
GROUND_Y = HEIGHT - GROUND_H       # bovenkant van de kade
WATER_H = 48                       # de Maas, 12 blokjes
WATER_Y = GROUND_Y - WATER_H
HORIZON = WATER_Y // PX            # waar de lucht ophoudt, in blokjes

WHITE = (255, 255, 255)
CLEAR = (0, 0, 0, 0)
RED = (226, 46, 54)                # het rood van de trampoline


def big(surface, into=None):
    """Een klein plaatje opblazen tot schermformaat, zonder vervagen, en meteen
    in het formaat van het scherm zetten: dat tekent ruim twee keer zo snel.

    into: een eerder opgeblazen plaatje van dezelfde maat om in te tekenen.
    Een nieuw plaatje van schermformaat maken kost op zich al meer dan het
    tekenen erin.
    """
    alpha = surface.get_flags() & pygame.SRCALPHA
    surface = surface.convert_alpha() if alpha else surface.convert()
    size = (surface.get_width() * PX, surface.get_height() * PX)
    if into is not None:
        return pygame.transform.scale(surface, size, into)
    return pygame.transform.scale(surface, size)


def lerp(a, b, t):
    if isinstance(a, tuple):
        return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))
    return a + (b - a) * t


def tint(color, by):
    return tuple(int(c * t / 255) for c, t in zip(color, by))


def colorize(mask, color):
    """Een wit masker inkleuren. De doorzichtigheid blijft."""
    surface = mask.copy()
    surface.fill(tuple(color) + (255,), special_flags=pygame.BLEND_RGBA_MULT)
    return surface


# ---------------------------------------------------------------------------
# De tijd van de dag
# ---------------------------------------------------------------------------

DAY = {
    "sky_top": (84, 148, 216), "sky_bottom": (184, 224, 240),
    "sun": (255, 244, 196), "sun_y": 30, "moon_y": 220, "stars": 0.0,
    "cloud": (255, 255, 255), "cloud_shade": (204, 222, 240),
    "far": (146, 184, 176), "town": (116, 140, 170), "window": (96, 116, 146),
    "water": (70, 134, 186), "water_light": (164, 210, 234),
    "tint": (255, 255, 255),
}
GOLDEN = {
    "sky_top": (90, 128, 204), "sky_bottom": (246, 212, 160),
    "sun": (255, 226, 148), "sun_y": 68, "moon_y": 220, "stars": 0.0,
    "cloud": (255, 244, 222), "cloud_shade": (236, 194, 168),
    "far": (158, 160, 140), "town": (134, 126, 142), "window": (110, 102, 120),
    "water": (90, 128, 170), "water_light": (242, 214, 168),
    "tint": (255, 242, 222),
}
SUNSET = {
    "sky_top": (58, 56, 126), "sky_bottom": (250, 140, 90),
    "sun": (255, 178, 100), "sun_y": 132, "moon_y": 190, "stars": 0.15,
    "cloud": (255, 176, 148), "cloud_shade": (176, 100, 126),
    "far": (108, 78, 108), "town": (78, 58, 90), "window": (226, 150, 92),
    "water": (104, 82, 130), "water_light": (250, 158, 108),
    "tint": (238, 196, 186),
}
NIGHT = {
    "sky_top": (10, 12, 34), "sky_bottom": (38, 46, 92),
    "sun": (255, 178, 100), "sun_y": 220, "moon_y": 36, "stars": 1.0,
    "cloud": (62, 68, 106), "cloud_shade": (40, 44, 76),
    "far": (24, 28, 54), "town": (30, 30, 60), "window": (255, 210, 110),
    "water": (22, 32, 68), "water_light": (90, 110, 172),
    "tint": (118, 126, 178),
}
DAWN = {
    "sky_top": (70, 90, 162), "sky_bottom": (252, 186, 176),
    "sun": (255, 212, 180), "sun_y": 118, "moon_y": 170, "stars": 0.25,
    "cloud": (255, 214, 214), "cloud_shade": (198, 150, 172),
    "far": (120, 120, 148), "town": (98, 96, 130), "window": (190, 150, 132),
    "water": (84, 110, 162), "water_light": (242, 192, 190),
    "tint": (232, 214, 226),
}

# (punten, palet): na tien punten is het middag, na twintig gaat de zon onder,
# na dertig is het nacht, na veertig ochtendrood en na vijftig weer dag.
PHASES = [(0, DAY), (10, GOLDEN), (20, SUNSET), (30, NIGHT), (40, DAWN), (50, DAY)]
CYCLE = 50


def palette_at(t):
    t = t % CYCLE
    for (t0, a), (t1, b) in zip(PHASES, PHASES[1:]):
        if t0 <= t <= t1:
            f = (t - t0) / float(t1 - t0)
            f = f * f * (3.0 - 2.0 * f)       # zacht in en uit
            return {key: lerp(a[key], b[key], f) for key in a}
    return dict(DAY)


# ---------------------------------------------------------------------------
# De raaf
# ---------------------------------------------------------------------------

RAVEN_COLORS = {
    "K": (20, 18, 30), "B": (52, 50, 80), "S": (92, 90, 140), "L": (140, 138, 196),
    "W": (255, 255, 255), "E": (20, 18, 30), "Y": (248, 190, 66), "O": (206, 128, 40),
    "R": RED, "r": (160, 26, 40), "P": (244, 132, 160),
}

# Het lijf, zonder vleugel en zonder de slip van de sjaal. De rest gaat er als
# laagjes overheen: zo wappert de sjaal mee met de vleugelslag.
RAVEN_BODY = [
    "..........................",
    "..........................",
    "..........................",
    "..........................",
    "..........................",
    "...........KKKKK..........",
    ".........KKBBSSBKK........",
    "........KBBBBBBBBBK.......",
    ".......KBBBBBBBBWWWK......",
    ".......KBBBBBBBWWWKWK.....",
    "......KBBBBBBBBWWWKEK.....",
    ".KKK..KBBBBBBBBBWWWKKKK...",
    "KBBBKKBBBBBBBBBBBKKYYYYKK.",
    "KBBBBBBBBBBBBBRRRRKYYYYYYK",
    ".KBBBBBBBBBBBBBRRRRKOOOKK.",
    "..KBBBBBBBBBBBBRRRRKKKK...",
    "...KKBBBBBBBBBBBRRRK......",
    "....KBBBBBBBBBBBBBBK......",
    ".....KKBBBBBBBBBBKK.......",
    ".......KKKKKKKKKK.........",
    "..........................",
    "..........................",
    "..........................",
    "..........................",
]

RIBBON_UP = {
    7: "..KKK.....................",
    8: ".KRRrKKK..................",
    9: "..KKRRRRK.................",
    10: "....KKKRRR................",
    11: ".........RRRR.............",
    12: "............RRRR..........",
}
RIBBON_FLAT = {
    9: "..KKK.....................",
    10: ".KRRrKKKK.................",
    11: "..KKKRRRRRRR..............",
    12: "............RRRR..........",
}
WING_GLIDE = {
    13: "......SSSSSSSK............",
    14: ".....SLLLLLLSSK...........",
    15: ".....KSSSSSSSSK...........",
    16: "......KSSSSSSK............",
    17: ".......KKKKKK.............",
}
WING_DOWN = {
    13: "........KSSSSK............",
    14: ".......KSLLSSK............",
    15: "......KSLLSSK.............",
    16: ".....KSLLSSK..............",
    17: ".....KSLSSK...............",
    18: "....KSLSSK................",
    19: "....KSSSK.................",
    20: "...KSSK...................",
    21: "....KK....................",
}
WING_UP = {
    1: "....KK....................",
    2: "...KSSK...................",
    3: "...KSLSK..................",
    4: "....KSLSK.................",
    5: "....KSLSSK................",
    6: ".....KSLSSK...............",
    7: ".....KSLLSSK..............",
    8: "......KSLLSSK.............",
    9: "......KSSLLSSK............",
    10: ".......KSSSSSSK...........",
    11: ".......KSSSSSSK...........",
    12: "........KSSSSK............",
}
DEAD_EYE = {
    8: "................KWK.......",
    9: "...............WWKWW......",
    10: "...............WKWKW......",
    11: "................WWW.......",
}
# oog dicht: even knipperen
BLINK_EYE = {
    8: "................BBB.......",
    9: "...............BBBBB......",
    10: "...............SLLLS......",
    11: "................BBB.......",
}
# blij: een lachend oogje en een blosje
HAPPY_EYE = {
    8: "................BBB.......",
    9: "...............BWWWB......",
    10: "...............WBBBW......",
    11: "..............PPBBB.......",
    12: "..............PP..........",
}
FACES = {"blink": BLINK_EYE, "happy": HAPPY_EYE, "dazed": DEAD_EYE}

# duizelig na een botsing: sterretjes rond zijn kop
STAR = [".Y.", "YWY", ".Y."]


def sprite(rows, colors, layers=()):
    """ASCII-tekening naar een surface. Elke laag is {rij: tekst}, '.' laat door."""
    grid = [list(row) for row in rows]
    for layer in layers:
        for y, row in layer.items():
            for x, cell in enumerate(row):
                if cell != ".":
                    grid[y][x] = cell
    surface = pygame.Surface((len(grid[0]), len(grid)), pygame.SRCALPHA)
    for y, row in enumerate(grid):
        for x, cell in enumerate(row):
            if cell != ".":
                surface.set_at((x, y), colors[cell])
    return surface


PENNANT = [
    ["RRR....", "RRRRR..", "RRRRRRR", "RRRRR..", "RRR...."],
    ["RR.....", "RRRR...", "RRRRRR.", "RRRRRRR", "RRRR..."],
]

BOAT = [
    "......................KKKKK.....",
    "......................KWWWK.....",
    "...GGGGGGGGGGGGGGGG...KWEWK.....",
    "..KGGGGGGGGGGGGGGGGK.KKWWWKK....",
    "KKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKK",
    ".KHHHHHHHHHHHHHHHHHHHHHHHHHHHHK.",
    "..KRRRRRRRRRRRRRRRRRRRRRRRRRRK..",
    "...KKKKKKKKKKKKKKKKKKKKKKKKKK...",
]
BOAT_COLORS = {"K": (34, 32, 44), "W": (236, 232, 220), "E": (60, 70, 90),
               "G": (82, 104, 80), "H": (52, 50, 64), "R": RED}


# ---------------------------------------------------------------------------
# Het thema
# ---------------------------------------------------------------------------


class ArcadeTheme:
    name = "arcade"
    title = "FLAPPY RAAF"
    pixel = PX

    # Kleuren voor tekst en panelen: donker met rood, zoals het doek van de
    # trampoline, maar met ronde hoekjes
    text = WHITE
    ink = (22, 18, 34)
    shadow = RED
    accent = RED
    gold = (255, 208, 64)
    panel = (24, 20, 38, 226)
    panel_edge = RED
    bubble = (252, 244, 226)       # tekstwolkjes van de raaf
    text_dim = (226, 220, 240)
    text_faint = (170, 162, 196)

    # de torens
    brick = (186, 98, 74)
    brick_light = (214, 132, 100)
    brick_dark = (140, 68, 54)
    mortar = (118, 56, 46)
    outline = (70, 32, 30)
    slit = (40, 20, 22)
    stone = (212, 200, 174)
    stone_light = (236, 228, 204)
    stone_dark = (160, 146, 120)
    stone_line = (92, 80, 66)

    TOWN_W, TOWN_H = 640, 64
    FAR_W, FAR_H = 640, 40
    WINDMILL_X = 272
    SUN_X = 1010
    MOON_X = 250

    def __init__(self):
        self.daytime = 0.0
        self.pal = palette_at(0.0)
        self._key = None
        self._built = False
        self._cache = {}
        self._stale = set()        # plaatjes in de kleuren van een vorig moment
        self._budget = 0
        rnd = random.Random(11)
        self.stars = [(rnd.randrange(LW), rnd.randrange(4, 118), rnd.random(),
                       rnd.random() < 0.15, rnd.uniform(1.0, 3.0)) for _ in range(80)]
        self.clouds = [(40, 18, 34), (150, 42, 24), (230, 12, 42), (320, 56, 28),
                       (420, 26, 36), (520, 48, 22)]

    # -- opbouwen -------------------------------------------------------------

    def _build(self):
        """De maskers en plaatjes die niet van de tijd van de dag afhangen."""
        if self._built:
            return
        self._built = True
        self._town_body, self._town_windows = self._make_town()
        self._far = self._make_far()
        self._cloud_masks = [self._make_cloud(w, seed) for seed, (_, _, w) in enumerate(self.clouds)]
        self._tower = self._make_tower()
        self._battlement = self._make_battlement()
        self._ground = self._make_ground()
        self._pennants = [sprite(rows, {"R": RED}) for rows in PENNANT]
        self._boat = sprite(BOAT, BOAT_COLORS)
        self._sky_canvas = pygame.Surface((WIDTH, HEIGHT)).convert()
        self._town_canvas = None
        self._far_canvas = None
        # een rij blokjes om en om, voor de overgang tussen twee banden lucht
        self._checker = []
        for shift in (0, 1):
            row = pygame.Surface((WIDTH, PX), pygame.SRCALPHA)
            for x in range(shift, LW, 2):
                row.fill(WHITE, (x * PX, 0, PX, PX))
            self._checker.append(row)

    def set_daytime(self, t):
        """Hoe laat is het: t loopt op met de score (zie PHASES)."""
        self.daytime = t
        key = round(t * 2) / 2.0         # halve punten: vaak genoeg voor een soepel verloop
        if key != self._key:
            self._key = key
            self.pal = palette_at(key)
            self._stale = set(self._cache)

    def _cached(self, name, make):
        """Een plaatje in de kleuren van nu. Na een nieuw palet wordt er maar een
        per frame opnieuw gemaakt: alles tegelijk kost op een Pi een zichtbaar
        haperinkje, en een paar frames de oude tint ziet niemand."""
        value = self._cache.get(name)
        if value is not None and (name not in self._stale or self._budget <= 0):
            return value
        if value is not None:
            self._budget -= 1
        value = self._cache[name] = make()
        self._stale.discard(name)
        return value

    # -- lucht ----------------------------------------------------------------

    def make_background(self):
        self._build()
        return self._sky()

    def _sky(self):
        return self._cached("sky", self._make_sky)

    def _sky_color(self, y):
        f = max(0.0, min(1.0, y / float(HORIZON)))
        return lerp(self.pal["sky_top"], self.pal["sky_bottom"], f)

    def _make_sky(self):
        """Een verloop in banden, met een geblokte overgang: zoals het vroeger moest,
        met maar een paar kleuren. Meteen op schermformaat, met hele blokjes."""
        sky = self._sky_canvas
        bands = 12
        height = HORIZON + 4
        colors = []
        for i in range(bands):
            y0, y1 = i * height // bands, (i + 1) * height // bands
            color = lerp(self.pal["sky_top"], self.pal["sky_bottom"], i / float(bands - 1))
            colors.append(color)
            sky.fill(color, (0, y0 * PX, WIDTH, (y1 - y0) * PX))
        sky.fill(colors[-1], (0, height * PX, WIDTH, HEIGHT - height * PX))
        for i in range(1, bands):
            y = i * height // bands
            sky.blit(colorize(self._checker[y % 2], colors[i - 1]), (0, y * PX))
        return sky

    def _make_sun(self):
        glow = lerp(self._sky_color(self.pal["sun_y"]), self.pal["sun"], 0.45)
        small = pygame.Surface((25, 25), pygame.SRCALPHA)
        pygame.draw.circle(small, glow, (12, 12), 12)
        pygame.draw.circle(small, self.pal["sun"], (12, 12), 8)
        pygame.draw.circle(small, lerp(self.pal["sun"], WHITE, 0.6), (10, 10), 3)
        return big(small)

    def _make_moon(self):
        small = pygame.Surface((15, 15), pygame.SRCALPHA)
        pygame.draw.circle(small, (244, 240, 214), (7, 7), 6)
        for x, y in ((5, 5), (8, 9), (9, 5), (6, 9)):
            small.set_at((x, y), (206, 202, 180))
        return big(small)

    def _make_cloud(self, width, seed):
        rnd = random.Random(seed)
        height = max(8, width // 3)
        mask = pygame.Surface((width, height), pygame.SRCALPHA)
        pygame.draw.ellipse(mask, WHITE, (0, height // 3, width, height - height // 3))
        for _ in range(3):
            w = rnd.randint(width // 3, width // 2)
            x = rnd.randint(1, width - w - 1)
            pygame.draw.ellipse(mask, WHITE, (x, rnd.randint(0, height // 4), w, height - 2))
        shade = mask.copy()
        shade.fill(CLEAR, (0, 0, width, height - 3))
        return mask, shade

    def _cloud(self, index):
        def make():
            mask, shade = self._cloud_masks[index]
            cloud = colorize(mask, self.pal["cloud"])
            cloud.blit(colorize(shade, self.pal["cloud_shade"]), (0, 0))
            return big(cloud)
        return self._cached(("cloud", index), make)

    def draw_sky(self, surface, background, scroll):
        self._build()
        self._budget = 1          # zie _cached: de lucht wordt als eerste getekend
        surface.blit(self._sky(), (0, 0))
        now = time.monotonic()
        pal = self.pal
        if pal["stars"] > 0.02:
            for x, y, threshold, bright, speed in self.stars:
                if threshold > pal["stars"]:
                    continue
                on = math.sin(now * speed + x) > -0.3
                color = (255, 250, 220) if on else (150, 150, 190)
                surface.fill(color, (x * PX, y * PX, PX, PX))
                if bright and on:
                    surface.fill(color, (x * PX - PX, y * PX, 3 * PX, PX))
                    surface.fill(color, (x * PX, y * PX - PX, PX, 3 * PX))
        if pal["moon_y"] < HORIZON + 10:
            moon = self._cached("moon", self._make_moon)
            surface.blit(moon, moon.get_rect(center=(self.MOON_X, int(pal["moon_y"] * PX))))
        if pal["sun_y"] < HORIZON + 14:
            sun = self._cached("sun", self._make_sun)
            surface.blit(sun, sun.get_rect(center=(self.SUN_X, int(pal["sun_y"] * PX))))
        span = WIDTH + 400
        for index, (base_x, y, _) in enumerate(self.clouds):
            x = (base_x * PX - scroll * 0.06 - now * 6.0) % span - 200
            surface.blit(self._cloud(index), (int(x), y * PX))

    # -- de overkant: dijk, bomen en het stadje -------------------------------

    def _make_far(self):
        """De dijk aan de overkant, met populieren, knotwilgen en een boerderij."""
        mask = pygame.Surface((self.FAR_W, self.FAR_H), pygame.SRCALPHA)
        base = self.FAR_H
        mask.fill(WHITE, (0, base - 5, self.FAR_W, 5))
        rnd = random.Random(5)
        x = 0
        while x < self.FAR_W - 12:
            kind = rnd.random()
            if kind < 0.35:        # een rij populieren
                for _ in range(rnd.randint(2, 5)):
                    h = rnd.randint(12, 20)
                    pygame.draw.ellipse(mask, WHITE, (x, base - 4 - h, 5, h + 2))
                    x += 5
            elif kind < 0.7:      # ronde bomen
                w = rnd.randint(8, 14)
                h = rnd.randint(7, 11)
                pygame.draw.ellipse(mask, WHITE, (x, base - 4 - h, w, h + 2))
                x += w - 2
            elif kind < 0.85:     # een boerderij met een schuur
                mask.fill(WHITE, (x, base - 10, 12, 6))
                pygame.draw.polygon(mask, WHITE, [(x - 1, base - 10), (x + 6, base - 15), (x + 13, base - 10)])
                mask.fill(WHITE, (x + 13, base - 8, 7, 4))
                x += 22
            else:                  # een verre kerktoren
                mask.fill(WHITE, (x + 2, base - 18, 3, 14))
                pygame.draw.polygon(mask, WHITE, [(x + 1, base - 18), (x + 3, base - 27), (x + 5, base - 18)])
                x += 8
            x += rnd.randint(4, 22)
        return mask

    def _make_town(self):
        """Ravenstein in silhouet, met ramen die 's avonds aangaan."""
        body = pygame.Surface((self.TOWN_W, self.TOWN_H), pygame.SRCALPHA)
        windows = pygame.Surface((self.TOWN_W, self.TOWN_H), pygame.SRCALPHA)
        base = self.TOWN_H

        def box(x, y, w, h):
            body.fill(WHITE, (x, y, w, h))

        def hole(x, y, w, h):
            body.fill(CLEAR, (x, y, w, h))

        def window(x, y, w=1, h=2):
            windows.fill(WHITE, (x, y, w, h))

        def house(x, w, h, gable):
            top = base - h
            box(x, top, w, h)
            if gable == "trap":         # trapgevel
                inset, y = 0, top
                while w - 2 * inset > 2:
                    inset += 1
                    y -= 2
                    box(x + inset, y, w - 2 * inset, 2)
            elif gable == "punt":
                pygame.draw.polygon(body, WHITE, [(x, top), (x + w / 2.0, top - w / 2.0), (x + w, top)])
            elif gable == "hals":      # halsgevel
                box(x + 2, top - 4, w - 4, 4)
                box(x + 3, top - 5, w - 6, 1)
            for wy in range(top + 3, base - 3, 5):
                for wx in range(x + 2, x + w - 2, 3):
                    window(wx, wy)

        def tree(x, poplar=False):
            if poplar:
                pygame.draw.ellipse(body, WHITE, (x - 2, base - 19, 5, 17))
                box(x, base - 3, 1, 3)
            else:
                box(x, base - 4, 1, 4)
                pygame.draw.ellipse(body, WHITE, (x - 5, base - 13, 11, 10))

        def church(x):
            """De Sint-Luciakerk (1735): barok, met afgeschuinde hoeken en een koepel."""
            box(x, base - 22, 26, 22)
            hole(x, base - 22, 2, 2)
            hole(x + 24, base - 22, 2, 2)
            box(x + 8, base - 27, 10, 5)
            pygame.draw.ellipse(body, WHITE, (x + 6, base - 35, 14, 16))
            box(x + 12, base - 39, 2, 4)
            box(x + 12, base - 44, 1, 5)
            box(x + 11, base - 42, 3, 1)
            for wx in (x + 5, x + 12, x + 19):
                window(wx, base - 16, 2, 5)
            window(x + 11, base - 6, 4, 6)

        def gate(x):
            """De Maaspoort: een poort met tongewelf tussen twee torentjes."""
            box(x, base - 20, 22, 20)
            for tx in (x - 4, x + 20):
                box(tx, base - 27, 6, 27)
                box(tx, base - 29, 6, 2)
                box(tx + 1, base - 31, 4, 2)
                box(tx + 2, base - 33, 2, 2)
            for cx in range(x + 3, x + 19, 3):
                box(cx, base - 22, 2, 2)
            hole(x + 8, base - 10, 6, 10)
            hole(x + 9, base - 11, 4, 1)
            for wx in (x + 5, x + 10, x + 15):
                window(wx, base - 17, 2, 3)

        def windmill(x):
            """Molen De Nijverheid (1857), de hoogste van Brabant, op de vestingwal.
            De wieken draaien; die gaan er elk frame los overheen."""
            pygame.draw.ellipse(body, WHITE, (x - 10, base - 6, 32, 12))
            pygame.draw.polygon(body, WHITE, [(x, base - 4), (x + 12, base - 4), (x + 9, base - 34), (x + 3, base - 34)])
            box(x - 3, base - 17, 18, 2)
            pygame.draw.ellipse(body, WHITE, (x + 2, base - 38, 9, 7))
            window(x + 5, base - 29, 2, 3)
            window(x + 5, base - 23, 2, 3)
            window(x + 5, base - 9, 2, 5)

        def raadhuis(x):
            box(x, base - 16, 28, 16)
            box(x - 1, base - 17, 30, 1)
            pygame.draw.polygon(body, WHITE, [(x + 8, base - 17), (x + 14, base - 22), (x + 20, base - 17)])
            box(x + 12, base - 27, 4, 6)
            box(x + 13, base - 30, 2, 3)
            for wx in range(x + 2, x + 26, 4):
                window(wx, base - 13, 2, 3)
                if abs(wx - (x + 13)) > 2:
                    window(wx, base - 7, 2, 3)
            window(x + 12, base - 6, 4, 6)

        def teahouse(x):
            """Het tienhoekige theehuisje (1890) op een bolwerk."""
            pygame.draw.polygon(body, WHITE, [(x - 8, base), (x - 4, base - 5), (x + 16, base - 5), (x + 20, base)])
            box(x + 1, base - 11, 10, 6)
            pygame.draw.polygon(body, WHITE, [(x - 1, base - 11), (x + 6, base - 16), (x + 13, base - 11)])
            for wx in (x + 3, x + 6, x + 9):
                window(wx, base - 9)

        rnd = random.Random(3)
        gables = ["trap", "punt", "hals", "trap"]

        def street(x, end):
            while x < end - 8:
                w = rnd.randint(8, 13)
                house(x, min(w, end - x), rnd.randint(12, 20), rnd.choice(gables))
                x += w

        street(0, 66)
        church(70)
        street(98, 140)
        gate(150)
        tree(186, poplar=True)
        tree(194)
        street(202, 250)
        tree(256, poplar=True)
        windmill(self.WINDMILL_X)
        street(300, 316)
        raadhuis(318)
        street(348, 410)
        tree(416)
        tree(426, poplar=True)
        tree(432, poplar=True)
        teahouse(452)
        street(478, 540)
        tree(546)
        tree(556, poplar=True)
        street(562, 636)
        return body, windows

    def _town(self):
        def make():
            town = colorize(self._town_body, self.pal["town"])
            town.blit(colorize(self._town_windows, self.pal["window"]), (0, 0))
            self._town_canvas = big(town, self._town_canvas)
            return self._town_canvas
        return self._cached("town", make)

    def _far_hills(self):
        def make():
            self._far_canvas = big(colorize(self._far, self.pal["far"]), self._far_canvas)
            return self._far_canvas
        return self._cached("far", make)

    def _sails(self, angle_step):
        def make():
            small = pygame.Surface((41, 41), pygame.SRCALPHA)
            hub = (20, 20)
            color = self.pal["town"]
            angle = angle_step * (math.pi / 2) / 12.0
            for i in range(4):
                a = angle + i * math.pi / 2
                dx, dy = math.cos(a), math.sin(a)
                px, py = -dy, dx
                tip = (hub[0] + dx * 18, hub[1] + dy * 18)
                pygame.draw.line(small, color, hub, tip, 1)
                pygame.draw.polygon(small, color, [
                    (hub[0] + dx * 5, hub[1] + dy * 5), (tip[0], tip[1]),
                    (tip[0] + px * 3.5, tip[1] + py * 3.5),
                    (hub[0] + dx * 5 + px * 3.5, hub[1] + dy * 5 + py * 3.5)])
            small.fill(color, (19, 19, 3, 3))
            return big(small)
        return self._cached(("sails", angle_step), make)

    def draw_far(self, surface, scroll):
        self._build()
        now = time.monotonic()

        far = self._far_hills()
        width = self.FAR_W * PX
        offset = (scroll * 0.12) % width
        for index in (0, 1):
            surface.blit(far, (int(index * width - offset), WATER_Y - self.FAR_H * PX))

        town = self._town()
        width = self.TOWN_W * PX
        offset = (scroll * 0.25) % width
        top = WATER_Y - self.TOWN_H * PX
        step = int(now * 10) % 12
        for index in (0, 1):
            x = int(index * width - offset)
            surface.blit(town, (x, top))
            hub_x = x + (self.WINDMILL_X + 6) * PX + PX // 2
            if -200 < hub_x < WIDTH + 200:
                sails = self._sails(step)
                surface.blit(sails, sails.get_rect(center=(hub_x, top + (self.TOWN_H - 33) * PX)))

        self._draw_water(surface, scroll, now)

    def _draw_water(self, surface, scroll, now):
        """De Maas: glinsterende streepjes, en af en toe een schip."""
        pal = self.pal
        surface.fill(pal["water"], (0, WATER_Y, WIDTH, WATER_H))
        surface.fill(lerp(pal["water"], pal["far"], 0.5), (0, WATER_Y, WIDTH, PX))
        light = pal["water_light"]
        for row, (gap, length, speed) in enumerate(((88, 5, 0.5), (132, 3, 0.55), (64, 2, 0.6))):
            y = WATER_Y + (3 + row * 3) * PX
            offset = (scroll * speed + row * 37) % gap
            x = -offset
            while x < WIDTH:
                surface.fill(light, (int(x), y, length * PX, PX))
                x += gap
        # het schip vaart langzaam stroomopwaarts
        boat = self._cached("boat", lambda: big(self._tinted_surface(self._boat)))
        span = 3200
        x = WIDTH + 160 - ((scroll * 0.5 - now * 20.0) % span)
        if -boat.get_width() < x < WIDTH:
            surface.blit(boat, (int(x), WATER_Y + 3 * PX - boat.get_height() + 2 * PX))

    # -- torens ----------------------------------------------------------------

    def _tinted_surface(self, surface):
        """Het licht van de tijd van de dag over een plaatje heen."""
        if self.pal["tint"] == (255, 255, 255):
            return surface.copy()
        tinted = surface.copy()
        tinted.fill(self.pal["tint"], special_flags=pygame.BLEND_RGB_MULT)
        return tinted

    def _make_tower(self):
        """Het metselwerk van een vestingtoren, 28 blokjes breed."""
        w, h = 28, LH
        tex = pygame.Surface((w, h))
        tex.fill(self.brick)
        rnd = random.Random(2)
        for row, y in enumerate(range(0, h, 4)):
            shift = 0 if row % 2 else 3
            for x in range(shift - 7, w, 7):
                shade = rnd.random()
                if shade < 0.18:
                    tex.fill(self.brick_dark, (x + 1, y, 6, 3))
                elif shade > 0.86:
                    tex.fill(self.brick_light, (x + 1, y, 6, 3))
                tex.fill(self.mortar, (x, y, 1, 3))
            tex.fill(self.mortar, (0, y + 3, w, 1))
        for y in range(h):
            if y % 4 != 3:
                tex.fill(self.brick_light, (1, y, 2, 1))
                tex.fill(self.brick_dark, (w - 4, y, 3, 1))
        for y in range(14, h - 8, 26):
            tex.fill(self.brick_dark, (12, y - 1, 4, 8))
            tex.fill(self.slit, (13, y, 2, 6))
        tex.fill(self.outline, (0, 0, 1, h))
        tex.fill(self.outline, (w - 1, 0, 1, h))
        return tex

    MERLON_H = 4    # blokjes

    def _make_battlement(self):
        """Kantelen op een stenen rand, 32 blokjes breed: de rand steekt aan
        weerszijden twee blokjes uit. Tussen de kantelen zie je de lucht."""
        w, h = 32, self.MERLON_H + 6
        m = self.MERLON_H
        piece = pygame.Surface((w, h), pygame.SRCALPHA)
        for x in (0, 9, 18, 27):
            piece.fill(self.stone_line, (x, 0, 5, m + 1))
            piece.fill(self.stone, (x + 1, 1, 3, m))
            piece.fill(self.stone_light, (x + 1, 1, 3, 1))
            piece.fill(self.stone_dark, (x + 3, 2, 1, m - 1))
        piece.fill(self.stone_line, (0, m, w, h - m))
        piece.fill(self.stone, (1, m + 1, w - 2, h - m - 2))
        piece.fill(self.stone_light, (1, m + 1, w - 2, 1))
        piece.fill(self.stone_dark, (1, h - 2, w - 2, 1))
        return piece

    def _tower_parts(self):
        def make():
            tower = big(self._tinted_surface(self._tower))
            bottom = big(self._tinted_surface(self._battlement))
            top = pygame.transform.flip(bottom, False, True)
            pennants = [big(self._tinted_surface(p)) for p in self._pennants]
            return tower, top, bottom, pennants
        return self._cached("tower", make)

    def draw_obstacle(self, surface, pipe):
        self._build()
        tower, crown_top, crown_bottom, pennants = self._tower_parts()
        x = int(pipe.x) - (tower.get_width() - PIPE_W) // 2
        over = (crown_top.get_width() - tower.get_width()) // 2
        merlons = self.MERLON_H * PX       # daar zit geen muur achter

        top = pipe.top_rect
        if top.height > 0:
            wall = max(0, top.height - merlons)
            surface.blit(tower, (x, 0), (0, tower.get_height() - wall, tower.get_width(), wall))
            surface.blit(crown_top, (x - over, top.bottom - crown_top.get_height()))

        bottom = pipe.bottom_rect
        if bottom.height > 0:
            surface.blit(tower, (x, bottom.top + merlons),
                         (0, 0, tower.get_width(), max(0, bottom.height - merlons)))
            surface.blit(crown_bottom, (x - over, bottom.top))
            # een vaantje op de linker kanteel, zodat het het gat niet in de weg zit
            pole_x = x - over + 2 * PX
            pole_top = bottom.top - 9 * PX
            surface.fill(tint(self.stone_line, self.pal["tint"]), (pole_x, pole_top, PX, 9 * PX))
            flag = pennants[int(time.monotonic() * 4 + pipe.x * 0.01) % 2]
            surface.blit(flag, (pole_x + PX, pole_top))

    # -- de kade ----------------------------------------------------------------

    def _make_ground(self):
        """Een stuk kade met een grasrand, 64 blokjes breed."""
        w, h = 64, GROUND_H // PX + 1
        tile = pygame.Surface((w, h))
        grass, grass_light, grass_dark = (98, 168, 70), (140, 202, 92), (62, 122, 56)
        edge, edge_light, shadow = (196, 178, 148), (224, 210, 182), (116, 100, 84)
        stone, stone_light, stone_dark, mortar = (184, 164, 136), (206, 188, 160), (160, 140, 114), (126, 108, 90)
        tile.fill(grass, (0, 0, w, 3))
        tile.fill(grass_light, (0, 0, w, 1))
        rnd = random.Random(9)
        for x in range(0, w, 3):
            tile.set_at((x + rnd.randint(0, 1), 1), grass_light)
            tile.set_at((x + rnd.randint(0, 2), 2), grass_dark)
        tile.fill(grass_dark, (0, 3, w, 1))
        tile.fill(edge_light, (0, 4, w, 1))
        tile.fill(edge, (0, 5, w, 1))
        tile.fill(shadow, (0, 6, w, 1))
        tile.fill(stone, (0, 7, w, h - 7))
        for row, y in enumerate(range(7, h, 4)):
            shift = 0 if row % 2 else 4
            for x in range(shift - 8, w, 8):
                if rnd.random() < 0.25:
                    tile.fill(stone_dark, (x + 1, y, 7, 3))
                tile.fill(stone_light, (x + 1, y, 1, 1))
                tile.fill(mortar, (x, y, 1, 3))
            tile.fill(mortar, (0, y + 3, w, 1))
        return tile

    def draw_ground(self, surface, scroll):
        self._build()
        tile = self._cached("ground", lambda: big(self._tinted_surface(self._ground)))
        offset = scroll % tile.get_width()
        x = -offset
        while x < WIDTH:
            surface.blit(tile, (int(x), GROUND_Y))
            x += tile.get_width()

    # -- de raaf ----------------------------------------------------------------

    def make_bird_frames(self):
        """Drie standen: zweven, slag omlaag, slag omhoog. Op ware grootte: het spel
        draait ze eerst en blaast ze dan op, zodat ook een schuine raaf uit
        blokjes blijft bestaan."""
        return [sprite(RAVEN_BODY, RAVEN_COLORS, (RIBBON_UP, WING_GLIDE)),
                sprite(RAVEN_BODY, RAVEN_COLORS, (RIBBON_FLAT, WING_DOWN)),
                sprite(RAVEN_BODY, RAVEN_COLORS, (RIBBON_UP, WING_UP))]

    def bird_halo(self):
        """'s Nachts een rand van maanlicht om de raaf: zwart op donkerblauw zie
        je anders niet van de trampoline af."""
        stars = self.pal["stars"]
        if stars < 0.4:
            return None
        return lerp((60, 66, 110), (126, 136, 196), min(1.0, (stars - 0.4) / 0.5))

    def make_dead_frame(self):
        """Geraakt: vleugels omhoog en kruisjes als ogen."""
        return sprite(RAVEN_BODY, RAVEN_COLORS, (RIBBON_FLAT, WING_UP, DEAD_EYE))

    def make_face_frames(self, face):
        """De drie vleugelstanden met een ander gezicht: knipperen, blij of duizelig."""
        eye = FACES.get(face)
        if eye is None:
            return None
        return [sprite(RAVEN_BODY, RAVEN_COLORS, (RIBBON_UP, WING_GLIDE, eye)),
                sprite(RAVEN_BODY, RAVEN_COLORS, (RIBBON_FLAT, WING_DOWN, eye)),
                sprite(RAVEN_BODY, RAVEN_COLORS, (RIBBON_UP, WING_UP, eye))]

    def make_star(self):
        return big(sprite(STAR, RAVEN_COLORS))
