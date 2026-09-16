"""Afmetingen van het speelveld.

Alles wordt getekend op een vast "logisch" veld van 1280x720; pygame schaalt
dat naar het echte scherm. Zowel het spel als de thema's rekenen hiermee.
"""

WIDTH, HEIGHT = 1280, 720
GROUND_H = 90          # hoogte van de grond onderin
PIPE_W = 110           # breedte van een obstakel
BIRD_X = 320           # de vogel blijft op een vaste x staan
BIRD_R = 24            # straal voor de botsing
