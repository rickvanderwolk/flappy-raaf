"""Uiterlijk van het spel.

Een thema levert de kleuren en het tekenwerk: de lucht, de achtergrond, de
obstakels, de grond en de vogel. Het spel zelf weet niets van kleuren.

Vier thema's:

* arcade           pixel art zoals op een oude spelcomputer, en hoe verder je
                   komt, hoe later het wordt. Staat in arcade.py.
* ravenstein-dag   het vestingstadje op een zonnige dag: gekleurde gevels,
                   rode daken, wolken en een vrolijke raaf.
* ravenstein       hetzelfde stadje in silhouet bij avondlicht.
* klassiek         het gele vogeltje met groene pijpen.

Alles wordt met vormen getekend, er zijn geen plaatjes nodig.
"""

import math
import time

import pygame

from .arcade import ArcadeTheme
from .layout import BIRD_R, GROUND_H, HEIGHT, PIPE_W, WIDTH

WHITE = (255, 255, 255)

STRIP_W = 1600          # breedte van het stadsbeeld dat herhaald wordt
STRIP_H = 300
# De grondlijn ligt net binnen de strip: precies op STRIP_H zou een omlijning
# op de onderrand buiten de surface vallen en weggeknipt worden.
GROUND_LINE = STRIP_H - 2
WATER_H = 46           # hoogte van de Maas langs de kade


def _gradient(top, bottom):
    surface = pygame.Surface((WIDTH, HEIGHT)).convert()
    for y in range(HEIGHT):
        blend = y / float(HEIGHT)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * blend) for i in range(3))
        pygame.draw.line(surface, color, (0, y), (WIDTH, y))
    return surface


def _darker(color, amount=0.72):
    return tuple(int(c * amount) for c in color)


class Theme:
    """Basis; een thema vult de kleuren en het tekenwerk in."""

    name = "thema"
    title = "FLAPPY RAAF"
    pixel = 1                       # een plaatje van de vogel is op schermformaat
    sky_top = (94, 175, 226)
    sky_bottom = (176, 220, 240)
    ink = (38, 46, 56)
    panel = (20, 26, 34, 224)
    text = WHITE
    text_dim = (190, 210, 230)
    text_faint = (150, 172, 195)
    accent = (226, 46, 54)          # het rood van de trampoline
    gold = (255, 208, 64)
    shadow = (226, 46, 54)          # schaduw onder grote tekst
    panel_edge = (252, 240, 218)    # rand van de panelen
    bubble = (252, 244, 226)        # tekstwolkjes van de vogel

    def make_background(self):
        return _gradient(self.sky_top, self.sky_bottom)

    def draw_sky(self, surface, background, scroll):
        surface.blit(background, (0, 0))

    def set_daytime(self, t):
        """Hoe laat het is, loopt op met de score. Alleen arcade doet er iets mee."""

    def make_dead_frame(self):
        """Hoe de vogel eruitziet als hij geraakt is; None = gewoon zoals hij vloog."""
        return None

    def bird_halo(self):
        """Kleur van een lichtrand om de vogel, of None."""
        return None

    def make_face_frames(self, face):
        """De vogel met een ander gezicht (blink, happy, dazed), of None."""
        return None

    def make_star(self):
        """Een sterretje voor als de vogel duizelig is, of None."""
        return None

    def make_bird_frames(self):
        """Drie standen: zweven, slag omlaag, slag omhoog."""
        raise NotImplementedError

    def draw_far(self, surface, scroll):
        """Achtergrond die met parallax meeschuift."""

    def draw_obstacle(self, surface, pipe):
        raise NotImplementedError

    def draw_ground(self, surface, scroll):
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Ravenstein
# ---------------------------------------------------------------------------


