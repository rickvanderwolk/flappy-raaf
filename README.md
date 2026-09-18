# 🐦‍⬛ Flappy Raaf

Spring op de trampoline, de raaf op het scherm vliegt mee. Een
afstandssensor op de grond onder het doek meet hoe diep je het doek indrukt en
hoe lang je in de lucht hangt. **Elke sprong geeft de raaf een wipje: harder
springen is stijgen, zachter springen is zakken.**

Geen trampoline bij de hand? Er zit een gesimuleerde springer in die je met
de spatiebalk en de pijltjes bestuurt.

## ⚡ Snel starten

```bash
bash setup.sh                                  # eenmalig: venv + pygame
./start.sh --backend sim --windowed --debug    # zonder trampoline: spatie en pijltjes
./start.sh                                     # met de sensor onder het doek
```

## 🎮 Het spel

Je vliegt tussen de torens door, zoals in Flappy Bird. Elke sprong is een
wipje van de raaf: hij gaat omhoog als jij omhoog gaat en zakt als jij valt.
Je stuurt met hoe hoog je springt:

| wat je doet | wat de raaf doet |
| --- | --- |
| gewoon springen | blijft op hoogte, en wipt mee |
| harder springen | stijgt, per sprong een stuk |
| zachter springen | zakt, per sprong een stuk |
| ophouden | valt en raakt de grond |

**Iedereen zijn eigen normaal.** Een kind springt misschien 12 cm, een
volwassene 30. Daarom meet het spel bij een nieuwe speler eerst vijf sprongen
("even je sprong meten"). In die fase zijn er geen torens en ga je niet dood.
Daarna is je normale sprong de mediaan van je laatste 15 sprongen: een paar
keer harder of zachter om te sturen verschuift die niet, maar wie moe wordt
en langzaam lager gaat springen zakt niet eindeloos door. Het gaat om de
verhouding, dus voor een kind voelt het net zo als voor een volwassene:

| | normaal | raaf stijgt 130 px | raaf zakt 130 px |
| --- | --- | --- | --- |
| kind | 12 cm | 24 cm | 6 cm |
| volwassene | 30 cm | 60 cm | 15 cm |

Kleine afwijkingen tellen minder dan bewust harder of zachter springen
(`climb_curve`): je normale sprong varieert uit zichzelf al zo'n 20%, en
daar hoort de raaf niet van te dwalen.

Hoe hoog een sprong precies was, weet het spel pas als je landt. Maar wie na
zijn normale vluchttijd nog in de lucht hangt, springt al hoger dan normaal,
en dat stuk krijgt de raaf meteen. Bij het landen komt de rest erbij, en in
0,15 s staat de raaf op zijn nieuwe hoogte. Een sprong die 1,6 keer zo hoog is
als normaal brengt de raaf in de simulatie halverwege op 0,07 s na je landing;
eerder was dat een halve sprong later. Het wipje begint op het diepste punt
van het doek, dus de raaf is op zijn hoogste punt als jij dat bent.

Stop je met springen, of blijf je na een landing even staan, dan gaat de raaf
meteen zakken: eerst rustig, steeds iets sneller. Stoppen is dus ook een
manier om te zakken. Een halve seconde stilstaan kost zo'n 10 px, een hele
seconde 60 px, en echt stoppen brengt hem in ruim 2 s van het midden naar de
grond. Met een sprong vang je hem weer op, ook met de eerste sprong vanuit
stilstaan. Hang je juist langer in de lucht dan normaal, dan zakt hij niet:
dan spring je hoger.

Er is ook nog de oude besturing, `control.mode` op `level`: daar is hoe hoog
je springt hoe hoog de raaf hangt, met je normale sprong in het midden. Die
reageerde in de simulatie sneller, maar op de trampoline hing de raaf stil
zolang je even hoog sprong, en stuurde hij op een voorspelling die daar niet
klopte (zie hieronder).

Spring je na game over gewoon door, dan ben je dezelfde speler en begint het
spel meteen. Heeft er 5 seconden niemand gesprongen, dan meet het spel de
volgende speler opnieuw. Op het doek stappen en stilstaan telt daarbij niet
als springen.

Onder de score staat hoe hoog je laatste sprong was, en bij game over je
hoogste sprong.

