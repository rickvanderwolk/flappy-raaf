"""Geluid, in code opgewekt zodat er geen geluidsbestanden nodig zijn.

Drie sets, om te wisselen met sound.style in config.json:

* arcade      chiptune, lief met een arcade-randje. De sprongen zijn zachte
              fluitjes (omhoog of omlaag), vriendelijk voor alle leeftijden;
              een punt is het klassieke muntje, en het aftellen de piepjes
              van de speelhal. Bij game over een "bonk", "oh-oh" en een
              treurig trombonetje. Met een huppelend deuntje. Standaard.
* trampoline  een dommig "boing" met naveren.
* piep        nette korte piepjes.

Geluiden die een set niet heeft, vallen terug op de dichtstbijzijnde die hij
wel heeft (een hoge sprong wordt dan gewoon een sprong).

Als er geen geluidskaart is (of de mixer weigert) valt alles stil terug op
niets doen; het spel draait gewoon door.

Het uitrekenen kost op een Pi een paar seconden, dus het resultaat wordt
bewaard in ~/.cache/flappy-raaf. Verandert er iets in dit bestand, dan
rekent hij het de volgende keer vanzelf opnieuw uit.

    python3 -m jump.sound     speel alle geluiden van de arcade-set af
"""

import array
import hashlib
import math
import os
import random
import sys
import threading
import time

RATE = 22050   # chiptune heeft niet meer nodig, en het rekent twee keer zo snel

CACHE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "flappy-raaf")


def midi(note):
    """'C5', 'F#4' of 'Bb3' naar een frequentie."""
    names = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    semitone = names[note[0]]
    rest = note[1:]
    if rest.startswith("#"):
        semitone, rest = semitone + 1, rest[1:]
    elif rest.startswith("b"):
        semitone, rest = semitone - 1, rest[1:]
    number = 12 * (int(rest) + 1) + semitone
    return 440.0 * 2.0 ** ((number - 69) / 12.0)


# -- bouwstenen ---------------------------------------------------------------


def _wave(shape, phase, duty):
    """Een golfvorm op fase 0..1."""
    if shape == "square":
        return 1.0 if phase < duty else -1.0
    if shape == "triangle":
        return 4.0 * phase - 1.0 if phase < 0.5 else 3.0 - 4.0 * phase
    if shape == "saw":
        return 2.0 * phase - 1.0
    return math.sin(2.0 * math.pi * phase)


def tone(ms, f0, f1=None, shape="square", duty=0.5, duty_end=None, volume=0.3,
         attack=0.004, release=0.03, decay=0.0, bend=1.0,
         vibrato_hz=0.0, vibrato=0.0, tremolo_hz=0.0, tremolo=0.0, noise=0.0, rate=RATE):
    """Een toon die van f0 naar f1 glijdt, als lijst samples tussen -1 en 1.

    decay: exponentieel wegsterven, per seconde (0 = blijft staan).
    bend: hoe het glijden verloopt; boven 1 eerst langzaam, dan snel.
    duty_end: de pulsbreedte schuift mee, dat klinkt als een wah.
    noise: zoveel ruis erdoor, voor een schorre stem.
    De fase wordt opgeteld in plaats van per sample opnieuw uitgerekend;
    anders klopt de toonhoogte tijdens het glijden niet.
    """
    f1 = f0 if f1 is None else f1
    duty_end = duty if duty_end is None else duty_end
    count = max(1, int(rate * ms / 1000.0))
    rnd = random.Random(int(f0 * 7 + ms))
    out = []
    phase = 0.0
    for index in range(count):
        progress = index / float(count)
        t = index / float(rate)
        freq = f0 + (f1 - f0) * (progress ** bend)
        if vibrato:
            freq *= 1.0 + vibrato * math.sin(2.0 * math.pi * vibrato_hz * t)
        phase = (phase + freq / rate) % 1.0
        value = _wave(shape, phase, duty + (duty_end - duty) * progress)
        if noise:
            value = value * (1.0 - noise) + rnd.uniform(-1.0, 1.0) * noise
        envelope = 1.0
        if t < attack:
            envelope = t / attack
        left = (count - index) / float(rate)
        if left < release:
            envelope *= left / release
        if decay:
            envelope *= math.exp(-decay * t)
        if tremolo:
            envelope *= 1.0 - tremolo * (0.5 + 0.5 * math.sin(2.0 * math.pi * tremolo_hz * t))
        out.append(value * envelope * volume)
    return out


