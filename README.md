# 🐦‍⬛ Flappy Raaf

Spring op de trampoline, de raaf op het scherm vliegt mee. Een
afstandssensor op de grond onder het doek meet hoe diep je het doek indrukt en
hoe lang je in de lucht hangt. **Elke sprong geeft de raaf een wipje: harder
springen is stijgen, zachter springen is zakken.**

Geen trampoline bij de hand? Er zit een gesimuleerde springer in die je met
de spatiebalk en de pijltjes bestuurt.

![Flappy Raaf: de raaf vliegt tussen de vestingtorens door langs Ravenstein, links het sprongmetertje](docs/spelen.png)

## ⚡ Snel starten

```bash
bash setup.sh                                  # eenmalig: venv + pygame
./start.sh --backend sim --windowed --debug    # zonder trampoline: spatie en pijltjes
./start.sh                                     # met de sensor onder het doek
```

## 🎮 Het spel

Je vliegt tussen de torens door. Elke sprong is een wipje van de raaf: hij
gaat omhoog als jij omhoog gaat en zakt als jij valt. Je stuurt met hoe hoog
je springt:

| wat je doet | wat de raaf doet |
| --- | --- |
| gewoon springen | blijft op hoogte, en wipt mee |
| hoger springen | stijgt, per sprong een stuk |
| lager springen | zakt, per sprong een stuk |
| stoppen | zakt rustig, steeds iets sneller, tot de grond |

**Iedereen zijn eigen normaal.** Een kind springt misschien 7 cm, een
volwassene 11 (op de mini-trampoline). Daarom meet het spel bij een nieuwe
speler eerst je sprong ("even je sprong meten"): minstens vijf sprongen, tot
de laatste drie dicht bij elkaar liggen, want wie begint bouwt nog op. In die
fase zijn er geen torens en ga je niet dood. Daarna is je normale sprong de
mediaan van je laatste 15 sprongen: een paar keer harder of zachter om te
sturen verschuift die niet, maar wie moe wordt en langzaam lager gaat
springen zakt niet eindeloos door.

Tot 20% hoger of lager dan normaal telt als normaal (`steady_pct`): je sprong
varieert uit zichzelf al zo'n 12%, en daar hoort de raaf niet van weg te
dwalen. Daarbuiten stijgt of zakt hij, naar verhouding, dus voor een kind voelt
het net zo als voor een volwassene:

| | normaal | blijft op hoogte | raaf +100 px | raaf −80 px |
| --- | --- | --- | --- | --- |
| kind | 7 cm | 6 tot 8 cm | 13 cm | 4 cm |
| volwassene | 11 cm | 9 tot 13 cm | 20 cm | 7 cm |

Hoe hoog een sprong precies was, weet het spel pas als je landt. Maar wie na
zijn normale vluchttijd nog in de lucht hangt, springt al hoger dan normaal,
en dat stuk krijgt de raaf meteen. Bij het landen komt de rest erbij, en in
0,15 s staat de raaf op zijn nieuwe hoogte: in de simulatie is hij na een
sprong van 1,7 keer normaal halverwege op het moment dat je landt. Het wipje
loopt gelijk met het diepste punt van het doek, dus de raaf is op zijn
hoogste punt als jij dat bent.

Stop je met springen, of blijf je na een landing staan, dan zakt de raaf:
eerst rustig, steeds iets sneller. Stoppen is dus ook een manier om te zakken.
Een halve seconde stilstaan kost zo'n 10 px, een hele seconde 60 px, en echt
stoppen brengt hem in ruim 2 s van het midden naar de grond. Met een sprong
vang je hem weer op, ook met de eerste sprong vanuit stilstaan: dat aanloopje
van een paar cm laat hem nooit verder zakken.

Een meetfout (een gemiste landing, of iemand die eraf stapt terwijl een ander
opstapt) lijkt een sprong van 70 à 80 cm. Alles boven drie keer je normale
sprong telt niet, en wat de raaf in de lucht al kreeg gaat terug.

**Na game over: op het doek blijven is dezelfde speler, eraf gaan betekent
dat je beurt voorbij is.**

| na game over | wat er gebeurt |
| --- | --- |
| je springt gewoon door | 3 s uitrusten, dan meteen verder, zonder meten |
| je blijft staan, leest je score, en springt weer | zelfde speler, meteen verder. Tot een halve minuut stilstaan; daarna denkt de sensor dat hij verschoven is en telt het doek als leeg |
| je stapt eraf (0,7 s leeg doek) | er staat "VOLGENDE SPELER: SPRING MAAR!"; wie dan springt, wordt gemeten |
| het doek blijft 8 s leeg | terug naar het beginscherm, waar de raaf de volgende lokt |