### Het trucje

De sensor ziet het doek op en neer gaan, zo'n 30 keer per seconde. Daar
halen we twee dingen uit.

**1. Hoe lang je los bent, zegt precies hoe hoog je sprong.** Omhoog en
omlaag duren even lang, dus hoogte = g·t²/8. Dat hangt niet af van hoe zwaar
je bent of hoe strak het doek staat:

| in de lucht | hoogte |
| --- | --- |
| 0,3 s | 11 cm |
| 0,5 s | 31 cm |
| 0,7 s | 60 cm |

Tussen twee metingen zit 33 ms, en dat is op een halve seconde al 13%
hoogte. Daarom rekent het spel het moment van landen en loskomen terug uit
de metingen *op* het doek. In de simulatie zit de gemeten hoogte er bij
gewone sprongen 1 à 2% naast.

**2. Op het diepste punt voorspellen (alleen bij `level`).** De vluchttijd is pas
bekend als je weer landt. Wacht de raaf daarop, dan gaat hij omhoog terwijl
jij naar beneden komt. Maar de energie van je sprong zit al in het ingedrukte
doek. Het doek is een veer (½·k·A²) die jou eerst terugtilt tot het rustpunt
en daarna tot je hoogste punt:

```
hoogte + diepte = c · diepte²        c = k / (2·m·g)
```

`c` verschilt per speler: wie zwaarder is duwt het doek dieper in voor
dezelfde sprong. Het spel leert `c` uit de vluchttijden van je sprongen. Zo
weet het op het diepste punt van elke landing hoe hoog de sprong wordt die
dan nog moet beginnen, en gaat de raaf omhoog op het moment dat jij
gelanceerd wordt. In de simulatie zit die voorspelling er een paar procent
naast. Op onze mini-trampoline niet: daar ging het doek bij normaal springen
13 à 16 cm diep en bij hard springen 16 à 17 cm. De extra hoogte kwam uit de
benen, niet uit het doek. Vier gelijke sprongen van 9 cm werden voorspeld als
12, 13, 16 en 15 cm, en de raaf schoot mee op en neer. Daarom stuurt `flap`
alleen op de gemeten vluchttijd, en staat `control.predict` in de
meegeleverde config uit. Hoe het op jouw trampoline gaat, laat
`./start.sh --monitor` per sprong zien.

### Waarom niet meer op ritme

De eerste versie had een piezo-trilsensor. Die hoort alleen "tik", dus
stuurde je met je ritme: sneller springen was stijgen. Dat liep op drie
dingen stuk. Harder springen kon nooit hoger vliegen worden, want hoger
springen maakt je ritme vanzelf trager en liet je dus juist zakken. Het
frame trilt na, wat spooktikken gaf, cooldowns en een potmetertje. En het
neutrale ritme verschilt per speler. Een afstandssensor meet de hoogte
zelf, en dan is er niets meer om omheen te werken: bij `flap` telt de hoogte
van je sprong, niet hoe snel je springt. De piezo-versie staat nog in de
git-geschiedenis.

### Thema's

Drie uiterlijken, om te wisselen met `display.theme` in `config.json` of
eenmalig met `--theme`:

| thema | wat je ziet |
| --- | --- |
| `ravenstein-dag` | standaard: de raaf boven het zonnige vestingstadje, gekleurde gevels, rode daken, wolken en vaantjes op de torens |
| `ravenstein` | hetzelfde stadje in silhouet bij avondlicht, wat rustiger |
| `klassiek` | het gele vogeltje met groene pijpen |

```bash
./start.sh --theme ravenstein     # eenmalig de avondversie proberen
```

In beide Ravenstein-thema's vlieg je over de Maas langs het echte stadje:

| in beeld | wat het is |
| --- | --- |
| koepelkerk met kruis | de **Sint-Luciakerk** (1735), de enige barokke kerk in het noorden van het land, met koepelgewelf |
| poort met ramen erboven | de **Maaspoort**; daar werd van 1729 tot 1783 het winnende lot van de Ravensteinse loterij bekendgemaakt |
| molen op een wal | stellingmolen **De Nijverheid** (1857), met 30 meter de hoogste molen van Noord-Brabant, op de oude vestingwerken |
| achtkantig huisje op een heuveltje | het **theehuisje** (1890) boven een bolwerk |
| breed pand met fronton en serre | het **raadhuis**, voorgevel uit 1739 |
| huis met een kruis in de trapgevel | het **huis met de trapgevel** (1450), ooit een brouwerij |
| boogbrug rechts | de **Edithbrug** (1872), de spoorbrug over de Maas naar Niftrik |
| de obstakels | bakstenen **rondelen** met kantelen, naar de vestingwerken |
| de grond | kinderkopjes |

