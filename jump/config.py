"""Config laden en opslaan.

Alle waarden hebben een default, zodat een onvolledige of oude config.json
nooit een crash oplevert. Sleutels die met _ beginnen zijn commentaar en
worden genegeerd bij het inlezen, maar blijven wel bewaard bij opslaan.
"""

import copy
import json
import os

DEFAULTS = {
    "input": {
        "backend": "keyboard",
        "keyboard": {"key": "space"},
        "gpio": {
            "pin": 17,
            "pull": "down",
            "active_high": True,
            "bounce_ms": 3,
        },
        "adc": {
            "spi_bus": 0,
            "spi_device": 0,
            "channel": 0,
            "sample_rate_hz": 800,
        },
    },
    "detection": {
        "threshold": 0.12,
        "release": 0.05,
        "cooldown_ms": 250,
        "auto_baseline": True,
        "baseline_alpha": 0.002,
        "strength_max": 0.5,
        "peak_window_ms": 25,
    },
    "game": {
        "gravity": 650,
        "flap_speed": 350,
        "use_strength": False,
        "flap_speed_min": 280,
        "flap_speed_max": 430,
        "max_fall_speed": 550,
        "pipe_speed": 150,
        "pipe_gap": 280,
        "pipe_spacing": 460,
        "max_gap_step": 130,
        "speed_per_point": 1.5,
        "max_pipe_speed": 260,
        "gap_shrink_per_point": 1.2,
        "min_pipe_gap": 200,
        "restart_delay_ms": 1000,
    },
    "display": {
        "theme": "ravenstein-dag",
        "fullscreen": True,
        "width": 1280,
        "height": 720,
        "fps": 60,
        "show_debug": False,
        "hide_mouse": True,
    },
    "sound": {"enabled": True, "style": "trampoline"},
    "controls": {"keyboard_always_works": True},
}

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")


def _merge(base, override):
    """Voeg override samen met base. _-sleutels (commentaar) worden overgeslagen."""
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if key.startswith("_"):
            continue
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


class Config:
    def __init__(self, raw=None, path=None):
        self.path = path
        self.raw = raw if raw is not None else {}
        self.data = _merge(DEFAULTS, self.raw)

    @classmethod
    def load(cls, path=None):
        path = path or DEFAULT_PATH
        raw = {}
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        return cls(raw=raw, path=path)

    def get(self, dotted, default=None):
        node = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, dotted, value, persist=True):
        """Zet een waarde in de actieve config.

        persist=False houdt hem buiten de te bewaren versie, zodat een
        eenmalige vlag als --windowed niet later per ongeluk in config.json
        wordt opgeslagen.
        """
        parts = dotted.split(".")
        for target in ((self.data, self.raw) if persist else (self.data,)):
            node = target
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value

    def save(self, path=None):
        path = path or self.path or DEFAULT_PATH
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(self.raw, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        return path