def hiss(ms, volume=0.2, decay=0.0, attack=0.002, release=0.02, color=1.0, color_end=None,
         seed=1, rate=RATE):
    """Ruis. color: hoe vaak per sample hij een nieuwe waarde kiest (1 = scherp,
    0.1 = dof gerommel). Zo klinkt hij als een hihat, een klap of een zucht."""
    color_end = color if color_end is None else color_end
    count = max(1, int(rate * ms / 1000.0))
    rnd = random.Random(seed)
    out = []
    held, acc = 0.0, 1.0
    for index in range(count):
        progress = index / float(count)
        t = index / float(rate)
        acc += color + (color_end - color) * progress
        if acc >= 1.0:
            acc -= 1.0
            held = rnd.uniform(-1.0, 1.0)
        envelope = 1.0
        if t < attack:
            envelope = t / attack
        left = (count - index) / float(rate)
        if left < release:
            envelope *= left / release
        if decay:
            envelope *= math.exp(-decay * t)
        out.append(held * envelope * volume)
    return out


def silence(ms, rate=RATE):
    return [0.0] * int(rate * ms / 1000.0)


def seq(*parts):
    out = []
    for part in parts:
        out.extend(part)
    return out


def mix(*layers):
    """Leg geluiden over elkaar. Een laag is een lijst, of (start_ms, lijst)."""
    placed = []
    for layer in layers:
        start, data = layer if isinstance(layer, tuple) else (0, layer)
        placed.append((int(RATE * start / 1000.0), data))
    out = [0.0] * max(offset + len(data) for offset, data in placed)
    for offset, data in placed:
        for index, value in enumerate(data):
            out[offset + index] += value
    return out


def notes(names, ms, **kw):
    """Een loopje: elke noot even lang, achter elkaar."""
    return seq(*(tone(ms, midi(name), **kw) for name in names))


# -- de arcade-set ------------------------------------------------------------


def _bonk():
    """Bonk! Een hol klopje, zoals een kokosnoot, met een doffe plof eronder."""
    return mix(tone(90, 620, 300, shape="sine", volume=0.24, decay=28.0, release=0.02),
               tone(160, 150, 60, shape="sine", volume=0.28, decay=16.0, bend=0.6, release=0.03))


def _uh_oh():
    """Oh-oh: twee zachte noten omlaag, zoals in een tekenfilm."""
    voice = dict(shape="triangle", volume=0.34, attack=0.02, release=0.05)
    return seq(tone(170, midi("E5"), **voice), silence(40),
               tone(340, midi("C#5"), midi("C5"), vibrato_hz=6, vibrato=0.02, bend=3.0, **voice))


def _trombone():
    """Wah wah wah waaaah, maar zacht: een driehoek met een beetje wah erdoor."""
    wah = dict(shape="square", duty=0.08, duty_end=0.4, volume=0.06, attack=0.03, release=0.06)
    body = dict(shape="triangle", volume=0.22, attack=0.03, release=0.06)
    parts = []
    for note, ms in (("G4", 300), ("F#4", 300), ("F4", 300)):
        parts += [mix(tone(ms, midi(note), **wah), tone(ms, midi(note), **body)), silence(40)]
    last = dict(vibrato_hz=5.5, vibrato=0.025, decay=1.1)
    parts.append(mix(tone(950, midi("E4"), **dict(wah, **last)), tone(950, midi("E4"), **dict(body, **last))))
    return seq(*parts)