Een leeg doek meet de sensor betrouwbaar: iemand die erop staat drukt het een
paar cm in, de ruis is 0,3 cm. "Eraf" telt pas na 0,7 s leeg, of na
anderhalf keer je langste vlucht als die langer is, zodat een hoge sprong
nooit per ongeluk "eraf" wordt. Op het doek stappen en stilstaan telt niet
als springen: pas bij je eerste echte sprong begint het.

Vergist het spel zich, dan herstelt het zich vanzelf:

- Denkt het dat je eraf was terwijl je er stond, dan word je opnieuw gemeten.
- Ziet het een wissel niet (de volgende stapte al op terwijl de vorige er nog
  stond), dan zijn de eerste drie sprongen in de aanloop, voor de eerste
  toren, een controle. Liggen die meer dan 35% naast de onthouden normale
  sprong, dan neemt het spel ze over. In de simulatie werd zo 47 van 50 keer
  een gemiste wissel hersteld, en een doorspringende speler nooit ten onrechte.

Onder de score staat hoe hoog je laatste sprong was, en bij game over je
hoogste sprong.

### Het trucje

De sensor ziet het doek op en neer gaan, zo'n 30 keer per seconde.

**Hoe lang je los bent, zegt precies hoe hoog je sprong.** Omhoog en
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

**Waarom niet voorspellen uit hoe diep je het doek indrukt?** Dan zou de raaf
al op het diepste punt kunnen reageren, in plaats van als je landt. Een
eerdere versie deed dat, met het doek als veer. In de simulatie klopte het
op een paar procent, op onze mini-trampoline niet: daar ging het doek bij
normaal springen 13 à 16 cm diep en bij hard springen 16 à 17 cm. De extra
hoogte kwam uit de benen, niet uit het doek. Vier gelijke sprongen van 9 cm
werden voorspeld als 12, 13, 16 en 15 cm, en de raaf schoot mee op en neer.
Wat wel kan: de snelheid waarmee het doek je lanceert.

**Het voorschot.** Omdat de hoogte pas bij het landen vaststaat, ging de raaf
bij een harde sprong pas ~350 ms na je afzet omhoog, als jij alweer
neerkwam. Nu kijkt het spel al bij het loskomen naar je afzetsnelheid. Die
zit er op de mini-trampoline meestal 30% naast: te grof om op te sturen,
maar genoeg om een duidelijk hogere sprong te herkennen. Vanaf 1,3 keer je
normale afzetsnelheid gaat de raaf meteen een stuk omhoog, met het fluitje,
de sterretjes en de juichkreet; bij het landen wordt het precies. In een meting van 42
sprongen gebeurde dat bij 7 van de 12 hoge sprongen, en bij geen van de 16
gewone. In de simulatie is de raaf bij een duidelijk hoge sprong nu 50 ms na
het loskomen 20 px hoger, tegen 410 ms eerst.

Alleen omhoog: een voorschot omlaag gaf af en toe een dip bij een verkeerd
gemeten afzet, en een lage sprong landt toch al snel.

### Waarom niet meer op ritme

De eerste versie had een piezo-trilsensor. Die hoort alleen "tik", dus
stuurde je met je ritme: sneller springen was stijgen. Dat liep op drie
dingen stuk. Harder springen kon nooit hoger vliegen worden, want hoger
springen maakt je ritme vanzelf trager en liet je dus juist zakken. Het
frame trilt na, wat spooktikken gaf, cooldowns en een potmetertje. En het
neutrale ritme verschilt per speler. Een afstandssensor meet de hoogte
zelf, en dan is er niets meer om omheen te werken: nu telt de hoogte van je
sprong, niet hoe snel je springt. Op een trampoline is sneller springen ook
bijna altijd lager springen, want je ritme is vooral je tijd in de lucht. De
piezo-versie staat nog in de git-geschiedenis.

### Wat je ziet en hoort

Het spel ziet eruit als een oude arcadekast, maar dan lief en grappig: pixel
art, blokletters met een rode schaduw en chiptune. De raaf heeft karakter,
er zijn geen flitsen of harde klappen, en doodgaan is vooral om te lachen,
zodat het voor alle leeftijden leuk is. Alles wordt in code gemaakt, er zijn
geen plaatjes of geluidsbestanden.