### Toetsen

| toets | doet |
| --- | --- |
| spatie | alleen in de simulatie: gaan springen / stil blijven staan |
| ↑ ↓ | alleen in de simulatie: hoger / lager springen |
| `D` | meter met de diepte van het doek, je spronghoogte en wat die de raaf opleverde |
| `F` | fullscreen aan/uit |
| `Esc` / `Q` | stoppen |

## 🔌 De sensor: HY-SRF05

Een ultrasoon afstandssensor. Hij stuurt een piep van 40 kHz omhoog en meet
hoe lang het duurt voor de echo van het doek terug is. Een HC-SR04 werkt
precies zo en kan ook.

### Aansluiten

> ⚠️ **De module draait op 5V en ECHO geeft 5V terug. De GPIO van een Pi kan
> maar 3,3V hebben.** ECHO gaat daarom *altijd* via een spanningsdeler naar de
> Pi. Rechtstreeks aansluiten sloopt je Pi. TRIG mag wel direct: 3,3V vanuit
> de Pi is genoeg voor de module.

| HY-SRF05 | Raspberry Pi |
| --- | --- |
| VCC | **5V** (pin 2) |
| GND | GND (pin 6) |
| TRIG | GPIO23 (pin 16) |
| ECHO | via de spanningsdeler naar GPIO24 (pin 18) |
| OUT | niet aansluiten |

```
ECHO ──[ 1k ]──┬── GPIO24 (pin 18)
               │
             [ 2k ]
               │
              GND
```

Elke verhouding van 1 op 2 is goed, dus 10k + 20k ook. Heb je geen 2k, zet
dan twee weerstanden van 1k in serie.

**Zet de Pi uit tijdens het bedraden.** VCC zit hier echt op 5V (pin 2): let
extra goed op dat die draad niet op 3V3 (pin 1) of op een GPIO-pin belandt.

### Plaatsen

- **Op de grond, recht onder het midden van het doek**, met de twee ronde
  ogen naar boven. Leg hem vlak en vast, bijvoorbeeld geschroefd op een
  tegel of plankje, zodat hij niet scheef getrapt wordt.
- **Houd de bundel vrij.** De sensor kijkt in een smalle kegel omhoog. Poten,
  veren, het net en hoog gras horen daar niet in; houd een cirkel van een
  halve meter rond het midden vrij.
- **Het doek mag de sensor nooit raken.** Kijk in de monitor hoe diep een
  flinke landing gaat ("afzet … cm diep") en vergelijk dat met de
  rustafstand. Op een mini-trampoline met korte poten kan het krap worden.
  Leg hem dan een stuk uit het midden: daar zakt het doek minder diep, maar
  de vluchttijd (en dus je spronghoogte) klopt nog precies. De voorspelling
  leert per speler toch opnieuw hoe diep "diep" is.
- **Hij is niet waterdicht.** Haal hem na het spelen binnen, of zet hem
  zo neer dat hij niet in een plas komt te staan.

### Eerste test

Het spel en de monitor kunnen niet tegelijk bij de sensor. Draait het spel
als service, stop dat dan eerst:

```bash
sudo systemctl stop trampoline-game
./start.sh --monitor
sudo systemctl start trampoline-game     # als je klaar bent
```

Met niemand op de trampoline hoor je een vaste afstand te zien met bijna
geen mislukte metingen. Stap erop en de balk loopt vol ("OP DOEK"). Spring,
en per sprong verschijnt een regel:

```
  sprong 4     29 cm hoog   vlucht 0.48s   afzet 35.1 cm diep   voorspeld  28 cm
  sprong 5     28 cm hoog   vlucht 0.48s   afzet 35.3 cm diep   voorspeld  29 cm
```