def _fanfare():
    """Ta-ta-ta-taaa, ta-taaa: een nieuw record."""
    horn = dict(shape="square", duty=0.5, volume=0.06, release=0.03)
    body = dict(shape="triangle", volume=0.26, release=0.03)
    melody = [("G5", 110), (None, 20), ("G5", 110), (None, 20), ("G5", 110), (None, 20),
              ("C6", 420), (None, 60), ("A5", 140), (None, 20), ("C6", 700)]
    layers = []
    for style in (horn, body):
        part = []
        for note, ms in melody:
            if note is None:
                part.append(silence(ms))
            else:
                decay = 1.6 if ms > 300 else 0.0
                part.append(tone(ms, midi(note), decay=decay, **style))
        layers.append(seq(*part))
    return mix(*layers)


# De toonladder voor het inmeten: elke sprong een stapje hoger, in de toon
# van de muziek (C groot, vijftonig), dus het klinkt er altijd bij.
WARMUP_SCALE = ["C5", "D5", "E5", "G5", "A5", "C6", "D6", "E6", "G6", "A6", "C7"]


def _arcade():
    # Een zacht getokkeld noot: driehoek, met een vleugje blokgolf voor wat glans
    def pluck(note, ms=180, volume=0.3):
        return mix(tone(ms, midi(note), shape="triangle", volume=volume, decay=12.0, release=0.04),
                   tone(ms, midi(note), shape="square", duty=0.5, volume=volume * 0.15, decay=16.0,
                        release=0.04))

    whistle = dict(shape="triangle", release=0.04)
    sounds = {
        # een sprong die de raaf laat zakken: een fluitje omlaag, "bwoep"
        "jump_low": tone(170, 520, 250, volume=0.34, decay=7.0, bend=0.7, **whistle),
        # gewoon springen: een zacht veertje. Klinkt bij elke sprong, dus niet
        # te hard en niet te lang, anders gaat het vervelen
        "jump": tone(170, 230, 330, shape="triangle", volume=0.30, vibrato_hz=24, vibrato=0.08,
                     decay=11.0, release=0.04),
        # hoger springen: een fluitje omhoog, "fwiep!"
        "jump_high": tone(200, 400, 900, volume=0.30, decay=4.0, bend=1.3,
                          vibrato_hz=14, vibrato=0.015, **whistle),
        # veel hoger: een lang fluitje omhoog met sterretjes erachteraan
        "jump_super": seq(tone(280, 380, 1300, volume=0.28, bend=1.4, vibrato_hz=12,
                               vibrato=0.02, release=0.02, shape="triangle"),
                          notes(["G6", "C7", "E7"], 60, shape="triangle", volume=0.22, decay=10.0)),
        # een punt: het muntje uit de speelhal, met een driehoek eronder
        # zodat het niet schel wordt
        "score": seq(mix(tone(60, midi("B5"), shape="square", volume=0.07, release=0.005),
                         tone(60, midi("B5"), shape="triangle", volume=0.14, release=0.005)),
                     mix(tone(320, midi("E6"), shape="square", volume=0.07, decay=9.0),
                         tone(320, midi("E6"), shape="triangle", volume=0.14, decay=8.0))),
        # elke tien punten een loopje
        "milestone": seq(notes(["C5", "E5", "G5", "C6", "E6", "G6"], 55, shape="square", duty=0.25,
                               volume=0.10, release=0.01),
                         mix(tone(400, midi("C7"), shape="square", duty=0.25, volume=0.09, decay=5.0),
                             tone(400, midi("C7"), shape="triangle", volume=0.16, decay=5.0))),
        # op het nippertje erdoor: een zucht van opluchting
        "phew": hiss(260, volume=0.14, attack=0.12, release=0.12, color=0.25, color_end=0.9, seed=4),
        # er komt iemand spelen: het muntje in de kast
        "coin": seq(tone(50, midi("C6"), shape="square", volume=0.09, release=0.005),
                    tone(50, midi("G6"), shape="square", volume=0.09, release=0.005),
                    mix(tone(220, midi("C7"), shape="square", volume=0.08, decay=8.0),
                        tone(220, midi("C7"), shape="triangle", volume=0.14, decay=8.0))),
        # klaar met meten: een akkoordje omhoog
        "ready": seq(pluck("C5", 80), pluck("E5", 80), pluck("G5", 80), pluck("C6", 340)),
        # 3, 2, 1 ... GO!
        "count": mix(tone(120, midi("A4"), shape="square", volume=0.08, release=0.02),
                     tone(120, midi("A4"), shape="triangle", volume=0.14, release=0.02)),
        "go": mix(tone(450, midi("A5"), shape="square", volume=0.09, decay=2.5, release=0.05),
                  tone(450, midi("A5"), shape="triangle", volume=0.16, decay=2.5, release=0.05)),
        # geraakt: bonk, oh-oh, en een treurig trombonetje
        "gameover": seq(_bonk(), silence(120), _uh_oh(), silence(220), _trombone()),
        # geraakt, maar wel een nieuw record: bonk en dan een fanfare
        "record": seq(_bonk(), silence(260), _fanfare()),
    }
    for index, name in enumerate(WARMUP_SCALE):
        sounds["warmup%d" % index] = pluck(name)
    return sounds