| | |
| --- | --- |
| ![Beginscherm: de raaf zwaait en zegt IK WACHT...](docs/menu.png) | ![Je sprong meten: een hartje per sprong](docs/meten.png) |
| ![Na twintig punten gaat de zon onder en gaan de ramen aan](docs/avond.png) | ![Game over: de raaf zit duizelig op de kade en zegt AU!](docs/game-over.png) |

| moment | wat er gebeurt |
| --- | --- |
| niemand speelt | de raaf zwaait af en toe en zegt HOI!, SPRING MAAR! of KOM JE? |
| iemand stapt op | een vrolijk "tu-de-ding", en de muziek begint |
| je sprong meten | elke sprong een toon hoger en een hartje erbij, tot een akkoordje. Zijn de hartjes vol maar liggen je laatste sprongen nog niet dicht bij elkaar, dan staat er "nog een paar, steeds even hoog" |
| start | 3, 2, 1, GO! (de eerste toren is dan nog ver weg) |
| gewoon springen | een zacht "boing", en de raaf veert mee: eerst plat, dan lang |
| hoger springen | een fluitje omhoog |
| lager springen | een fluitje omlaag |
| veel hoger | een lang fluitje, sterretjes en een juichkreet: HOGER!, WOEHOE!, HOPPA!. Al bij het loskomen als het spel aan je afzet ziet dat hij duidelijk harder is, anders bij het landen (vanaf 1,6 keer je normale sprong) |
| door een gat | het muntje uit de speelhal en de raaf kijkt blij; elke tien punten een loopje en een compliment |
| op het nippertje | een zucht van opluchting en "OEF!" |
| geraakt | "bonk", "oh-oh" en een treurig trombonetje. Het beeld wiebelt even, een paar veertjes dwarrelen, en de raaf stuitert op de kade en blijft duizelig zitten, met sterretjes rond zijn kop. "OEPS!" zegt hij (of AU!, OEI!), en dan GAME OVER |
| nieuw record | "bonk" en dan een fanfare, en NIEUW RECORD! deint, in goud en rood om en om |
| beste van vandaag | ook de fanfare, en BESTE VAN VANDAAG!. Het record van ooit is voor de meeste bezoekers onhaalbaar, dit niet. Om middernacht begint de dag weer bij nul |

De raaf knippert af en toe met zijn ogen, ook tijdens het spelen.

**Het sprongmetertje** links, zoals de kop van Jut op de kermis, laat zien
hoe hoog je laatste sprong was ten opzichte van je normale sprong. In het
middenvak blijft de raaf op hoogte, in het groen erboven stijgt hij, in het
blauw eronder zakt hij. Het rode blokje schiet bij elke sprong naar jouw
hoogte, bij een duidelijk hardere afzet al bij het loskomen, en bij een
superprong gaat de bel. Zo leer je snel hoe hard je moet springen.

**Hoe verder je komt, hoe later het wordt.** Bij elk punt schuift de lucht
een stukje op: na 10 punten is het gouden middag, na 20 gaat de zon onder
achter het stadje, na 30 is het nacht met sterren, een maan en verlichte
ramen, na 40 ochtendrood en na 50 weer dag. 's Nachts krijgt de raaf een
randje maanlicht, anders zie je hem niet. Een goede beurt voelt zo als een
reis, en je ziet meteen hoe ver iemand kwam.

Het rood van de trampoline komt terug: de sjaal van de raaf, de vaantjes op
de torens, de randen van de panelen, de schaduw onder de grote teksten en de
hartjes.

### Ravenstein

Je vliegt langs de Maas. Aan de overkant staat Ravenstein, subtiel als
silhouet, met een dijk met populieren erachter en af en toe een
binnenvaartschip op het water:

| in beeld | wat het is |
| --- | --- |
| koepelkerk met kruis | de **Sint-Luciakerk** (1735), de enige barokke kerk in het noorden van het land, met koepelgewelf |
| poort tussen twee torentjes | de **Maaspoort**; daar werd van 1729 tot 1783 het winnende lot van de Ravensteinse loterij bekendgemaakt |
| molen op een wal | stellingmolen **De Nijverheid** (1857), met 30 meter de hoogste molen van Noord-Brabant, op de oude vestingwerken |
| huisje op een bolwerk | het **theehuisje** (1890) |
| breed pand met een torentje | het **raadhuis**, voorgevel uit 1739 |
| de obstakels | bakstenen vestingtorens met kantelen en een rood vaantje |
| de grond | de kade, met gras en kinderkopjes |

