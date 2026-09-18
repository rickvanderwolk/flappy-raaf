"""Van gemeten sprongen naar hoe hoog de raaf vliegt.

Twee dingen verschillen per speler, en die leren we dus per speler:

* Hoe het doek op jou reageert. Wie zwaarder is duwt het dieper in voor
  dezelfde sprong. De energie in het ingedrukte doek (1/2 k A^2) gaat op aan
  jou terugtillen tot het rustpunt (m g A) en daarna tot je hoogste punt
  (m g h). Dus:

      h + A = c * A^2        met c = k / (2 m g), per speler anders

  Die c leren we uit gemeten vluchten. Daarna weten we op het diepste punt al
  hoe hoog de sprong wordt die dan nog moet beginnen, en kan de raaf meteen
  mee omhoog in plaats van pas bij je volgende landing.

* Hoe hoog je normaal springt. Een kind haalt 15 cm, een volwassene 40. Je
  normale sprong komt in het midden van het scherm. Twee keer zo hoog
  (height_range) is de bovenkant, half zo hoog de onderkant. Dat is een
  verhouding en geen vast aantal cm, dus voor een kind voelt het net zo als
  voor een volwassene.
"""

import math
from collections import deque


def median(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else None


class JumpModel:
    def __init__(self, height_range=2.0, min_height_cm=3.0, history=8):
        self.height_range = max(1.1, float(height_range))
        self.min_height = float(min_height_cm)
        self._springs = deque(maxlen=int(history))
        self.reference = None      # normale spronghoogte van deze speler, cm

    @property
    def spring(self):
        """c uit h + A = c * A^2, of None als er nog niets geleerd is."""
        return median(self._springs)

    def learn(self, flight):
        """Leer van een afgeronde sprong hoe het doek op deze speler reageert."""
        if flight.depth <= 0 or flight.height < self.min_height:
            return
        self._springs.append((flight.height + flight.depth) / flight.depth ** 2)

    def predict(self, depth):
        """Hoe hoog wordt de sprong die op deze diepte begint? None: nog onbekend."""
        spring = self.spring
        if spring is None or depth <= 0:
            return None
        return max(0.0, spring * depth * depth - depth)

    def level(self, height):
        """0.0 is vlak boven de grond, 0.5 je normale sprong, 1.0 de bovenkant."""
        if self.reference is None or height is None or height < self.min_height:
            return 0.0
        x = 0.5 + 0.5 * math.log(height / self.reference) / math.log(self.height_range)
        return max(0.0, min(1.0, x))

    def forget(self):
        """Nieuwe speler."""
        self._springs.clear()
        self.reference = None