def _trampoline():
    return {
        # licht veerkrachtig boinkje, zakt een beetje in toon
        "jump": tone(150, 560, 300, shape="sine", volume=0.17, vibrato_hz=13, vibrato=0.14,
                     decay=0.0, release=0.09, bend=0.8),
        # twee korte schone noten omhoog
        "score": seq(tone(70, 460, shape="sine", volume=0.15, release=0.035),
                     tone(120, 690, shape="sine", volume=0.15, release=0.07)),
        # zacht wegzakkend woepsje, geen herrie
        "gameover": tone(300, 420, 140, shape="sine", volume=0.18, vibrato_hz=7, vibrato=0.2,
                         release=0.21, bend=0.7),
    }


def _piep():
    return {
        "jump": tone(90, 520, 900, shape="sine", volume=0.16),
        "score": tone(120, 880, 1320, shape="sine", volume=0.15),
        "gameover": tone(320, 320, 90, shape="sine", volume=0.18),
    }


STYLES = {"arcade": _arcade, "trampoline": _trampoline, "piep": _piep}

# Wat een set niet heeft, klinkt als dit (of als niets)
FALLBACK = {
    "jump_low": "jump", "jump_high": "jump", "jump_super": "jump_high",
    "milestone": "score", "record": "gameover", "ready": "score",
}


# -- muziek -------------------------------------------------------------------


BPM = 124      # huppelen, niet jagen

# Akkoorden per maat, een maat is acht achtsten. Twee akkoorden in een maat
# krijgen elk de helft.
CHORDS = {
    "C": ["C", "E", "G"], "Am": ["A", "C", "E"], "F": ["F", "A", "C"],
    "G": ["G", "B", "D"], "Em": ["E", "G", "B"], "Dm": ["D", "F", "A"],
}
PROGRESSION = [["C"], ["Am"], ["F"], ["G"], ["C"], ["Am"], ["F", "G"], ["C"],
               ["F"], ["G"], ["Em"], ["Am"], ["F"], ["G"], ["F"], ["G"]]
BASS_ROOT = {"C": "C3", "Am": "A2", "F": "F2", "G": "G2", "Em": "E3", "Dm": "D3"}