class RavensteinTheme(Theme):
    """Het vestingstadje in silhouet, bij laag avondlicht.

    Alle kleuren staan op de klasse, zodat een variant (zoals de zonnige
    versie hieronder) alleen het palet hoeft te vervangen.
    """

    name = "ravenstein"
    title = "FLAPPY RAAF"

    sky_top = (86, 122, 158)
    sky_bottom = (200, 214, 222)
    ink = (28, 32, 40)
    panel = (18, 22, 30, 228)
    text_dim = (198, 206, 216)
    text_faint = (146, 158, 172)

    haze = (240, 226, 200)          # warme waas boven de daken

    # de stad
    town = (74, 92, 110)            # gevelkleur als er geen palet is
    town_colors = None              # lijst gevelkleuren maakt de stad vrolijk
    roof = None                     # aparte dakkleur
    window = (58, 74, 90)
    church_body = None              # None = zelfde kleur als een gevel
    church_spire = None
    mill_body = None
    mill_cap = None
    sail = None                     # gezet = wieken met wit hekwerk
    clouds = None

    # water en kade
    water = (108, 138, 160)
    water_light = (138, 166, 184)
    quay = (162, 152, 138)
    cobble = (124, 114, 104)
    cobble_dark = (96, 88, 80)
    grass = None                    # groene berm op de kade

    # de torens
    brick = (150, 84, 68)
    brick_dark = (104, 55, 44)
    brick_light = (176, 108, 88)
    mortar = (196, 152, 132)
    stone = (196, 188, 172)
    stone_dark = (140, 132, 118)
    slit = (58, 34, 28)
    pennant = None                  # vlaggetje op de torens
    bridge = None                   # kleur van de spoorbrug

    # de raaf
    raven = (32, 34, 42)
    raven_sheen = (62, 70, 90)
    raven_rim = (96, 108, 130)
    beak = (20, 21, 26)
    eye_white = (238, 236, 230)
    friendly = False                # rondere, blijere raaf

    def __init__(self):
        self.skyline = None
        self._tower = None
        self._ground = None
        self.windmill_x = 1180
        self.windmill_hub_y = GROUND_LINE - 182

    # -- achtergrond ------------------------------------------------------

    def make_background(self):
        surface = _gradient(self.sky_top, self.sky_bottom)
        if self.haze:
            band = pygame.Surface((WIDTH, 200), pygame.SRCALPHA)
            for y in range(200):
                band.fill(tuple(self.haze) + (int(70 * (y / 200.0)),), (0, y, WIDTH, 1))
            surface.blit(band, (0, HEIGHT - GROUND_H - 200))
        self.skyline = self._make_skyline()
        return surface

    # -- het stadsbeeld ----------------------------------------------------

    def _facade(self, index):
        if not self.town_colors:
            return self.town
        return self.town_colors[index % len(self.town_colors)]

    # Elk gebouw wordt met deze drie helpers getekend, zodat overal dezelfde
    # omlijning komt. In het silhouet-thema staat town_colors op None en
    # blijft de omlijning weg; dan is een silhouet juist de bedoeling.

    def _rect(self, surf, color, shape, line=2):
        pygame.draw.rect(surf, color, shape)
        if self.town_colors and line:
            pygame.draw.rect(surf, _darker(color), shape, line)

    def _poly(self, surf, color, points, line=2):
        pygame.draw.polygon(surf, color, points)
        if self.town_colors and line:
            pygame.draw.polygon(surf, _darker(color), points, line)

    def _dome(self, cx, cy, rx, ry, steps=20):
        """Halve ellips als punten, zodat de koepel een echte omlijning krijgt
        in plaats van een cirkel met een rechthoek eroverheen."""
        points = []
        for i in range(steps + 1):
            angle = math.pi + math.pi * i / steps
            points.append((cx + rx * math.cos(angle), cy + ry * math.sin(angle)))
        return points

    def _window(self, strip, rect, edge):
        pygame.draw.rect(strip, self.window, rect)
        if self.town_colors:
            pygame.draw.rect(strip, edge, rect, 1)

    GABLE_STEP_H = 9

    def _gable_points(self, x, top, width, steps=4, step_h=GABLE_STEP_H):
        """De trapgevel als een aaneengesloten trapvorm."""
        step_w = width / (steps * 2.0)
        half = []
        for k in range(1, steps + 1):
            half.append((x + (k - 1) * step_w, top - k * step_h))
            half.append((x + k * step_w, top - k * step_h))
        mirror = [(2 * x + width - px, py) for px, py in reversed(half)]
        return [(x, top)] + half + mirror + [(x + width, top)]

    def _house(self, strip, x, width, height, index, steps=4):
        base = GROUND_LINE
        color = self._facade(index)
        edge = _darker(color)
        top = base - height
        self._rect(strip, color, (x, top, width, height))
        roof = self.roof or color
        self._poly(strip, roof, self._gable_points(x, top, width, steps))
        if self.town_colors:
            # de treden van de trapgevel apart aanzetten; zonder deze lijnen
            # wordt het dak een vlakke driehoek
            line = _darker(roof)
            step_w = width / (steps * 2.0)
            for k in range(1, steps):
                y = top - k * self.GABLE_STEP_H
                pygame.draw.line(strip, line, (x + (k - 1) * step_w, y),
                                 (x + width - (k - 1) * step_w, y), 2)
        for wx in range(int(x) + 8, int(x + width) - 8, 16):
            for wy in (top + 16, top + 48):
                if wy > base - 20:
                    continue
                self._window(strip, pygame.Rect(wx, wy, 7, 11), edge)

    def _church(self, strip, x):
        """Sint-Luciakerk (1735): de enige kerk in barokstijl in het noorden
        van het land. Afgeschuinde hoeken met nissen, en een koepelgewelf -
        dus een koepel, geen spitse toren."""
        base = GROUND_LINE
        body = self.church_body or self.town
        dome = self.church_spire or self.town
        edge = _darker(body)
        width, height = 104, 128
        cx = x + width // 2
        top = base - height

        self._poly(strip, body, [(x + 16, top), (x + width - 16, top), (x + width, top + 18),
                                 (x + width, base), (x, base), (x, top + 18)])
        self._rect(strip, body, (cx - 30, top - 22, 60, 26))
        self._poly(strip, dome, self._dome(cx, top - 22, 34, 46))
        self._rect(strip, body, (cx - 9, top - 92, 18, 26))
        self._poly(strip, dome, self._dome(cx, top - 92, 13, 14))
        pygame.draw.line(strip, dome, (cx, top - 124), (cx, top - 102), 3)
        pygame.draw.line(strip, dome, (cx - 7, top - 117), (cx + 7, top - 117), 3)

        # nissen voor beeldenwerk in de afgeschuinde hoeken
        for nx in (x + 11, x + width - 23):
            self._poly(strip, edge, [(nx, top + 78), (nx, top + 50),
                                     (nx + 6, top + 44), (nx + 12, top + 50),
                                     (nx + 12, top + 78)], line=0)
        for wx in (cx - 26, cx - 5, cx + 16):
            rect = pygame.Rect(wx, top + 46, 13, 28)
            self._window(strip, rect, edge)
            self._poly(strip, self.window,
                       self._dome(rect.centerx, rect.top, rect.width / 2.0, 7), line=0)

    def _raadhuis(self, strip, x):
        """Het raadhuis: drie samengevoegde huizen met een voorgevel uit 1739."""
        base = GROUND_LINE
        color = self._facade(2)
        edge = _darker(color)
        roof = self.roof or color
        width, height = 138, 92
        top = base - height
        cx = x + width // 2
        self._rect(strip, color, (x, top, width, height))
        self._rect(strip, roof, (x, top - 8, width, 10))
        self._poly(strip, roof, [(cx - 34, top - 6), (cx, top - 32), (cx + 34, top - 6)])
        for wy in (top + 18, top + 50):
            for wx in range(x + 12, x + width - 12, 24):
                self._window(strip, pygame.Rect(wx, wy, 9, 14), edge)
        self._rect(strip, self.window, pygame.Rect(cx - 22, base - 24, 44, 24))

    def _gate(self, strip, x):
        """De Maaspoort: middeleeuwse poort met tongewelf. Boven de doorgang
        zaten de ramen waar het winnende lot van de Ravensteinse loterij werd
        bekendgemaakt."""
        base = GROUND_LINE
        color = self.church_body or self.town
        edge = _darker(color)
        roof = self.roof or color
        width, height = 128, 130
        top = base - height

        for tx in (x - 16, x + width - 8):
            self._rect(strip, color, (tx, top - 34, 24, height + 34))
            self._poly(strip, roof, [(tx - 4, top - 32), (tx + 12, top - 64), (tx + 28, top - 32)])
        self._rect(strip, color, (x, top, width, height))
        # kantelen gelijkmatig verdelen tussen de twee poorttorens, anders
        # loopt de rij scheef af tegen de rechterrand
        inner_left, inner_right = x + 8, x + width - 8
        merlon_w, pitch = 14, 24
        count = max(1, ((inner_right - inner_left) + (pitch - merlon_w)) // pitch)
        total = count * pitch - (pitch - merlon_w)
        start = inner_left + ((inner_right - inner_left) - total) // 2
        for i in range(count):
            self._rect(strip, color, (start + i * pitch, top - 14, merlon_w, 18))
        for wx in (x + width // 2 - 30, x + width // 2 - 6, x + width // 2 + 18):
            self._window(strip, pygame.Rect(wx, top + 26, 12, 18), edge)

        # de doorgang eruit halen: op een doorzichtig vlak wist tekenen met
        # alpha 0 de pixels echt weg
        opening = pygame.Rect(x + width // 2 - 22, base - 74, 44, 74)
        pygame.draw.rect(strip, (0, 0, 0, 0), opening)
        pygame.draw.ellipse(strip, (0, 0, 0, 0), (opening.x, opening.y - 22, opening.width, 44))
        if self.town_colors:
            pygame.draw.line(strip, edge, (opening.left, opening.bottom),
                             (opening.left, opening.top), 2)
            pygame.draw.line(strip, edge, (opening.right - 2, opening.bottom),
                             (opening.right - 2, opening.top), 2)
            pygame.draw.arc(strip, edge, (opening.x, opening.y - 22, opening.width, 44),
                            0.0, math.pi, 2)

    def _teahouse(self, strip, x):
        """Het tienhoekige theehuisje (1890) boven een bolwerk."""
        base = GROUND_LINE
        color = self.church_body or self.town
        edge = _darker(color)
        roof = self.roof or self.town
        pygame.draw.ellipse(strip, self.grass or self.town, (x - 26, base - 34, 100, 68))
        body = pygame.Rect(x + 8, base - 66, 46, 36)
        self._rect(strip, color, body)
        for wx in (body.x + 7, body.x + 20, body.x + 33):
            self._window(strip, pygame.Rect(wx, body.y + 9, 7, 16), edge)
        self._poly(strip, roof, [(body.left - 7, body.top), (body.centerx, body.top - 30),
                                 (body.right + 7, body.top)])

    def _windmill(self, strip, x):
        """Stellingmolen De Nijverheid (1857), met 30 meter de hoogste molen
        van Noord-Brabant. Staat op de oude vestingwal, dus op een verhoging.
        Alleen de romp; de wieken draaien en gaan er per frame overheen."""
        base = GROUND_LINE
        body = self.mill_body or self.town
        cap_color = self.mill_cap or self.town
        edge = _darker(body)
        width, height = 62, 150
        pygame.draw.ellipse(strip, self.grass or self.town, (x - 40, base - 30, 142, 60))
        foot = base - 16
        self._poly(strip, body, [(x, foot), (x + width, foot),
                                 (x + width - 15, foot - height), (x + 15, foot - height)])
        self._rect(strip, cap_color, (x - 8, foot - 62, width + 16, 7))     # stelling
        self._poly(strip, cap_color, self._dome(x + width // 2, foot - height, 21, 24))
        for wy in (foot - 116, foot - 92):
            self._window(strip, pygame.Rect(x + width // 2 - 5, wy, 10, 13), edge)

    def _make_skyline(self):
        strip = pygame.Surface((STRIP_W, STRIP_H), pygame.SRCALPHA)
        houses = [(40, 96, 104), (146, 74, 128),
                  (556, 86, 112),
                  (804, 90, 118), (900, 76, 98),
                  (1074, 96, 126),
                  (1256, 92, 108), (1352, 78, 118)]
        for index, (x, width, height) in enumerate(houses):
            self._house(strip, x, width, height, index)
        # het huis met de trapgevel (1450) draagt een kruis op de voorgevel
        self._gable_cross(strip, 40 + 48, GROUND_LINE - 104 - 40)
        self._raadhuis(strip, 240)
        self._church(strip, 400)
        self._gate(strip, 650)
        self._teahouse(strip, 990)
        self._windmill(strip, self.windmill_x)
        # In schermformaat zetten. Gemeten: dit is ruim twee keer sneller dan
        # een ruwe SRCALPHA-surface, en ook sneller dan een colorkey-variant -
        # SDL2 heeft voor per-pixel alfa een geoptimaliseerd pad.
        return strip.convert_alpha()

    def _gable_cross(self, strip, x, y):
        color = self.roof or self.town
        pygame.draw.line(strip, color, (x, y), (x, y + 18), 3)
        pygame.draw.line(strip, color, (x - 7, y + 6), (x + 7, y + 6), 3)

    def _draw_bridge(self, surface, x, water_top):
        """De Edithbrug (1872): de spoorbrug over de Maas naar Niftrik,
        vier boogbruggen achter elkaar."""
        if x > WIDTH + 40 or x + 300 < -40:
            return
        color = self.bridge or self.town
        deck = water_top - 6
        span = 74
        pygame.draw.rect(surface, color, (x, deck, span * 4, 6))
        for i in range(4):
            left = x + i * span
            pygame.draw.arc(surface, color, pygame.Rect(left, deck - 44, span, 88), 0.0, math.pi, 5)
            for step in range(1, 4):
                hx = left + step * (span // 4)
                offset = abs(step - 2) * 7
                pygame.draw.line(surface, color, (hx, deck), (hx, deck - 38 + offset), 2)
        for i in range(5):
            px = x + i * span
            pygame.draw.rect(surface, color, (px - 4, deck, 9, 30))

    def _draw_sails(self, surface, hub_x, hub_y, angle):
        if hub_x < -160 or hub_x > WIDTH + 160:
            return
        color = self.sail or self.town
        for i in range(4):
            a = angle + i * (math.pi / 2)
            dx, dy = math.cos(a), math.sin(a)
            tip_x, tip_y = hub_x + dx * 74, hub_y + dy * 74
            px, py = -dy * 9, dx * 9
            pygame.draw.polygon(surface, color, [
                (hub_x + px, hub_y + py), (tip_x + px, tip_y + py),
                (tip_x - px, tip_y - py), (hub_x - px, hub_y - py)])
            if self.sail:
                for step in range(1, 5):        # hekwerk in de wiek
                    f = step / 5.0
                    pygame.draw.line(surface, WHITE,
                                     (hub_x + dx * 74 * f + px, hub_y + dy * 74 * f + py),
                                     (hub_x + dx * 74 * f - px, hub_y + dy * 74 * f - py), 1)
        pygame.draw.circle(surface, color, (int(hub_x), int(hub_y)), 8)

    def _draw_clouds(self, surface, scroll):
        if not self.clouds:
            return
        offset = scroll * 0.18
        for base_x, y, scale in self.clouds:
            x = (base_x - offset) % (WIDTH + 460) - 230
            w, h = int(150 * scale), int(52 * scale)
            for dx, dy, mul in ((0, 0, 1.0), (int(w * 0.4), int(-h * 0.4), 0.8),
                                (int(w * 0.76), int(-h * 0.05), 0.9)):
                pygame.draw.ellipse(surface, WHITE,
                                    (int(x + dx), int(y + dy), int(w * mul), int(h * mul)))

    def draw_far(self, surface, scroll):
        if self.skyline is None:
            self.skyline = self._make_skyline()
        self._draw_clouds(surface, scroll)
        # de stad staat op de overkant van de Maas, dus met zijn voeten
        # op de waterlijn en niet erin
        top = HEIGHT - GROUND_H - WATER_H - GROUND_LINE
        offset = (scroll * 0.25) % STRIP_W
        angle = time.monotonic() * 0.7
        for index in (0, 1):
            x = index * STRIP_W - offset
            surface.blit(self.skyline, (x, top))
            self._draw_sails(surface, x + self.windmill_x + 31,
                             top + self.windmill_hub_y, angle)
        self._draw_water(surface, scroll)
        for index in (0, 1):
            self._draw_bridge(surface, index * STRIP_W - offset + 1450,
                              HEIGHT - GROUND_H - WATER_H)

    def _draw_water(self, surface, scroll):
        """De Maas langs de kade."""
        top = HEIGHT - GROUND_H - WATER_H
        pygame.draw.rect(surface, self.water, (0, top, WIDTH, WATER_H))
        offset = int(scroll * 0.5) % 140
        for row in range(3):
            y = top + 10 + row * 13
            for x in range(-140, WIDTH + 140, 140):
                start = x - offset + (row * 46)
                pygame.draw.line(surface, self.water_light, (start, y), (start + 42, y), 2)

    # -- obstakels --------------------------------------------------------

    def draw_obstacle(self, surface, pipe):
        for rect, is_top in ((pipe.top_rect, True), (pipe.bottom_rect, False)):
            if rect.height <= 0:
                continue
            self._draw_tower(surface, rect, is_top)

    def _tower_texture(self):
        """Het metselwerk een keer tekenen en daarna hergebruiken. Anders kost
        elke toren honderden losse lijntjes per frame."""
        if self._tower is not None:
            return self._tower
        tex = pygame.Surface((PIPE_W, HEIGHT))
        tex.fill(self.brick)
        for index, y in enumerate(range(0, HEIGHT, 13)):
            pygame.draw.line(tex, self.mortar, (0, y), (PIPE_W, y), 1)
            shift = 0 if index % 2 else 26
            for x in range(shift, PIPE_W, 52):
                pygame.draw.line(tex, self.mortar, (x, y), (x, min(y + 13, HEIGHT)), 1)
        pygame.draw.rect(tex, self.brick_light, (6, 0, 10, HEIGHT))
        pygame.draw.rect(tex, self.brick_dark, (PIPE_W - 16, 0, 10, HEIGHT))
        for y in range(30, HEIGHT - 30, 88):
            slit = pygame.Rect(PIPE_W // 2 - 5, y, 10, 26)
            pygame.draw.rect(tex, self.brick_dark, slit)
            pygame.draw.rect(tex, self.slit, slit.inflate(-4, -8))
        self._tower = tex.convert()
        return self._tower

    def _draw_tower(self, surface, rect, is_top):
        surface.blit(self._tower_texture(), rect.topleft, (0, 0, rect.width, rect.height))
        pygame.draw.rect(surface, self.brick_dark, rect, 3)
        band = self._draw_battlements(surface, rect, is_top)
        if self.pennant and not is_top:
            self._draw_pennant(surface, band)

    def _draw_battlements(self, surface, rect, is_top):
        """Kantelen op de rand die naar het gat wijst."""
        band_h = 26
        band = pygame.Rect(rect.left - 12, 0, PIPE_W + 24, band_h)
        band.top = rect.bottom - band_h if is_top else rect.top
        pygame.draw.rect(surface, self.stone, band)
        pygame.draw.rect(surface, self.stone_dark, band, 3)

        merlon_w, merlon_h, gap = 20, 18, 14
        x = band.left + 6
        while x + merlon_w <= band.right - 4:
            if is_top:
                merlon = pygame.Rect(x, band.bottom, merlon_w, merlon_h)
            else:
                merlon = pygame.Rect(x, band.top - merlon_h, merlon_w, merlon_h)
            pygame.draw.rect(surface, self.stone, merlon)
            pygame.draw.rect(surface, self.stone_dark, merlon, 3)
            x += merlon_w + gap
        return band

    def _draw_pennant(self, surface, band):
        """Wapperend vlaggetje op de toren."""
        pole_x = band.centerx
        top = band.top - 58
        pygame.draw.line(surface, self.stone_dark, (pole_x, band.top - 18), (pole_x, top), 3)
        wave = math.sin(time.monotonic() * 3.0) * 5
        pygame.draw.polygon(surface, self.pennant, [
            (pole_x + 2, top + 2), (pole_x + 34, top + 12 + wave), (pole_x + 2, top + 22)])

    # -- grond ------------------------------------------------------------

    GROUND_TILE_W = 440          # veelvoud van 44, de breedte van een kei

    def _ground_tile(self):
        """Een stuk kade van 440 breed, een keer getekend en daarna herhaald."""
        if self._ground is not None:
            return self._ground
        tile = pygame.Surface((self.GROUND_TILE_W, GROUND_H))
        if self.grass:
            tile.fill(self.grass, (0, 0, self.GROUND_TILE_W, 14))
            tile.fill(self.quay, (0, 14, self.GROUND_TILE_W, 8))
            body_top = 22
        else:
            tile.fill(self.quay, (0, 0, self.GROUND_TILE_W, 16))
            body_top = 16
        tile.fill(self.cobble, (0, body_top, self.GROUND_TILE_W, GROUND_H - body_top))
        for row in range(3):
            y = body_top + 6 + row * 22
            shift = 0 if row % 2 else 22
            for x in range(-44, self.GROUND_TILE_W + 44, 44):
                pygame.draw.rect(tile, self.cobble_dark,
                                 (x + shift, y, 38, 16), 2, border_radius=5)
        pygame.draw.line(tile, self.stone_dark, (0, 0), (self.GROUND_TILE_W, 0), 3)
        self._ground = tile.convert()
        return self._ground

    def draw_ground(self, surface, scroll):
        tile = self._ground_tile()
        top = HEIGHT - GROUND_H
        offset = int(scroll) % self.GROUND_TILE_W
        x = -offset
        while x < WIDTH:
            surface.blit(tile, (x, top))
            x += self.GROUND_TILE_W

    # -- de raaf ----------------------------------------------------------

    def make_bird_frames(self):
        return [self._raven(wing) for wing in ("glide", "down", "up")]

    def _raven(self, wing):
        """Het silhouet doet het werk: langgerekt lijf, zware kop, lange rechte
        snavel en een wigvormige staart. Een raaf is bijna helemaal zwart, dus
        er zit een randlicht omheen om hem tegen elke achtergrond te zien."""
        size = 104
        surface = pygame.Surface((size, size), pygame.SRCALPHA)
        cx, cy = size // 2, size // 2
        plump = 4 if self.friendly else 0

        tail = [(cx - 8, cy - 8), (cx - 34, cy - 15), (cx - 44, cy - 4),
                (cx - 34, cy + 9), (cx - 8, cy + 8)]
        body = (cx - 24, cy - 15 - plump // 2, 50, 30 + plump)
        head_r = 13 + plump
        head = (cx + 18, cy - 10)
        beak_len = 44 if self.friendly else 50
        beak = [(cx + 25, cy - 16), (cx + beak_len, cy - 9), (cx + 25, cy - 3)]

        pygame.draw.polygon(surface, self.raven, tail)
        pygame.draw.polygon(surface, self.raven_rim, tail, 2)
        pygame.draw.ellipse(surface, self.raven, body)
        pygame.draw.ellipse(surface, self.raven_rim, body, 2)
        pygame.draw.circle(surface, self.raven, head, head_r)
        pygame.draw.circle(surface, self.raven_rim, head, head_r, 2)

        pygame.draw.polygon(surface, self.beak, beak)
        pygame.draw.polygon(surface, self.raven_rim, beak, 2)
        pygame.draw.line(surface, self.raven_rim,
                         (cx + 27, cy - 10), (cx + beak_len - 6, cy - 7), 1)

        if wing == "down":
            wing_pts = [(cx + 8, cy - 6), (cx - 8, cy + 26), (cx - 26, cy + 14), (cx - 10, cy - 2)]
        elif wing == "up":
            wing_pts = [(cx + 8, cy - 6), (cx - 4, cy - 40), (cx - 26, cy - 24), (cx - 12, cy - 4)]
        else:
            wing_pts = [(cx + 8, cy - 6), (cx - 14, cy - 20), (cx - 34, cy - 10), (cx - 12, cy - 1)]
        pygame.draw.polygon(surface, self.raven_sheen, wing_pts)
        pygame.draw.polygon(surface, self.raven_rim, wing_pts, 2)
        for tip in wing_pts[1:3]:
            pygame.draw.line(surface, self.raven, wing_pts[0], tip, 2)

        eye_r = 7 if self.friendly else 5
        pygame.draw.circle(surface, self.eye_white, (head[0] + 4, head[1] - 2), eye_r)
        pygame.draw.circle(surface, (12, 12, 16), (head[0] + 5, head[1] - 2), eye_r - 3)
        if self.friendly:
            # lichtpuntje in het oog maakt hem meteen een stuk vriendelijker
            pygame.draw.circle(surface, WHITE, (head[0] + 7, head[1] - 5), 2)
        return surface


class SunnyRavensteinTheme(RavensteinTheme):
    """Hetzelfde stadje op een zonnige dag: gekleurde gevels, rode daken,
    wolken, vlaggetjes op de torens en een blijere raaf."""

    name = "ravenstein-dag"
    title = "FLAPPY RAAF"

    sky_top = (118, 180, 214)
    sky_bottom = (216, 234, 238)
    ink = (58, 46, 40)
    panel = (46, 40, 48, 228)
    text_dim = (242, 230, 212)
    text_faint = (198, 182, 168)
    haze = None

    town_colors = [(226, 196, 146), (206, 140, 116), (240, 230, 212),
                   (168, 192, 170), (198, 166, 168), (166, 188, 206)]
    roof = (172, 102, 84)
    window = (250, 248, 240)
    church_body = (244, 232, 206)
    church_spire = (128, 176, 162)
    mill_body = (246, 238, 218)
    mill_cap = (172, 102, 84)
    sail = (92, 68, 54)
    bridge = (104, 116, 126)
    clouds = [(120, 90, 1.0), (520, 60, 0.8), (900, 130, 1.2),
              (1320, 80, 0.9), (1700, 150, 1.1)]

    water = (126, 178, 192)
    water_light = (172, 206, 214)
    quay = (218, 204, 182)
    cobble = (198, 180, 158)
    cobble_dark = (172, 152, 132)
    grass = (146, 178, 124)

    brick = (192, 132, 110)
    brick_dark = (150, 96, 78)
    brick_light = (214, 158, 134)
    mortar = (226, 198, 180)
    stone = (238, 230, 212)
    stone_dark = (188, 170, 144)
    slit = (110, 62, 44)
    pennant = (196, 98, 88)

    raven = (58, 56, 84)            # ravenveren glanzen blauwpaars
    raven_sheen = (110, 104, 156)
    raven_rim = (188, 182, 224)
    beak = (250, 190, 84)
    eye_white = (255, 255, 255)
    friendly = True


# ---------------------------------------------------------------------------
# Klassiek
# ---------------------------------------------------------------------------

HILL = (126, 190, 150)
GROUND = (222, 196, 132)
GROUND_DARK = (198, 170, 106)
GRASS = (110, 180, 116)
PIPE = (94, 186, 92)
PIPE_DARK = (62, 140, 66)
PIPE_LIGHT = (140, 214, 134)


class ClassicTheme(Theme):
    name = "klassiek"
    title = "FLAPPY RAAF"

    def __init__(self):
        self.clouds = [(i * 213.0, 40 + (i * 53) % 260, 0.6 + (i % 5) * 0.2)
                       for i in range(6)]

    def draw_far(self, surface, scroll):
        offset = scroll * 0.25
        for base_x, y, scale in self.clouds:
            x = (base_x - offset) % (WIDTH + 400) - 200
            w, h = int(120 * scale), int(46 * scale)
            for dx, dy, mul in ((0, 0, 1.0), (int(w * 0.42), int(-h * 0.35), 0.75),
                                (int(w * 0.78), 0, 0.85)):
                pygame.draw.ellipse(surface, WHITE,
                                    (int(x + dx), int(y + dy), int(w * mul), int(h * mul)))
        offset = scroll * 0.5
        base = HEIGHT - GROUND_H
        for i in range(-1, 6):
            x = (i * 320 - offset) % (WIDTH + 640) - 320
            pygame.draw.ellipse(surface, HILL, (int(x), base - 130, 420, 260))

    def draw_obstacle(self, surface, pipe):
        for rect in (pipe.top_rect, pipe.bottom_rect):
            if rect.height <= 0:
                continue
            pygame.draw.rect(surface, PIPE, rect)
            pygame.draw.rect(surface, PIPE_LIGHT, (rect.x + 8, rect.y, 14, rect.height))
            pygame.draw.rect(surface, PIPE_DARK, rect, 4)
        lip_h = 30
        top, bottom = pipe.top_rect, pipe.bottom_rect
        for lip in (pygame.Rect(top.x - 10, top.bottom - lip_h, PIPE_W + 20, lip_h),
                    pygame.Rect(bottom.x - 10, bottom.top, PIPE_W + 20, lip_h)):
            pygame.draw.rect(surface, PIPE, lip)
            pygame.draw.rect(surface, PIPE_LIGHT, (lip.x + 8, lip.y, 14, lip.height))
            pygame.draw.rect(surface, PIPE_DARK, lip, 4)

    def draw_ground(self, surface, scroll):
        top = HEIGHT - GROUND_H
        pygame.draw.rect(surface, GRASS, (0, top, WIDTH, 18))
        pygame.draw.rect(surface, GROUND, (0, top + 18, WIDTH, GROUND_H - 18))
        offset = int(scroll) % 48
        for x in range(-48, WIDTH + 48, 48):
            pygame.draw.line(surface, GROUND_DARK, (x - offset, top + 18),
                             (x - offset + 24, HEIGHT), 5)

    def make_bird_frames(self):
        return [self._bird(wing) for wing in ("glide", "down", "up")]

    def _bird(self, wing):
        size = int(BIRD_R * 4)
        surface = pygame.Surface((size, size), pygame.SRCALPHA)
        cx, cy = size // 2, size // 2
        pygame.draw.circle(surface, (58, 62, 70), (cx, cy), BIRD_R + 2)
        pygame.draw.circle(surface, (250, 208, 70), (cx, cy), BIRD_R)
        pygame.draw.circle(surface, (255, 232, 150), (cx - 5, cy - 7), BIRD_R - 11)
        if wing == "down":
            rect = (cx - 18, cy + 4, 24, 15)
        elif wing == "up":
            rect = (cx - 18, cy - 16, 24, 15)
        else:
            rect = (cx - 16, cy + 1, 22, 13)
        pygame.draw.ellipse(surface, (238, 176, 54), rect)
        pygame.draw.ellipse(surface, (58, 62, 70), rect, 2)
        pygame.draw.circle(surface, WHITE, (cx + 9, cy - 8), 8)
        pygame.draw.circle(surface, (38, 46, 56), (cx + 12, cy - 8), 4)
        pygame.draw.polygon(surface, (240, 140, 60),
                            [(cx + 18, cy - 1), (cx + 34, cy + 4), (cx + 18, cy + 10)])
        pygame.draw.polygon(surface, (58, 62, 70),
                            [(cx + 18, cy - 1), (cx + 34, cy + 4), (cx + 18, cy + 10)], 2)
        return surface


THEMES = {
    "arcade": ArcadeTheme,
    "ravenstein-dag": SunnyRavensteinTheme,
    "ravenstein": RavensteinTheme,
    "klassiek": ClassicTheme,
}


def get_theme(name):
    return THEMES.get(str(name).lower(), ArcadeTheme)()