Achteraan staat hoe snel het doek vlak voor het loskomen omhoog kwam, en welke
hoogte dat voorspelt (`afzet 203 cm/s -> 21 cm`). Met die snelheid ga je de
lucht in, dus als die voorspelling klopt, kan de raaf al bij het loskomen
reageren in plaats van pas als je langer in de lucht hangt dan normaal. Het
spel gebruikt hem nog niet: eerst meten of hij op jouw trampoline klopt.

Stop je met Ctrl-C, dan krijg je een samenvatting: hoe hoog je meestal sprong
en hoeveel de voorspellingen ernaast zaten.

| wat je ziet | wat het is |
| --- | --- |
| wat je ziet | wat het is |
| --- | --- |
| `sensor start niet: ... busy` | het spel draait nog: `sudo systemctl stop trampoline-game` |
| `sensor start niet: ...` iets anders | gpiozero of lgpio ontbreekt: `bash setup.sh` |
| `de sensor ziet het doek niet` | geen echo: TRIG en ECHO verwisseld, VCC niet op 5V, de spanningsdeler, of het doek hangt verder weg dan `max_distance_cm` |
| de afstand springt alle kanten op, ook zonder iemand | de bundel raakt iets anders: poot, veer, gras. Of de sensor ligt scheef |
| voorspeld zit er steeds ver naast | alleen van belang bij `control.mode` `level`: zet `control.predict` op `false` |

Een springdoek is geweven. Een mesh-doek van een mini-trampoline kaatste in
de eerste test prima terug (27,4 cm, ±0,3 cm), maar de monitor is de plek
waar je dat zeker weet.

### Een andere trampoline

Daar hoef je niets voor te doen. Het spel stelt zelf bij:

| wat verschilt | hoe het spel zich aanpast |
| --- | --- |
| hoe hoog het doek hangt | de rust is het verste stuk van de laatste tien seconden: het doek kan wel ingedrukt worden, maar hangt nooit lang verder weg dan in rust. Verschuift de sensor, dan loopt het mee |
| hoe hard het doek natrilt | natrillen komt vlak na het loskomen en is veel ondieper dan de afzet. Dat is een verhouding, dus het klopt voor een stug mini-doek en voor een grote tuintrampoline |
| hoe stug het doek is, hoe zwaar je bent | de hoogte komt uit de vluchttijd, en die hangt daar niet van af. Bij `level` met `predict` leert de voorspelling per speler hoe diep het doek zakt voor een sprong |
| hoe hoog je springt | je eigen normale sprong houdt de raaf op hoogte |

Vast staan alleen drie drempels in cm. Die hangen niet af van de trampoline,
maar van hoe onrustig de sensor meet, en de standaard heeft ruim marge:

| in `config.json` | betekent |
| --- | --- |
| `detection.contact_cm` (3) | dieper dan dit staat er iemand op het doek |
| `detection.release_cm` (1,5) | binnen dit stuk van rust ben je weer los |
| `detection.min_bounce_cm` (4) | ondieper is nooit een landing |

Alleen als de monitor buiten veel meer ruis laat zien dan een halve cm, zet je
ze wat hoger. Wat je misschien wel wilt aanpassen is het *gevoel*: hoe
gevoelig de raaf reageert en hoe moeilijk het spel is, zie hieronder.

## 🎚️ Besturing afstellen

Alles in `config.json` onder `control`, met uitleg per regel:

| instelling | doet |
| --- | --- |
| `mode` | `flap`: elke sprong een wipje, harder is stijgen, zachter is zakken. `level`: hoe hoog je springt is hoe hoog de raaf hangt |
| `flap_px` | hoe hoog het wipje is. Telt mee voor botsingen, dus groter is moeilijker |
| `climb_px` | hoeveel de raaf stijgt na een sprong die twee keer zo hoog is als normaal (en zakt na half zo hoog). Hoger = gevoeliger |
| `climb_curve` | 1 = recht evenredig. Hoger = kleine afwijkingen tellen minder, bewust harder of zachter springen meer |
| `fall_ms` | hoe snel de raaf zakt als je stopt: eerst rustig, steeds iets sneller, in zoveel ms van het midden tot de grond |
| `response_ms` | hoe lang de raaf over een hoogteverandering doet. Korter is directer, maar schokkeriger |
| `warmup_jumps` | hoeveel sprongen hij meet bij een nieuwe speler |
| `same_player_ms` | binnen deze pauze na game over blijf je dezelfde speler |

