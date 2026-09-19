"""Blokletters zoals op een oude arcadekast, zonder fontbestand.

Elke letter is 5 bij 7 blokjes. Tekst wordt eerst op ware grootte getekend,
met een donkere rand en eventueel een schaduw, en dan zonder vervagen
opgeblazen. Alles in hoofdletters: dat leest van een afstand het best, en
zo hoorde het in de hal.

    render("GAME OVER", 8, (255, 255, 255))   een surface, 8 px per blokje
    draw(screen, "3", (640, 300), 16, WHITE)  gecentreerd op dat punt
"""

import unicodedata

import pygame

GLYPHS = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".####"],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "J": ["..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "#.#.#", ".#.#."],
    "X": ["#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
    # Cijfers hoekig, zonder schuine streepjes: groot in beeld (de score,
    # het aftellen) blijven ze zo strak.
    "0": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", ".###.", "#....", "#....", "#####"],
    "3": [".###.", "#...#", "....#", "..##.", "....#", "#...#", ".###."],
    "4": ["#...#", "#...#", "#...#", "#####", "....#", "....#", "....#"],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "6": [".###.", "#....", "#....", "####.", "#...#", "#...#", ".###."],
    "7": ["#####", "....#", "....#", "...#.", "..#..", "..#..", "..#.."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", ".####", "....#", "....#", ".###."],
    " ": ["...", "...", "...", "...", "...", "...", "..."],
    ".": [".", ".", ".", ".", ".", ".", "#"],
    ",": ["..", "..", "..", "..", "..", ".#", "#."],
    "!": ["#", "#", "#", "#", "#", ".", "#"],
    "?": [".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."],
    ":": [".", "#", ".", ".", ".", "#", "."],
    ";": ["..", ".#", "..", "..", "..", ".#", "#."],
    "-": ["....", "....", "....", "####", "....", "....", "...."],
    "+": [".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."],
    "=": [".....", ".....", "#####", ".....", "#####", ".....", "....."],
    "/": ["....#", "....#", "...#.", "..#..", ".#...", "#....", "#...."],
    "%": ["##..#", "##..#", "...#.", "..#..", ".#...", "#..##", "#..##"],
    "'": ["#", "#", ".", ".", ".", ".", "."],
    '"': ["#.#", "#.#", "...", "...", "...", "...", "..."],
    "(": [".#", "#.", "#.", "#.", "#.", "#.", ".#"],
    ")": ["#.", ".#", ".#", ".#", ".#", ".#", "#."],
    "<": ["...#", "..#.", ".#..", "#...", ".#..", "..#.", "...#"],
    ">": ["#...", ".#..", "..#.", "...#", "..#.", ".#..", "#..."],
    "_": [".....", ".....", ".....", ".....", ".....", ".....", "#####"],
    "*": [".....", "#.#.#", ".###.", "#####", ".###.", "#.#.#", "....."],
    "#": [".#.#.", ".#.#.", "#####", ".#.#.", "#####", ".#.#.", ".#.#."],
    "\u2665": [".....", ".#.#.", "#####", "#####", ".###.", "..#..", "....."],   # ♥
    "\u2661": [".....", ".#.#.", "#.#.#", "#...#", ".#.#.", "..#..", "....."],   # ♡
}

GLYPH_H = 7
SPACING = 1
_UNKNOWN = GLYPHS["?"]


def _clean(text):
    """Hoofdletters, en accenten eraf: het font heeft alleen gewone letters."""
    text = unicodedata.normalize("NFKD", str(text).upper())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def text_width(text, size=1):
    """Breedte in pixels, zonder rand of schaduw."""
    glyphs = [GLYPHS.get(ch, _UNKNOWN) for ch in _clean(text)]
    if not glyphs:
        return 0
    return (sum(len(g[0]) for g in glyphs) + SPACING * (len(glyphs) - 1)) * size


def _pixels(text):
    """De gevulde blokjes van de hele regel, als (x, y)."""
    points = []
    x = 0
    for ch in _clean(text):
        glyph = GLYPHS.get(ch, _UNKNOWN)
        for y, row in enumerate(glyph):
            for dx, cell in enumerate(row):
                if cell == "#":
                    points.append((x + dx, y))
        x += len(glyph[0]) + SPACING
    return points, max(0, x - SPACING)


_cache = {}
_CACHE_MAX = 400


def render(text, size, color, outline=(16, 14, 22), shadow=None):
    """Tekst als surface, size pixels per blokje.

    outline: een rand van een blokje eromheen, zodat het op elke achtergrond
    leesbaar is. shadow: nog een blokje schuin eronder, in een eigen kleur.
    """
    key = (text, size, tuple(color), outline and tuple(outline), shadow and tuple(shadow))
    surface = _cache.get(key)
    if surface is not None:
        return surface

    points, width = _pixels(text)
    pad = 1 if outline else 0
    extra = 1 if shadow else 0
    small = pygame.Surface((width + 2 * pad + extra, GLYPH_H + 2 * pad + extra), pygame.SRCALPHA)
    body = {(x + pad, y + pad) for x, y in points}
    edge = set()
    if outline:
        for x, y in body:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    edge.add((x + dx, y + dy))
        edge -= body
    if shadow:
        for x, y in body | edge:
            small.set_at((x + 1, y + 1), shadow)
    for point in edge:
        small.set_at(point, outline)
    for point in body:
        small.set_at(point, color)

    surface = pygame.transform.scale(small, (small.get_width() * size, small.get_height() * size))
    if len(_cache) >= _CACHE_MAX:
        _cache.clear()
    _cache[key] = surface
    return surface


def draw(surface, text, pos, size, color, anchor="center", **style):
    """Teken tekst met pos als midden (of als topleft/midtop/...)."""
    label = render(text, size, color, **style)
    rect = label.get_rect(**{anchor: (int(pos[0]), int(pos[1]))})
    surface.blit(label, rect)
    return rect