# De melodie in achtsten: (noot, lengte). None is een rust. Een huppelend
# deuntje, want er wordt op gesprongen.
MELODY = [
    ("E5", 1), ("G5", 1), ("C6", 2), ("G5", 1), ("E5", 1), ("G5", 2),
    ("A5", 1), ("G5", 1), ("E5", 2), ("C5", 1), ("E5", 1), ("A4", 2),
    ("F5", 1), ("A5", 1), ("C6", 2), ("A5", 1), ("C6", 1), ("F6", 2),
    ("D6", 2), ("B5", 1), ("G5", 1), ("D5", 2), (None, 2),
    ("E5", 1), ("G5", 1), ("C6", 2), ("G5", 1), ("E5", 1), ("C6", 1), ("E6", 1),
    ("E6", 2), ("C6", 1), ("A5", 1), ("E5", 2), ("A5", 2),
    ("A5", 1), ("G5", 1), ("F5", 1), ("A5", 1), ("B5", 1), ("D6", 1), ("G6", 2),
    ("C6", 2), ("G5", 1), ("E5", 1), ("C5", 2), (None, 2),
    ("C6", 1), (None, 1), ("C6", 1), (None, 1), ("A5", 1), ("C6", 1), ("F6", 2),
    ("D6", 1), (None, 1), ("D6", 1), (None, 1), ("B5", 1), ("D6", 1), ("G6", 2),
    ("E6", 1), ("D6", 1), ("B5", 1), ("G5", 1), ("E5", 2), ("G5", 2),
    ("A5", 3), ("B5", 1), ("C6", 2), ("E6", 2),
    ("F6", 2), ("E6", 1), ("D6", 1), ("C6", 2), ("A5", 2),
    ("B5", 2), ("C6", 1), ("D6", 1), ("G5", 2), (None, 2),
    ("A5", 1), ("C6", 1), ("F6", 1), ("C6", 1), ("A5", 1), ("C6", 1), ("F6", 2),
    ("G6", 1), ("F6", 1), ("E6", 1), ("D6", 1), ("B5", 1), ("G5", 1), ("D5", 1), (None, 1),
]


def _pulse(freq, count, duty, rate):
    """Een blokgolf als lijst, snel: geen losse functieaanroep per sample."""
    step = freq / rate
    return [1.0 if (i * step) % 1.0 < duty else -1.0 for i in range(count)]


def _triangle(freq, count, rate):
    step = freq / rate
    return [4.0 * p - 1.0 if p < 0.5 else 3.0 - 4.0 * p
            for p in ((i * step) % 1.0 for i in range(count))]


def build_music(rate=RATE):
    """Het deuntje als een loop, genormaliseerd tussen -1 en 1.

    Dit is het zware werk (zo'n dertig seconden muziek); het draait daarom in
    een achtergronddraad. Alles in lijst-comprehensions: in een gewone lus per
    sample duurt dit op een Pi te lang.
    """
    eighth = int(rate * 60.0 / BPM / 2.0)
    total = eighth * 8 * len(PROGRESSION)
    out = [0.0] * total
    envelopes = {}

    def envelope(count, decay, gate):
        key = (count, decay, gate)
        if key not in envelopes:
            sounding = int(count * gate)
            release = max(1, int(rate * 0.012))
            env = []
            for i in range(count):
                if i >= sounding:
                    env.append(0.0)
                    continue
                value = math.exp(-decay * i / rate)
                if sounding - i < release:
                    value *= (sounding - i) / float(release)
                if i < 40:
                    value *= i / 40.0
                env.append(value)
            envelopes[key] = env
        return envelopes[key]

    def add(start, samples, volume):
        end = min(total, start + len(samples))
        out[start:end] = [a + b * volume for a, b in zip(out[start:end], samples)]

    def voice(freq, count, shape, duty=0.5, decay=0.0, gate=0.9):
        wave = _pulse(freq, count, duty, rate) if shape == "square" else _triangle(freq, count, rate)
        return [w * e for w, e in zip(wave, envelope(count, decay, gate))]

    # de melodie: een fluitje (driehoek) met een vleugje blokgolf, kort aangeslagen
    position = 0
    for name, length in MELODY:
        count = eighth * length
        if name:
            freq = midi(name)
            add(position, voice(freq, count, "triangle", decay=2.5, gate=0.8), 0.26)
            add(position, voice(freq, count, "square", duty=0.25, decay=3.5, gate=0.75), 0.07)
        position += count

    # bas: de grondtoon en een octaaf hoger om en om, zoals een stuiterbal
    # (en een trampoline)
    for bar, chords in enumerate(PROGRESSION):
        per_chord = 8 // len(chords)
        for part, chord in enumerate(chords):
            root = midi(BASS_ROOT[chord])
            for step in range(per_chord):
                start = (bar * 8 + part * per_chord + step) * eighth
                freq = root if step % 2 == 0 else root * 2
                add(start, voice(freq, eighth, "triangle", decay=3.0, gate=0.7), 0.26)

    # arpeggio: heel zacht getokkel van het akkoord, voor wat glans
    sixteenth = eighth // 2
    for bar, chords in enumerate(PROGRESSION):
        per_chord = 16 // len(chords)
        for part, chord in enumerate(chords):
            tones = [midi(n + "5") for n in CHORDS[chord]]
            for step in range(per_chord):
                start = (bar * 16 + part * per_chord + step) * sixteenth
                add(start, voice(tones[step % 3], sixteenth, "triangle", decay=14.0, gate=0.7), 0.06)

    # drums: een zachte plof op 1 en 3, een tikje op 2 en 4, en een heel zachte
    # hihat ertussen voor wat vaart
    kick = tone(110, 130, 50, shape="sine", volume=1.0, decay=20.0, bend=0.4, release=0.01,
                rate=rate)
    tick = hiss(40, volume=0.6, decay=70.0, color=0.5, seed=2, rate=rate)
    hat = hiss(25, volume=0.6, decay=110.0, color=1.0, seed=3, rate=rate)
    for bar in range(len(PROGRESSION)):
        for step in range(8):
            start = (bar * 8 + step) * eighth
            if step in (0, 4):
                add(start, kick, 0.32)
            elif step in (2, 6):
                add(start, tick, 0.09)
            if step % 2 == 1:
                add(start, hat, 0.035)

    peak = max(1e-6, max(abs(v) for v in out))
    return [v * (0.9 / peak) for v in out]


