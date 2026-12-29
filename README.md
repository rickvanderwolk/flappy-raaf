# 🐦‍⬛ Flappy Raaf

**Wat als een trampoline de controller van een spel is?**

Je springt, en de raaf op het scherm vliegt mee. Hoger springen is stijgen,
lager springen is zakken. Zo vlieg je tussen de torens van Ravenstein door.

<img src="docs/trampoline.jpg" height="300" alt="Een mini-trampoline voor een groot scherm met het beginscherm van Flappy Raaf" /> <img src="docs/sensor.jpg" height="300" alt="De afstandssensor en de Raspberry Pi op de grond onder de trampoline" />

![De raaf vliegt tussen vestingtorens door langs Ravenstein, links een metertje met de spronghoogte](docs/spelen.png)

| | |
| --- | --- |
| ![Beginscherm: de raaf zwaait en zegt IK WACHT...](docs/menu.png) | ![Je sprong meten: een hartje per sprong](docs/meten.png) |
| ![Na twintig punten gaat de zon onder en gaan de ramen aan](docs/avond.png) | ![Game over: de raaf zit duizelig op de kade en zegt AU!](docs/game-over.png) |

*A Flappy Bird-style game with a trampoline as the controller: jump higher to
climb, jump lower to sink. Runs on a Raspberry Pi with a distance sensor under
the mat, or on a computer with a simulated jumper. Documentation is in Dutch.*

## Hoe het werkt

Onder de trampoline ligt een sensor die zo'n 30 keer per seconde de afstand tot
het doek meet. Zo ziet het spel niet alleen dát je springt, maar ook hoe hard:
het volgt het doek omlaag en omhoog, en ziet wanneer je loskomt en weer landt.
Hoe harder je afzet, hoe langer je in de lucht bent en hoe hoger je sprong.

Het spel meet eerst wat voor jou een normale sprong is. Spring je daarna hoger
dan normaal, dan stijgt de raaf. Spring je lager, dan zakt hij. Zo kunnen
kinderen en volwassenen hetzelfde spel spelen.

## Proberen

Zonder trampoline, op een computer. Met de spatiebalk begin je met springen,
met ↑ en ↓ spring je hoger of lager:

```bash
bash setup.sh
./start.sh --backend sim --windowed
```

Met trampoline heb je een Raspberry Pi, een scherm en een HY-SRF05 of HC-SR04
nodig. Sluit de sensor niet rechtstreeks aan: hij geeft 5V terug en een Pi kan
maar 3,3V hebben. Zie [de sensor aansluiten](docs/uitleg.md#-de-sensor-hy-srf05).

Afstellen, automatisch starten en problemen oplossen staan in de
[uitgebreide uitleg](docs/uitleg.md).

## Ontstaan

Het idee ontstond tijdens het brainstormen met Sander van Rooij over
verschillende manieren van interactie met een spel. Hoe cool zou het zijn als je
een spel bestuurt door op een trampoline te springen?

Het eerste prototype is gemaakt voor een borrel bij Stadsmakerij in Ravenstein
op 6 september 2026. Dat had een trillingssensor. Die gaf te weinig informatie:
wel dát je landde, niet hoe hard je sprong. Sturen kon daardoor alleen met je
ritme, en hoger springen liet de raaf juist zakken. De afstandssensor die er nu
in zit, volgt de hele beweging van het doek. Daardoor is hoger springen nu ook
hoger vliegen.
