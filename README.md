# 🐦‍⬛ Flappy Raaf

Spring op de trampoline, de raaf op het scherm vliegt mee. Een piezo
sensor onder de trampoline hoort elke landing; elke landing is een
vleugelslag in een Flappy Bird-achtig spel.

Nu al te spelen met de **spatiebalk**. Morgen zet je `input.backend` op
`gpio` en werkt hetzelfde spel op de sensor.

## ⚡ Snel starten

```bash
cd trampoline-game
bash setup.sh          # eenmalig: venv + pygame
./start.sh             # spelen met de spatiebalk
```

In een venster met de sensormeter erbij:

```bash
./start.sh --windowed --debug
```

## 🎮 Het spel

Je vliegt tussen de pijpen door. Bij elke sprong op de trampoline gaat het
vogeltje omhoog, daarna zakt het weer.

**De truc**: je stuurt met je *ritme*, niet met losse knopjes.

| wat je doet | wat er gebeurt |
| --- | --- |
| kleine, snelle sprongen | je stijgt |
| hoge, trage sprongen | je zakt |
| je vaste ritme aanhouden | je blijft op hoogte |

Dat is ook precies waarom het spel zo is afgesteld: het vogeltje maakt per
trampolinesprong één boogje van ongeveer 100 pixels, en het gat tussen twee
pijpen verspringt nooit meer dan `max_gap_step` pixels. Anders zou je het
simpelweg niet kunnen halen — je kunt nu eenmaal niet sneller dan je bounce.

Getest met een gesimuleerde speler: sturen met je ritme haalt zo'n 15 punten,
klakkeloos doorbouncen strandt op 1.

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
| spatie | springen (blijft altijd werken, ook met sensor) |
| `D` | debug overlay met de live sensorbalk |
| `F` | fullscreen aan/uit |
| ↑ ↓ | drempel bijstellen (alleen bij de analoge adc-backend) |
| `S` | huidige drempel opslaan in `config.json` |
| `Esc` / `Q` | stoppen |

## 🔌 Morgen: de sensor aansluiten

### De module: tap/schok piëzo met DO, AO en potmeter

Deze module heeft alles wat je nodig hebt: een digitale uitgang (DO, TTL hoog
bij trilling, met LED), een analoge uitgang (AO, spanning naar gelang de
kracht) en een potmetertje voor de gevoeligheid.

> ⚠️ **De module draait op 5V, de GPIO van een Pi op 3,3V.** Sluit DO nooit
> rechtstreeks op een GPIO-pin aan terwijl de module op 5V hangt: 5V op een
> GPIO sloopt je Pi.

Twee manieren om dat op te lossen:

**1. Voed de module op 3V3** (het makkelijkst, begin hier). De comparator
werkt prima op 3,3V; DO komt dan ook niet hoger dan 3,3V. Je levert wat
gevoeligheid in, maar een trampolinelanding is een flinke klap, dus dat maakt
niet uit.

| module | Raspberry Pi |
| --- | --- |
| VCC | **3V3** (pin 1) |
| GND | GND (pin 6) |
| DO | GPIO17 (pin 11) |

**2. Of op 5V, met een spanningsdeler op DO.** Twee weerstanden brengen 5V
terug naar 3,3V:

```
DO ──[ 10k ]──┬── GPIO17
              │
            [ 20k ]
              │
             GND
```

Hetzelfde geldt voor AO als je die later op een MCP3008 aansluit.

Optioneel, maar goedkope verzekering: zet een weerstand tussen DO en GPIO17.
Alles tussen 220Ω en 1kΩ voldoet - een ingang trekt toch geen stroom, dus de
waarde maakt niet uit. In normaal bedrijf doet hij niets, maar hij begrenst de
stroom als de pin ooit per ongeluk als *uitgang* wordt ingesteld terwijl de
module HOOG stuurt. Deze module heeft een stevige uitgangstrap (tot 1A), dus
dat gevecht zou een GPIO-pin kunnen kosten.

Heb je geen weerstand: gewoon aansluiten op 3V3 kan prima. Belangrijker is dat
je **de Pi uitzet tijdens het bedraden** en 3V3 (pin 1) niet verwart met 5V
(pin 2 of 4) - daar gaan Pi's echt aan dood, en daar helpt geen weerstand
tegen.