Alleen voor `level`:

| instelling | doet |
| --- | --- |
| `height_range` | twee keer je normale sprong is de bovenkant. Lager = gevoeliger |
| `predict` | `true`: raaf reageert op het diepste punt. `false`: pas bij de landing, op de gemeten hoogte |
| `hop_px` | het wipje bij elke landing, zodat je ziet dat je sprong gezien is |
| `idle_after_ms`, `idle_sink` | na hoe lang zonder landing de raaf gaat zakken, en hoe snel |

## 🧪 Zonder trampoline

```bash
./start.sh --backend sim --windowed --debug
./start.sh --monitor --backend sim      # in de monitor: spatie, + en -
```

De simulatie is een springer op een doek dat zich als een veer gedraagt, met
ruis en af en toe een mislukte meting. Hij geeft precies dezelfde afstanden
als de echte sensor, dus alles erachter werkt zoals op de trampoline. Een
mens bouwt zijn spronghoogte op, dus na een pijltje gaat hij per sprong maar
halverwege naar de nieuwe hoogte. De tests draaien ook op deze simulatie.

## 🎛️ Verder tweaken

### Geluid

| `sound.style` | wat je hoort |
| --- | --- |
| `trampoline` | standaard: een dommig "boing" met naveren |
| `piep` | nette korte piepjes |

```bash
./start.sh --sound piep     # eenmalig de rustige variant
./start.sh --no-sound       # helemaal stil
```

### Moeilijkheid

| instelling | betekenis |
| --- | --- |
| `game.pipe_speed` | hoe snel de torens op je af komen |
| `game.pipe_gap` | hoe groot het gat is (groter = makkelijker) |
| `game.min_pipe_gap`, `game.gap_shrink_per_point` | hoe krap het wordt, en hoe snel |
| `game.max_gap_step` | hoeveel het gat mag verspringen ten opzichte van de vorige toren |
| `game.pipe_spacing` | afstand tussen de torens |
| `game.restart_delay_ms` | wachttijd na game over; wie doorspringt begint daarna vanzelf opnieuw |
| `display.theme` | uiterlijk: `ravenstein-dag`, `ravenstein` of `klassiek` |
| `display.fullscreen` | `false` om in een venster te spelen |

De standaard is getest met gesimuleerde spelers, 40 seconden per potje. Een
speler die vooruitkijkt en hooguit anderhalf keer zo hard of een derde
zachter springt, haalt bij `flap` bijna altijd de hele 40 seconden. Gewoon
doorspringen zonder te sturen haalt 0 of 1 punt. Dat is de bedoeling: je
sprong moet ertoe doen. `tests.py` bewaakt dat verschil.

`max_gap_step` staat op 130: een sprong telt pas als je landt, dus een gat
dat 200 px verspringt haal je met gemeten sprongen niet op tijd. Bij `level`
hoort 200: daar haalde gewoon doorspringen met 130 al zo'n 20 punten.

Kinderen erbij? `pipe_gap` naar 300 en `pipe_speed` naar 110 maakt het een
stuk vriendelijker, zonder dat sturen overbodig wordt.

## 🔁 Automatisch starten

`setup.sh` vraagt op de Pi of je een systemd service wilt. Achteraf alsnog:

```bash
bash setup.sh          # en antwoord j op de vraag over autostart
```

```bash
sudo systemctl start trampoline-game
sudo systemctl status trampoline-game
journalctl -u trampoline-game -f
```

De service tekent standaard rechtstreeks naar het scherm (`kmsdrm`, dus geen
desktop nodig). Draai je wel een desktop, zet in
`/etc/systemd/system/trampoline-game.service` de regel `SDL_VIDEODRIVER` om
naar `DISPLAY=:0`.

## 📁 Wat zit waar