Eerdere uiterlijken (`ravenstein-dag`, `ravenstein`, `klassiek`) en
geluidsets (`trampoline`, `piep`) staan nog in de git-geschiedenis.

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
  de vluchttijd (en dus je spronghoogte) klopt nog precies.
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
  sprong 4     12 cm hoog   vlucht 0.31s   afzet 15.1 cm diep   afzet 162 cm/s ->  12 cm
  sprong 5     13 cm hoog   vlucht 0.32s   afzet 15.1 cm diep   afzet 166 cm/s ->  13 cm
```

Achteraan staat hoe snel het doek vlak voor het loskomen omhoog kwam, en welke
hoogte dat voorspelt (`afzet 203 cm/s -> 21 cm`). Met die snelheid ga je de
lucht in; het spel gebruikt hem voor [het voorschot](#het-trucje) bij een
duidelijk hogere sprong. Zit de voorspelling op jouw trampoline er veel
verder naast dan 30%, dan kan de raaf af en toe even omhoog en weer terug
gaan; zeg het dan, dan stellen we de grens bij.

Stop je met Ctrl-C, dan krijg je een samenvatting: hoe hoog je meestal sprong
en hoeveel de voorspelling uit de afzetsnelheid ernaast zat.

| wat je ziet | wat het is |
| --- | --- |
| wat je ziet | wat het is |
| --- | --- |
| `sensor start niet: ... busy` | het spel draait nog: `sudo systemctl stop trampoline-game` |
| `sensor start niet: ...` iets anders | gpiozero of lgpio ontbreekt: `bash setup.sh` |
| `de sensor ziet het doek niet` | geen echo: TRIG en ECHO verwisseld, VCC niet op 5V, de spanningsdeler, of het doek hangt verder weg dan `max_distance_cm` |
| de afstand springt alle kanten op, ook zonder iemand | de bundel raakt iets anders: poot, veer, gras. Of de sensor ligt scheef |

Een springdoek is geweven. Een mesh-doek van een mini-trampoline kaatste in
de eerste test prima terug (27,4 cm, ±0,3 cm), maar de monitor is de plek
waar je dat zeker weet.

### Een andere trampoline

Daar hoef je niets voor te doen. Het spel stelt zelf bij:

| wat verschilt | hoe het spel zich aanpast |
| --- | --- |
| hoe hoog het doek hangt | de rust is het verste stuk van de laatste tien seconden: het doek kan wel ingedrukt worden, maar hangt nooit lang verder weg dan in rust. Verschuift de sensor, dan loopt het mee |
| hoe hard het doek natrilt | natrillen komt vlak na het loskomen en is veel ondieper dan de afzet. Dat is een verhouding, dus het klopt voor een stug mini-doek en voor een grote tuintrampoline |
| hoe stug het doek is, hoe zwaar je bent | de hoogte komt uit de vluchttijd, en die hangt daar niet van af |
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
| `steady_pct` | zoveel procent hoger of lager dan je normale sprong telt als normaal: de raaf blijft op hoogte. Lager = gevoeliger, maar onrustiger |
| `climb_px` | hoeveel de raaf stijgt of zakt voorbij die marge, per verdubbeling. Hoger = gevoeliger |
| `flap_px` | hoe hoog het wipje is. Telt mee voor botsingen, dus groter is moeilijker |
| `fall_ms` | hoe snel de raaf zakt als je stopt: eerst rustig, steeds iets sneller, in zoveel ms van het midden tot de grond |
| `response_ms` | hoe lang de raaf over een hoogteverandering doet. Korter is directer, maar schokkeriger |
| `warmup_jumps` | hoeveel sprongen hij minstens meet bij een nieuwe speler |

## 🧪 Zonder trampoline

```bash
./start.sh --backend sim --windowed --debug
./start.sh --monitor --backend sim      # in de monitor: spatie, + en -
```

De simulatie is een springer op een doek dat zich als een veer gedraagt, met
ruis en af en toe een mislukte meting. Hij geeft precies dezelfde afstanden
als de echte sensor, dus alles erachter werkt zoals op de trampoline. Een
mens bouwt zijn spronghoogte op, dus na een pijltje gaat hij per sprong maar
een deel van de weg naar de nieuwe hoogte, en geen twee sprongen zijn even
hoog. De speltests draaien op de mini-trampoline uit de meting: sensor 28 cm
onder het doek, normaal 11 cm springen met zo'n 12% spreiding per sprong, en
van normaal naar hard in een of twee sprongen.

## 🎛️ Verder tweaken

### Geluid

Chiptune, met zachte fluitjes voor elke soort sprong, muntjes, piepjes bij
het aftellen en een huppelend deuntje tijdens het spelen (zie
[Wat je ziet en hoort](#wat-je-ziet-en-hoort)).

| instelling | betekenis |
| --- | --- |
| `sound.music` | achtergrondmuziek tijdens het spelen; in het beginscherm is het stil |
| `sound.music_volume` | 0 tot 1, standaard 0.2: zachter dan de geluidjes, zodat je je sprongen blijft horen |

```bash
./start.sh --no-music       # wel geluidjes, geen muziek
./start.sh --no-sound       # helemaal stil
python3 -m jump.sound       # alle geluiden achter elkaar, en dan de muziek
```

Het uitrekenen van de geluiden en de muziek kost op een Pi een paar seconden.
Het resultaat komt in `~/.cache/flappy-raaf`, dus alleen de eerste start na
een wijziging in `jump/sound.py` duurt even; de muziek wordt dan op de
achtergrond gemaakt en valt in zodra hij klaar is.

### Moeilijkheid

| instelling | betekenis |
| --- | --- |
| `game.pipe_speed` | hoe snel de torens op je af komen |
| `game.pipe_gap` | hoe groot het gat is (groter = makkelijker) |
| `game.min_pipe_gap`, `game.gap_shrink_per_point` | hoe krap het wordt, en hoe snel |
| `game.max_gap_step` | hoeveel het gat mag verspringen ten opzichte van de vorige toren |
| `game.gap_margin` | hoe dicht een gat bij de boven- of onderkant mag komen |
| `game.pipe_spacing` | afstand tussen de torens |
| `game.restart_delay_ms` | wachttijd na game over; wie doorspringt begint daarna vanzelf opnieuw |
| `display.fullscreen` | `false` om in een venster te spelen |

De standaard is getest met gesimuleerde spelers op de mini-trampoline, 40
seconden per potje. Een speler die vooruitkijkt en hooguit anderhalf keer zo
hard of een derde zachter springt, haalt gemiddeld 8 van de 11 punten, vaak
de hele 40 seconden. Gewoon doorspringen zonder te sturen haalt 1 tot 4
punten. Dat is de bedoeling: je sprong moet ertoe doen. `tests.py` bewaakt dat
verschil.

`gap_margin` staat op 50: met 90 lagen de gaten zo dicht rond het midden dat
een raaf die netjes op hoogte blijft er zonder sturen doorheen kwam.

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
| `jump/bounce.py` | van afstanden naar landingen, afzetten, sprongen en stilstaan |
| `jump/flappy.py` | het spel zelf, met de effecten |
| `jump/arcade.py` | het uiterlijk: pixel art, Ravenstein en de tijd van de dag |
| `jump/theme.py` | kiest het uiterlijk (voor nu is er een) |
| `jump/pixelfont.py` | de blokletters |
| `jump/sound.py` | de geluidjes en de muziek, in code opgewekt |
| `volume.sh` | zet alle geluidsregelaars open en bewaart de stand |
| `docs/` | de schermafbeeldingen in deze README, gemaakt met de gesimuleerde springer |
| `tests.py` | tests voor meten, besturing en speelbaarheid |
| `highscore.json` | de beste score ooit en die van vandaag (niet in git) |
| `games.jsonl` | logboek: elk potje een regel met tijd, score, duur, sprongen, je normale en hoogste sprong en hoe vaak het voorschot aansloeg (niet in git) |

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
| raaf blijft zakken of stijgen terwijl je gewoon springt | je normaal is eerst wat je bij het meten sprong, en daarna je laatste 15 sprongen. Dat loopt binnen een paar sprongen bij. Of laat de raaf neerstorten, stap even van het doek en begin opnieuw: dan meet hij je opnieuw |
| raaf reageert schokkerig | `control.response_ms` omhoog |
| raaf reageert te weinig of te veel op harder springen | `control.climb_px` omhoog of omlaag |
| raaf dwaalt af terwijl je gewoon doorspringt | `control.steady_pct` omhoog (bijvoorbeeld 25) |
| raaf reageert pas bij flink harder springen | `control.steady_pct` omlaag (bijvoorbeeld 15) |
| geen geluid na een reboot | `bash volume.sh`. De service doet dit voortaan zelf bij elke start |
| muziek te hard of te zacht | `sound.music_volume`; of `sound.music` op `false` |
| menu hapert de eerste seconden na een update | de muziek wordt dan eenmalig uitgerekend; daarna staat hij in `~/.cache/flappy-raaf` |
| spel schokt | `display.fps` naar 30 |
| raaf voelt traag, ook al klopt alles | zet de tv in **spelmodus** (game mode): zonder kan een tv 50 à 100 ms achterlopen, meer dan de hele sensor bij elkaar |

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
