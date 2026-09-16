"""Sprongdetectie.

Zet een stroom sensorwaarden om in losse "hits" (sprongen).

Twee smaken, afhankelijk van de sensor:

* Continu (adc): er komt constant een waarde binnen. We houden een langzaam
  meebewegende nullijn bij, kijken hoe ver het signaal daar bovenuit piekt en
  gebruiken hysterese (threshold omhoog, release omlaag) plus een cooldown.
* Impuls (gpio / toetsenbord): er komt alleen iets binnen als er iets gebeurt.
  Dan is alleen de cooldown nog van belang, want de module heeft zelf al een
  drempel (het potmetertje).

Deze module is bewust vrij van pygame en GPIO, zodat hij los te testen is.
"""

import time
from collections import deque


class Sample:
    __slots__ = ("t", "value")

    def __init__(self, t, value):
        self.t = t
        self.value = value


class Hit:
    __slots__ = ("t", "strength", "level")

    def __init__(self, t, strength, level):
        self.t = t
        self.strength = strength
        self.level = level

    def __repr__(self):
        return "Hit(t=%.3f, strength=%.2f, level=%.3f)" % (self.t, self.strength, self.level)


class JumpDetector:
    def __init__(self, threshold=0.12, release=0.05, cooldown_ms=250,
                 auto_baseline=True, baseline_alpha=0.002, strength_max=0.5,
                 peak_window_ms=25, impulse_mode=False):
        self.threshold = float(threshold)
        self.release = float(release)
        self.cooldown = float(cooldown_ms) / 1000.0
        self.auto_baseline = bool(auto_baseline) and not impulse_mode
        self.baseline_alpha = float(baseline_alpha)
        self.strength_max = float(strength_max)
        self.peak_window = max(0.0, float(peak_window_ms) / 1000.0)
        self.impulse_mode = bool(impulse_mode)

        self.baseline = None
        self.level = 0.0          # huidig signaal boven de nullijn
        self.peak = 0.0           # langzaam zakkende piek, puur voor de meter
        self.last_hit_t = -1e9
        self.last_hit = None
        # Hoeveel tikken de cooldown heeft weggegooid. Puur om te kunnen zien
        # waar gemiste sprongen vandaan komen: staat dit op nul terwijl je wel
        # sprongen mist, dan heeft de sensor ze nooit gezien en moet je aan het
        # potmetertje draaien. Loopt het op, dan gooit de cooldown ze weg.
        self.blocked = 0
        self.armed = True
        self.hit_times = deque(maxlen=200)

        # lopende meting: na het passeren van de drempel kijken we nog heel
        # even door om de echte piekhoogte te pakken (= hoe hard de sprong was)
        self._pending_t = None
        self._pending_peak = 0.0
        self._pending_until = None

    # -- instellen tijdens het spelen -------------------------------------

    def set_threshold(self, value):
        self.threshold = max(0.005, min(1.0, float(value)))
        # release blijft netjes onder de drempel hangen
        self.release = min(self.release, self.threshold * 0.8)

    # -- verwerking --------------------------------------------------------

    def feed(self, samples):
        """Verwerk een lijst Samples, geef de gedetecteerde Hits terug."""
        hits = []
        for sample in samples:
            hit = self._feed_one(sample)
            if hit is not None:
                hits.append(hit)
        # Een piekmeting die nog openstaat maar waarvan de tijd om is alsnog
        # afronden, ook als er net even geen meting binnenkwam.
        if self._pending_until is not None:
            now = samples[-1].t if samples else time.monotonic()
            if now >= self._pending_until:
                hits.append(self._emit())
        return hits

    def _feed_one(self, sample):
        value = sample.value
        now = sample.t

        if self.baseline is None:
            self.baseline = value if self.auto_baseline else 0.0

        level = abs(value - self.baseline) if self.auto_baseline else abs(value)
        self.level = level
        if level > self.peak:
            self.peak = level

        if self.impulse_mode:
            return self._impulse(now, level)

        if self._pending_until is not None:
            self._pending_peak = max(self._pending_peak, level)
            if now >= self._pending_until:
                return self._emit()
            return None

        # Nullijn alleen bijwerken als het rustig is, anders loopt hij achter
        # een sprong aan en wordt de detectie ongevoelig.
        if level < self.release:
            self.baseline += self.baseline_alpha * (value - self.baseline)

        cooled_down = (now - self.last_hit_t) >= self.cooldown
        if not self.armed and level < self.release and cooled_down:
            self.armed = True

        if self.armed and cooled_down and level >= self.threshold:
            self.armed = False
            self.last_hit_t = now
            self._pending_t = now
            self._pending_peak = level
            if self.peak_window <= 0:
                return self._emit()
            self._pending_until = now + self.peak_window
            return None
        return None

    def _impulse(self, now, level):
        if level < 0.5:
            return None
        if (now - self.last_hit_t) < self.cooldown:
            self.blocked += 1
            return None
        self.last_hit_t = now
        self._pending_t = now
        self._pending_peak = level
        return self._emit()

    def _emit(self):
        level = self._pending_peak
        span = max(1e-6, self.strength_max - self.threshold)
        strength = max(0.0, min(1.0, (level - self.threshold) / span))
        if self.impulse_mode:
            strength = 1.0
        hit = Hit(self._pending_t, strength, level)
        self.hit_times.append(hit.t)
        self.last_hit = hit
        self._pending_t = None
        self._pending_peak = 0.0
        self._pending_until = None
        return hit

    # -- info voor de debug overlay ---------------------------------------

    def decay_peak(self, dt, per_second=2.5):
        # Een impulssensor stuurt niets tussen de tikken door, dus laten we het
        # niveau zelf zakken. Anders blijft de meter na de eerste tik vol staan.
        if self.impulse_mode:
            self.level = max(0.0, self.level - dt * 4.0)
        self.peak = max(self.level, self.peak - per_second * dt)

    def hits_per_minute(self, window=10.0, now=None):
        now = time.monotonic() if now is None else now
        recent = [t for t in self.hit_times if now - t <= window]
        if not recent:
            return 0.0
        return len(recent) * (60.0 / window)