| bestand | doet |
| --- | --- |
| `game.py` | start het spel |
| `monitor.py` | sensor live uitlezen |
| `config.json` | alle instellingen, met uitleg |
| `jump/sensors.py` | de afstandssensor en de gesimuleerde springer |
| `jump/bounce.py` | van afstanden naar landingen, diepste punten en sprongen |
| `jump/height.py` | van sprongen naar de hoogte van de raaf, en het voorspellen |
| `jump/flappy.py` | het spel zelf |
| `jump/theme.py` | de drie uiterlijken |
| `jump/sound.py` | de geluidjes, in code opgewekt |
| `volume.sh` | zet alle geluidsregelaars open en bewaart de stand |
| `tests.py` | tests voor meten, voorspellen, besturing en speelbaarheid |

Het meten en de besturing zitten los van de hardware, dus `python3 tests.py`
draait zonder Pi en zonder sensor.

## 🩹 Als het niet werkt

| probleem | oorzaak |
| --- | --- |
| `pygame ontbreekt` | `bash setup.sh` nog niet gedraaid |
| op een Mac zie je niets | fullscreen belandt op macOS op een eigen Space; daarom start hij daar automatisch in een venster. `F` voor fullscreen |
| geen beeld vanaf de console | `start.sh` zet zelf al `kmsdrm`; blijft het zwart, kijk dan naar de regel hieronder |
| `kmsdrm not available` | je draait de pygame uit pip, met een eigen SDL zonder kmsdrm. Op de Pi moet pygame uit apt komen: `sudo apt install python3-pygame` en daarna in de venv `pip uninstall -y pygame pygame-ce` |
| start zonder fout, juiste resolutie, toch zwart beeld | SDL viel terug op de software renderer, die niets in een GBM-buffer kan zetten. `SDL_RENDER_DRIVER=opengles2` en `SDL_FRAMEBUFFER_ACCELERATION=opengles2` erbij; `start.sh` en de service doen dat al |
| `kmsdrm` geeft permission denied | je user zit niet in de juiste groepen: `sudo usermod -aG video,render,input $USER`, daarna opnieuw inloggen |
| rode balk onderin het spel | de sensor werkt niet; de tekst zegt waarom, zie de tabel bij [Eerste test](#eerste-test). Het spel blijft het zelf opnieuw proberen |
| `gpiozero` niet gevonden | `sudo apt install python3-gpiozero python3-lgpio` |
| de sensor doet niets | `./start.sh --monitor`, en zie de tabel bij [Eerste test](#eerste-test) |
| sprongen worden gemist | toets `D`: loopt de balk wel voorbij de gele streep? Zo niet, dan `detection.min_bounce_cm` omlaag |
| raaf blijft zakken terwijl je gewoon springt | de eerste vijf sprongen zijn je "normaal", en daarna je laatste 15. Begon je heel hoog, dan loopt dat binnen een paar sprongen bij. Of laat de raaf neerstorten, wacht 5 seconden en begin opnieuw: dan meet hij je opnieuw |
| raaf reageert schokkerig | `control.response_ms` omhoog |
| raaf reageert te weinig of te veel op harder springen | `control.climb_px` omhoog of omlaag |
| raaf dwaalt af terwijl je gewoon doorspringt | `control.climb_curve` omhoog (bijvoorbeeld 2) |
| raaf schiet alle kanten op (bij `level`) | de voorspelling zit ernaast: kijk in de monitor, en zet `control.predict` op `false` |
| geen geluid na een reboot | `bash volume.sh`. De service doet dit voortaan zelf bij elke start |
| spel schokt | `display.fps` naar 30 |

Op de Pi installeert `setup.sh` pygame bewust uit apt in plaats van uit pip,
en controleert daarna of `kmsdrm` echt opent. De pip-wheel levert zijn eigen
SDL mee die alleen X11 en Wayland kent, en die faalt op een Lite-installatie
zonder desktop. Een controle met `SDL_VIDEODRIVER=dummy` slaagt in dat geval
gewoon, dus die zegt hier niets.

Op nieuwere Python-versies (3.14) is `pygame` kapot; `setup.sh` merkt dat en
stapt automatisch over op `pygame-ce`, dezelfde library maar dan onderhouden.
Installeer die twee nooit naast elkaar: ze delen dezelfde `pygame` map en dan
krijg je een half-om-half installatie. `setup.sh` ruimt daarom eerst allebei op.

Fullscreen is bedoeld voor de Pi. Op een Mac of Windows start het spel
automatisch in een venster; `--fullscreen` of de toets `F` forceert toch
fullscreen.