**Het potmetertje**: de module is zo gevoelig dat hij op blazen reageert. Voor
een trampoline draai je hem dus juist een heel eind *ongevoeliger*, tot je
precies één tik per landing ziet. De LED op het printje knippert mee, dus je
kunt afstellen zonder naar het scherm te kijken.

Omdat er ook een AO op zit, kun je later *hoe hard* je springt meten — zie
[Harder springen = hoger vliegen](#-harder-springen--hoger-vliegen).

### Aanzetten

Zet in `config.json`:

```json
"input": { "backend": "gpio" }
```

Of eenmalig proberen zonder de config aan te passen:

```bash
./start.sh --backend gpio
```

### Eerste test (voor je hem op de trampoline plakt)

```bash
./start.sh --monitor --backend gpio
```

Tik met je vinger op het piëzo-schijfje. Je hoort te zien:

- `pin laag` in rust, en `[TIK]` bij elke tik → bedrading klopt
- altijd `pin HOOG` of altijd `laag`, nooit een tik → controleer de bedrading,
  of zet `input.gpio.pull` op `up` en `active_high` op `false`
- veel te veel tikken → potmetertje ongevoeliger draaien (de LED op de module
  knippert mee)

### Op de trampoline

- Plak de piezo op het **frame** of op de rand van het springdoek, niet in
  het midden waar iemand op staat.
- Dubbelzijdig tape of een tie-wrap is genoeg; de piezo hoort de klap door
  het materiaal heen.
- Zet de kabel vast (trekontlasting), anders trekt hij bij de eerste
  enthousiaste sprong los.
- Buiten? Houd het printje droog.

### Afstellen

```bash
./start.sh --monitor      # zie live of elke sprong precies één tik geeft
./start.sh --calibrate    # meet 20s mee en zegt welke kant je moet draaien
```

`--calibrate` geeft een oordeel, geen ruwe getallen om zelf te duiden. Het
onderscheid dat het maakt is er een dat je met het blote oog niet ziet:

| wat het ziet | wat het betekent |
| --- | --- |
| **spooktik** | een tik *binnen* een tel: samen met het volgende interval is het één volle tel. Te gevoelig |
| **snelle sprong** | ook kort, maar er volgt een volle tel. Dit is een echte landing - klein springen is snel springen, en vlak na een pauze haal je zo 0,71 keer je normale ritme |
| **gat in het ritme** | bijna precies twee of drie keer het ritme: een gemiste landing, of je stond even stil |

Kort is dus niet automatisch fout. Filter je die snelle sprongen weg met een
te hoge `cooldown_ratio`, dan kan een speler na een pauze niet meer op gang
komen. Verander je de bevestiging van de sensor, draai dan `--calibrate`
opnieuw: een andere plakmethode betekent een ander signaalniveau en dus een
andere stand van het potmetertje.

Wat je wilt zien: **één tik per sprong**.

Draai bij twijfel **te gevoelig**. De twee fouten zijn niet gelijkwaardig: een
gemiste landing is definitief weg, terwijl een dubbele tik door de cooldown
wordt opgevangen. Te ver ga je pas als hij tikt terwijl je in de lucht hangt -
die komen langs de cooldown en zetten de klok opnieuw, waarna je echte landing
alsnog sneuvelt.

Je meetlat is `sprongen/min` in de meter (toets `D`): dat hoort 60 gedeeld door
je sprongritme te zijn, dus rond de 107 bij een bounce van 0,56s.

| wat je ziet | wat je doet |
| --- | --- |
| sprongen worden gemist | potmetertje gevoeliger draaien |
| tikken terwijl je in de lucht hangt | potmetertje ongevoeliger draaien |
| blijft dubbeltellen | `detection.cooldown_ms` omhoog (bijv. 350) |
| snelle kleine sprongen tellen niet | `detection.cooldown_ms` omlaag (bijv. 150) |
| tikken zonder dat er iemand springt | sensor steviger vastzetten, potmeter terug |

### Iedereen zijn eigen ritme

Het neutrale ritme - waarbij je precies op hoogte blijft - ligt vast in
`gravity` en `flap_speed`. Het ritme van een speler niet: een kind bouncet
rond 0,5s, een volwassene rond 0,6 a 0,7s, en wie dieper in het doek zakt komt
op 1,0s of trager. Stel je vast af, dan heeft een groot deel van je publiek
geen enkele controle: die zweeft tegen het plafond of ligt meteen beneden.

Daarom meet het spel bij **elke beurt** de eerste sprongen en stemt zichzelf
daarop af. Je ziet dan "even je ritme meten" met bolletjes die vollopen; in die
fase zijn er geen pijpen en ga je niet dood. Daarna staat de afstelling vast
voor die beurt, zodat het spel niet onder je vandaan beweegt.

| in `config.json` | doet |
| --- | --- |
| `game.arc_height` | hoeveel px de vogel per sprong stijgt. De "hoe hard merk ik mijn sprong"-knop: hoger speelt directer, je ritme blijft gelijk |
| `game.tempo_bias` | hoeveel trager het neutrale punt ligt dan je gemeten ritme (zie hieronder) |
| `detection.cooldown_ratio` | de cooldown als deel van het gemeten ritme, in plaats van een vast aantal ms |
| `game.auto_tempo` | uit te zetten als je op een vaste afstelling wilt spelen |
| `game.warmup_jumps` | hoeveel sprongen hij meet (standaard 6) |
| `game.warmup_timeout_ms` | springt er niemand, dan begint hij toch |

**Waarom het neutrale punt niet op je eigen ritme ligt.** Op een trampoline
kies je je tempo niet vrij: dat volgt uit de veerconstante van het doek, je
gewicht en je spronghoogte. Hoger en dus trager springen gaat vanzelf, en
ophouden helemaal. Lager en sneller stuiteren kan wel, maar het bereik is klein
en het kost moeite.

Leg je het neutrale punt precies op het gemeten ritme, dan is doorbouncen
"zweven" en is de enige weg omhoog exact de kant die een lichaam het slechtst
kan. Met `tempo_bias` op 1.25 ligt neutraal een stuk trager, en verschuift het
hele bereik naar wat je wel kunt:

| wat je doet | bias 1.0 | bias 1.15 |
| --- | --- | --- |
| gewoon doorbouncen | +11 px | +42 px |
| wat hoger springen | -43 px | -5 px |
| hoog en traag | -106 px | -59 px |
| even ophouden | -218 px | -157 px |

Een gemiste landing levert een interval op van twee of drie keer je echte
ritme. `player_cycle()` gooit die eruit door van het kortste interval uit te
gaan, zodat één gemiste sprong tijdens het meten je afstelling niet vertraagt.

Met de toetsenbord-backend staat dit altijd uit; daar heb je geen eigen ritme.
Wil je met de hand afstellen, dan doet `./start.sh --tempo` hetzelfde maar dan
eenmalig en opgeslagen in `config.json`.

**Waarom een cooldown?** Niet om jou af te remmen, maar omdat een piezo naast
de klap ook het *natrillen* van het frame hoort. Zonder cooldown telt een
landing drie of vier keer. De standaard van 250 ms ligt ruim onder het
snelste ritme dat je op een trampoline haalt (ongeveer 400 ms), dus je merkt
er niets van. Alleen bij hele snelle kleine sprongetjes kan hij in de weg
zitten; zet hem dan lager. `--calibrate` meet de kortste tussentijd die hij
ziet en stelt zelf een waarde voor.

`--calibrate` meet ook je **sprongritme** en biedt aan het speltempo daarop
af te stemmen. Dat is de belangrijkste knop van dit hele project: het spel
moet passen bij hoe snel jouw trampoline bouncet.

Handmatig kan ook:

```bash
./start.sh --tempo 1.2    # jij springt ongeveer 1 keer per 1,2 seconde
```

Of zelf invullen in `config.json`:

| jouw ritme | `gravity` | `flap_speed` |
| --- | --- | --- |
| 0,9 s | 950 | 430 |
| 1,1 s | 650 | 355 |
| 1,3 s | 460 | 300 |
| 1,5 s | 350 | 260 |

### Geluid

| `sound.style` | wat je hoort |
| --- | --- |
| `trampoline` | standaard: een dommig "boing" met naveren |
| `piep` | nette korte piepjes |

```bash
./start.sh --sound piep     # eenmalig de rustige variant
./start.sh --no-sound       # helemaal stil
```

### Hoe krap is een gat eigenlijk?

Niet `pipe_gap`. Je boogje (`arc_height`) en de vogel zelf (48 px) zitten *in*
dat gat; wat overblijft is de ruimte waarin je ernaast mag zitten, en alleen
dat getal bepaalt of een gat te halen is. Bij een gat van 200 en een boog van
140 blijft er 12 px over - dat is geen moeilijk gat maar een onmogelijk gat.

Daarom staat `game.min_playroom` (90 px) erin: het spel rekt `pipe_gap` en
`min_pipe_gap` zo nodig zelf op om die ruimte te garanderen. Zet je
`arc_height` hoger, dan groeien de gaten vanzelf mee, en zie je bij het starten
een regel dat hij ze heeft opgerekt.

| boog | startgat | ruimte | krapste gat | ruimte |
| --- | --- | --- | --- | --- |
| 97 | 300 | ±77 px | 240 | ±47 px |
| 140 | 338 | ±75 px | 278 | ±45 px |

Is het spel te moeilijk, draai dan aan `min_playroom` (meer ruimte overal),
`gap_shrink_per_point` (langzamer krap worden) of `pipe_speed` (meer stuiten om
te corrigeren) - niet aan `pipe_gap` zelf.

## 🎚️ Verder tweaken

Alles zit in `config.json`, met uitleg per regel. De handigste:

| instelling | betekenis |
| --- | --- |
| `game.pipe_speed` | hoe snel de pijpen op je af komen |
| `game.pipe_gap` | hoe groot het gat is (groter = makkelijker) |
| `game.max_gap_step` | hoeveel het gat mag verspringen; verlaag dit als het te lastig blijft |
| `game.pipe_spacing` | afstand tussen de pijpen |
| `game.restart_delay_ms` | wachttijd na game over, zodat natrillen niet meteen herstart |
| `display.theme` | uiterlijk: `ravenstein-dag`, `ravenstein` of `klassiek` |
| `sound.style` | `trampoline` of `piep` |
| `display.fullscreen` | `false` om in een venster te spelen |

Kinderen erbij? `pipe_gap` naar 340 en `pipe_speed` naar 110 maakt het een
stuk vriendelijker.

## 💪 Harder springen = hoger vliegen

Dat zit er al in, maar of het kan hangt af van je module:

| uitgang | wat de Pi ziet | kracht mogelijk? |
| --- | --- | --- |
| DO op een GPIO-pin | alleen "tik ja/nee" | nee, elke sprong is even sterk |
| AO via een MCP3008 | de hoogte van de trilling | ja |

Jouw module heeft allebei, dus dit kan er later bij zonder iets te vervangen.

De detectie meet na elke tik nog 25 ms door om de **piekhoogte** te pakken
(`detection.peak_window_ms`) en rekent die om naar een kracht van 0 tot 1.
Zet je `game.use_strength` op `true`, dan bepaalt die kracht hoe hard het
vogeltje omhoog schiet, tussen `flap_speed_min` en `flap_speed_max`.

```json
"input":      { "backend": "adc" },
"detection":  { "strength_max": 0.5 },
"game":       { "use_strength": true, "flap_speed_min": 280, "flap_speed_max": 430 }
```

`strength_max` is het signaalniveau dat als "maximaal hard" telt;
`./start.sh --calibrate` vult dat zelf in op basis van je zwaarste sprong.
Op de DO-uitgang blijft de kracht altijd 1.0, dus daar doet `use_strength`
niets.

> ⚠️ **Zet dit niet zomaar aan.** Je stuurt het spel met je *ritme*: klein en
> snel bouncen laat je stijgen, hoog en traag laat je zakken. Maar hoger
> bouncen betekent ook harder landen, dus die twee heffen elkaar grotendeels
> op. Met de standaardwaarden krimpt je stuurbereik van ongeveer
> 123 px/s stijgen en 105 px/s zakken naar 53 en 25 - precies de knop
> waarmee je speelt draai je dus dicht.
>
> Wil je het effect toch, houd `flap_speed_min` en `flap_speed_max` dan dicht
> bij `flap_speed` (bijvoorbeeld 320 en 400 rond een basis van 350). Dan voel
> je "harder = iets hoger" zonder je sturing te verliezen.

Bedenk ook dat een piezo niet echt meet hoe hard je sprong, maar hoe hard de
klap op díe plek aankomt: waar iemand op het doek landt en hoeveel hij weegt
tellen net zo hard mee.

### Analoog aansluiten

De Pi kan geen analoge spanning lezen, dus daar hoort een MCP3008 tussen.

| MCP3008 | Raspberry Pi |
| --- | --- |
| VDD + VREF | 3V3 (pin 1) |
| AGND + DGND | GND (pin 6) |
| CLK | GPIO11 / SCLK (pin 23) |
| DOUT | GPIO9 / MISO (pin 21) |
| DIN | GPIO10 / MOSI (pin 19) |
| CS | GPIO8 / CE0 (pin 24) |
| CH0 | AO van de module |

SPI aanzetten en de backend omzetten:

```bash
sudo raspi-config nonint do_spi 0 && sudo reboot
```

Daarna `./start.sh --calibrate` om de drempel en `strength_max` te laten meten.

> ⚠️ Gebruik je een **kale piezo schijf** in plaats van een module? Die kan
> bij een klap tientallen volten opwekken. Zet dan een weerstand van 1 MΩ
> parallel over de piezo en klem het signaal af met twee diodes (naar 3V3 en
> naar GND) voor je hem op de ADC aansluit. Rechtstreeks aansluiten sloopt je
> ADC of je Pi.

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
| `monitor.py` | sensor uitlezen, kalibreren, tempo afstemmen |
| `config.json` | alle instellingen, met uitleg |
| `jump/sensors.py` | de drie invoerbronnen: toetsenbord, gpio, adc |
| `jump/detector.py` | van sensorsignaal naar "dit was een sprong" |
| `jump/flappy.py` | het spel zelf |
| `volume.sh` | zet alle geluidsregelaars open en bewaart de stand |
| `jump/tempo.py` | van sprongritme naar gravity en flap_speed |
| `jump/theme.py` | de drie uiterlijken |
| `jump/sound.py` | de geluidjes, in code opgewekt |
| `tests.py` | tests voor detectie, config en speelbaarheid |

De detectie zit los van het spel en los van de hardware, dus `python3
tests.py` draait zonder Pi en zonder sensor.

## 🩹 Als het niet werkt

| probleem | oorzaak |
| --- | --- |
| `pygame ontbreekt` | `bash setup.sh` nog niet gedraaid |
| op een Mac zie je niets | fullscreen belandt op macOS op een eigen Space; daarom start hij daar automatisch in een venster. `F` voor fullscreen |
| geen beeld vanaf de console | `start.sh` zet zelf al `kmsdrm`; blijft het zwart, kijk dan naar de regel hieronder |
| `kmsdrm not available` | je draait de pygame uit pip, met een eigen SDL zonder kmsdrm. Op de Pi moet pygame uit apt komen: `sudo apt install python3-pygame` en daarna in de venv `pip uninstall -y pygame pygame-ce` |
| start zonder fout, juiste resolutie, toch zwart beeld | SDL viel terug op de software renderer, die niets in een GBM-buffer kan zetten. `SDL_RENDER_DRIVER=opengles2` en `SDL_FRAMEBUFFER_ACCELERATION=opengles2` erbij; `start.sh` en de service doen dat al |
| `kmsdrm` geeft permission denied | je user zit niet in de juiste groepen: `sudo usermod -aG video,render,input $USER`, daarna opnieuw inloggen |
| backend valt terug op toetsenbord | melding in de terminal zegt waarom (library of pin) |
| `gpiozero` niet gevonden | `sudo apt install python3-gpiozero python3-lgpio` |
| sommige sprongen worden gemist | toets `D` en kijk naar `geblokkeerd`. Blijft die op 0, dan zag de sensor ze nooit: potmetertje gevoeliger. Loopt hij op, dan gooit de cooldown ze weg: `detection.cooldown_ratio` omlaag |
| sensor doet niets | `./start.sh --monitor` en tik met je vinger op de piezo; de regel toont ook de ruwe pinstand |
| pin blijft HOOG staan | module hangt waarschijnlijk op 5V; zet hem op 3V3 of gebruik de spanningsdeler |
| vogel plakt tegen het plafond | je bouncet sneller dan het neutrale ritme. Toets `D` toont je eigen ritme naast het neutrale |
| alles of niets: zweven of meteen vallen | `max_fall_speed` staat te hoog. Hij hoort onder `flap_speed` te liggen (ongeveer 0,6 keer) |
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
