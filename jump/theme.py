"""Uiterlijk van het spel.

Een thema levert de kleuren en het tekenwerk: de lucht, de achtergrond, de
obstakels, de grond en de vogel. Het spel zelf weet niets van kleuren.

Er is een thema: arcade (jump/arcade.py), pixel art met de raaf langs de Maas
bij Ravenstein. Eerdere thema's (ravenstein-dag, ravenstein, klassiek) staan
nog in de git-geschiedenis. Een nieuw thema komt hier in THEMES en levert
dezelfde methodes en kleuren als ArcadeTheme.
"""

from .arcade import ArcadeTheme

THEMES = {
    "arcade": ArcadeTheme,
}


def get_theme(name):
    return THEMES.get(str(name).lower(), ArcadeTheme)()
