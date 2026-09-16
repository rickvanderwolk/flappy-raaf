"""Geluidjes, in code opgewekt zodat er geen geluidsbestanden nodig zijn.

Twee sets, om te wisselen met sound.style in config.json:

* trampoline  een dommig "boing" met naveren, zoals je van een trampoline
              verwacht. Standaard.
* piep        nette korte piepjes; rustiger als het boingen gaat vervelen.

Als er geen geluidskaart is (of de mixer weigert) valt alles stil terug op
niets doen; het spel draait gewoon door.
"""

import math
import struct

RATE = 44100


def _render(f_start, f_end, ms, volume=0.25, shape="sine",
            vibrato_hz=0.0, vibrato_depth=0.0, decay=0.45, bend=1.0):
    """Wek een toon op die van f_start naar f_end glijdt.

    De fase wordt opgeteld in plaats van per sample opnieuw uitgerekend;
    anders klopt de toonhoogte tijdens het glijden niet.
    """
    count = max(1, int(RATE * ms / 1000.0))
    data = bytearray()
    phase = 0.0
    for index in range(count):
        progress = index / float(count)
        freq = f_start + (f_end - f_start) * (progress ** bend)
        if vibrato_hz:
            freq *= 1.0 + vibrato_depth * math.sin(2.0 * math.pi * vibrato_hz * index / RATE)
        phase += 2.0 * math.pi * freq / RATE

        if shape == "square":
            value = 1.0 if math.sin(phase) >= 0 else -1.0
        elif shape == "triangle":
            value = 2.0 / math.pi * math.asin(max(-1.0, min(1.0, math.sin(phase))))
        else:
            value = math.sin(phase)

        envelope = 1.0
        if progress > (1.0 - decay):
            envelope = (1.0 - progress) / decay
        if progress < 0.04:
            envelope *= progress / 0.04
        sample = max(-1.0, min(1.0, value * envelope * volume))
        data += struct.pack("<h", int(sample * 32767))
    return bytes(data)


# Elk geluid is een lijst tonen die achter elkaar geplakt worden.
# Alles met zachte sinussen: een blokgolf met veel vibrato klinkt niet als een
# boing maar als een zoemer.
STYLES = {
    "trampoline": {
        # licht veerkrachtig boinkje, zakt een beetje in toon
        "flap": [dict(f_start=560, f_end=300, ms=150, volume=0.17,
                      vibrato_hz=13, vibrato_depth=0.14, decay=0.6, bend=0.8)],
        # Twee korte schone noten omhoog. Bewust GEEN glijtoon en geen
        # vibrato: dat maakt het te veel familie van de sprong. Het verschil
        # zit in het gebaar (twee stapjes tegenover een wiebel), niet in de
        # toonhoogte, want dan hoor je het niet tijdens het spelen.
        "score": [dict(f_start=460, f_end=460, ms=70, volume=0.15, decay=0.5),
                  dict(f_start=690, f_end=690, ms=120, volume=0.15, decay=0.6)],
        # zacht wegzakkend woepsje, geen herrie
        "crash": [dict(f_start=420, f_end=140, ms=300, volume=0.18,
                       vibrato_hz=7, vibrato_depth=0.2, decay=0.7, bend=0.7)],
    },
    "piep": {
        "flap": [dict(f_start=520, f_end=900, ms=90, volume=0.16)],
        "score": [dict(f_start=880, f_end=1320, ms=120, volume=0.15)],
        "crash": [dict(f_start=320, f_end=90, ms=320, volume=0.18)],
    },
}


class Sounds:
    def __init__(self, enabled=True, style="trampoline"):
        self.enabled = False
        self.style = style if style in STYLES else "trampoline"
        self.flap = self.score = self.crash = None
        if not enabled:
            return
        try:
            import pygame

            pygame.mixer.init(frequency=RATE, size=-16, channels=1, buffer=512)
            for name, parts in STYLES[self.style].items():
                buffer = b"".join(_render(**part) for part in parts)
                setattr(self, name, pygame.mixer.Sound(buffer=buffer))
            self.enabled = True
        except Exception:
            self.enabled = False

    def play(self, which):
        if not self.enabled:
            return
        sound = getattr(self, which, None)
        if sound is not None:
            try:
                sound.play()
            except Exception:
                pass