# -- afspelen -----------------------------------------------------------------


class Sounds:
    def __init__(self, enabled=True, style="arcade", music=True, music_volume=0.2, volume=1.0):
        self.enabled = False
        self.style = style if style in STYLES else "arcade"
        self.sounds = {}
        self.volume = max(0.0, min(1.0, float(volume)))
        self.music_volume = max(0.0, min(1.0, float(music_volume)))
        self._music = None
        self._music_wanted = False
        self._music_channel = None
        self._channels = 1
        self._rate = RATE
        if not enabled:
            return
        try:
            import pygame

            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=RATE, size=-16, channels=1, buffer=256)
            # Wat we echt kregen: pygame.init() opent de mixer al in stereo op
            # 44,1 kHz, en daar moeten de samples dan ook zo uitzien. Anders
            # speelt alles twee keer zo snel af, een octaaf te hoog.
            self._rate, _, self._channels = pygame.mixer.get_init()
            pygame.mixer.set_num_channels(16)
            pygame.mixer.set_reserved(1)
            self._music_channel = pygame.mixer.Channel(0)
            self._cache = self._cache_dir()
            stored = self._load(self.style)
            if stored is None:
                stored = {name: self._to_bytes(samples) for name, samples in STYLES[self.style]().items()}
                self._save(self.style, stored)
            self.sounds = {name: pygame.mixer.Sound(buffer=data) for name, data in stored.items()}
            self.enabled = True
        except Exception:
            self.enabled = False
            return
        if music and self.style == "arcade" and self.music_volume > 0:
            threading.Thread(target=self._build_music, daemon=True).start()

    def _cache_dir(self):
        """Een map per versie van dit bestand en per soort mixer."""
        with open(__file__, "rb") as handle:
            source = handle.read()
        key = repr((self._rate, self._channels, self.volume)).encode()
        return os.path.join(CACHE_DIR, hashlib.sha1(source + key).hexdigest()[:12])

    def _load(self, name):
        """Eerder uitgerekende geluiden, of None."""
        folder = os.path.join(self._cache, name)
        try:
            if not os.path.exists(os.path.join(folder, "klaar")):
                return None
            stored = {}
            for entry in os.listdir(folder):
                if entry.endswith(".raw"):
                    with open(os.path.join(folder, entry), "rb") as handle:
                        stored[entry[:-4]] = handle.read()
            return stored
        except OSError:
            return None

    def _save(self, name, stored):
        """Bewaren voor de volgende keer. Lukt dat niet, dan rekent hij gewoon opnieuw."""
        folder = os.path.join(self._cache, name)
        try:
            os.makedirs(folder, exist_ok=True)
            for key, data in stored.items():
                with open(os.path.join(folder, key + ".raw"), "wb") as handle:
                    handle.write(data)
            # als laatste: een half geschreven map wordt zo nooit gebruikt
            with open(os.path.join(folder, "klaar"), "w") as handle:
                handle.write("ok\n")
        except OSError:
            pass

    def _to_bytes(self, samples):
        if self._rate != RATE:
            # naar de snelheid van de mixer: elke sample zo vaak herhalen
            step = RATE / float(self._rate)
            samples = [samples[int(i * step)] for i in range(int(len(samples) / step))]
        ints = array.array("h", [int(max(-1.0, min(1.0, s * self.volume)) * 32767) for s in samples])
        if self._channels > 1:
            wide = array.array("h", bytes(2 * len(ints) * self._channels))
            for channel in range(self._channels):
                wide[channel::self._channels] = ints
            ints = wide
        return ints.tobytes()

    def _build_music(self):
        """Op de achtergrond: de eerste keer kost dit op een Pi een paar seconden."""
        import pygame

        try:
            stored = self._load("muziek")
            if stored is None:
                stored = {"loop": self._to_bytes(build_music())}
                self._save("muziek", stored)
            music = pygame.mixer.Sound(buffer=stored["loop"])
            music.set_volume(self.music_volume)
            self._music = music
        except Exception:
            self._music = None

    def play(self, which):
        if not self.enabled:
            return
        sound = self.sounds.get(which)
        while sound is None and which in FALLBACK:
            which = FALLBACK[which]
            sound = self.sounds.get(which)
        if sound is not None:
            try:
                sound.play()
            except Exception:
                pass

    def warmup_note(self, index):
        """Bij het inmeten: elke sprong een toon hoger."""
        name = "warmup%d" % max(0, min(len(WARMUP_SCALE) - 1, index))
        self.play(name if name in self.sounds else "jump")

    # -- muziek ------------------------------------------------------------

    def music_on(self):
        """Muziek aan, zodra hij klaar is (hij wordt op de achtergrond gemaakt)."""
        self._music_wanted = True
        self.tick()

    def music_off(self, fade_ms=250):
        self._music_wanted = False
        if self._music_channel is not None:
            try:
                self._music_channel.fadeout(fade_ms)
            except Exception:
                pass

    def tick(self):
        """Elk frame: start de muziek als hij gevraagd is en inmiddels klaar."""
        if not (self._music_wanted and self._music is not None and self._music_channel):
            return
        try:
            if not self._music_channel.get_busy():
                self._music_channel.play(self._music, loops=-1)
        except Exception:
            pass


def _demo():
    import pygame

    pygame.mixer.pre_init(RATE, -16, 1, 256)
    pygame.init()
    started = time.time()
    sounds = Sounds(style=sys.argv[1] if len(sys.argv) > 1 else "arcade")
    print("sets klaar in %.2f s" % (time.time() - started))
    if not sounds.enabled:
        print("geen geluid beschikbaar")
        return
    for name in ["coin"] + ["warmup%d" % i for i in range(5)] + [
            "ready", "count", "count", "count", "go", "jump", "jump", "jump_low", "jump_high",
            "jump_super", "score", "milestone", "phew", "gameover", "record"]:
        print("  %s" % name)
        sounds.play(name)
        length = sounds.sounds[name].get_length() if name in sounds.sounds else 0.3
        time.sleep(max(0.5, length + 0.25))
    print("muziek...")
    while sounds._music is None:
        time.sleep(0.1)
    print("muziek klaar na %.2f s" % (time.time() - started))
    sounds.music_on()
    time.sleep(32)


if __name__ == "__main__":
    _demo()
