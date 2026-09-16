"""Van sprongritme naar spelinstellingen.

Zowel monitor.py (met de hand kalibreren) als het spel zelf (dat zich bij elke
beurt op de speler instelt) rekenen hiermee, vandaar dat het los staat.
"""

# Verhoudingen ten opzichte van flap_speed.
#
# MAX_FALL staat bewust *lager* dan de vleugelslag. Zet je hem hoger, dan valt
# de vogel bij een overgeslagen sprong in een keer bijna het hele scherm door
# en valt er niets te sturen: je zweeft tegen het plafond of je ligt op de
# grond, en niets ertussenin. Met 0.6 wordt zakken een glijvlucht, en is het
# spel wat het hoort te zijn: doorbouncen om te klimmen, even ophouden om te
# dalen.
MAX_FALL = 0.60
FLAP_MIN = 0.80
FLAP_MAX = 1.23


def tempo_settings(cycle_seconds, amplitude=97.0):
    """Reken een sprongritme om naar de instellingen van het spel.

    Het vogeltje maakt precies een boogje per sprong op de trampoline:
      rondje  = 2 * flap_speed / gravity
      hoogte  = flap_speed^2 / (2 * gravity)
    Bij een vaste booghoogte volgt daar een gravity en flap_speed uit.

    De snelheidsgrenzen schalen mee. Blijven die staan terwijl flap_speed
    verandert, dan klopt de verhouding tussen stijgen en dalen niet meer.
    """
    cycle = max(0.4, min(3.0, float(cycle_seconds)))
    gravity = 8.0 * amplitude / (cycle * cycle)
    flap = gravity * cycle / 2.0
    return {
        "game.gravity": int(round(gravity)),
        "game.flap_speed": int(round(flap)),
        "game.max_fall_speed": int(round(flap * MAX_FALL)),
        "game.flap_speed_min": int(round(flap * FLAP_MIN)),
        "game.flap_speed_max": int(round(flap * FLAP_MAX)),
    }


def neutral_cycle(gravity, flap_speed, max_fall):
    """Bij welk sprongritme blijft de vogel precies op hoogte?

    Zonder valgrens is dat gewoon 2 * flap_speed / gravity. Maar zodra
    max_fall onder flap_speed ligt - en dat is met opzet zo - valt de vogel
    trager dan hij stijgt, en verschuift het neutrale ritme naar achteren.
    Dit is het getal dat je in de meter (toets D) naast je eigen ritme ziet.
    """
    gravity = float(gravity)
    flap_speed = float(flap_speed)
    max_fall = float(max_fall)
    if gravity <= 0 or flap_speed <= 0:
        return 0.0
    if max_fall >= flap_speed:
        return 2.0 * flap_speed / gravity

    rise_t = flap_speed / gravity
    rise_h = flap_speed * flap_speed / (2.0 * gravity)
    accel_t = max_fall / gravity
    accel_h = max_fall * max_fall / (2.0 * gravity)
    return rise_t + accel_t + (rise_h - accel_h) / max_fall


# Waar leg je het neutrale punt van een gemeten speler?
#
# Niet op zijn eigen ritme. Op een trampoline is je tempo geen vrije keuze: het
# volgt uit de veerconstante van het doek, je gewicht en je spronghoogte. Lager
# en dus sneller stuiteren kan wel, maar het bereik is klein en het kost moeite;
# hoger en trager gaat vanzelf, en ophouden helemaal.
#
# Leg je het neutrale punt op het gemeten ritme, dan is doorbouncen "zweven" en
# is de enige weg omhoog precies de kant die een lichaam het slechtst kan. Leg
# je het een stuk trager, dan wordt doorbouncen stijgen, hoger springen hangen,
# en ophouden zakken - alle drie dingen die vanzelf gaan.
TEMPO_BIAS = 1.15


def player_cycle(intervals):
    """Het echte sprongritme uit een reeks gemeten tussentijden.

    Er zit rommel in twee richtingen. Een gemiste landing geeft een interval van
    twee of drie keer het echte ritme. En een landing is geen enkel moment maar
    twee - aankomen en gelanceerd worden - dus een diepe stuit kan een extra tik
    geven op de contacttijd, wat juist een veel te kort interval oplevert.

    Daarom in twee slagen: eerst een grove mediaan, dan alleen wat daar in de
    buurt ligt, dan de echte mediaan. Uitgaan van het kortste interval werkt
    niet, want dan wordt precies zo'n contacttijd-tik je ijkpunt.
    """
    bruikbaar = sorted(i for i in intervals if 0.20 <= i <= 3.0)
    if not bruikbaar:
        return None
    grof = bruikbaar[len(bruikbaar) // 2]
    dichtbij = [i for i in bruikbaar if 0.6 * grof <= i <= 1.4 * grof] or bruikbaar
    return dichtbij[len(dichtbij) // 2]


def settings_for_player(cycle_seconds, arc_height=97.0, bias=TEMPO_BIAS):
    """Spelinstellingen voor een speler met dit gemeten sprongritme."""
    return tempo_settings(float(cycle_seconds) * float(bias), arc_height)


def diagnose(intervals, ritme=None):
    """Wat is er mis met deze meting: te gevoelig, te ongevoelig, of niets?

    Het onderscheid dat je met het blote oog niet ziet, maar dat alles bepaalt:

    * Een SPOOK is een tik binnen een echte tel. Die herken je niet aan zijn
      eigen lengte maar aan wat erna komt: een spook hakt een tel doormidden,
      dus het interval erna is de rest van diezelfde tel en de twee tellen
      samen op tot een volle. Te gevoelig dus.
    * Een SNELLE SPRONG is ook kort, maar wordt gevolgd door een volle tel.
      Vlak na een pauze stuiter je klein en snel om weer op gang te komen, en
      dan haal je zomaar 0.71 keer je normale ritme. Dat is een echte landing
      en die mag je nooit wegfilteren.
    * Een GEMISTE LANDING is een interval dat bijna precies twee of drie keer
      het ritme is. Te ongevoelig dus.
    """
    iv = [float(i) for i in intervals if i is not None]
    ritme = ritme or player_cycle(iv)
    uitslag = {"ritme": ritme, "spoken": [], "snel": [], "gemist": 0,
               "pauzes": 0, "normaal": 0}
    if not ritme:
        return uitslag

    overslaan = False
    for n, i in enumerate(iv):
        if overslaan:
            overslaan = False
            continue
        volgende = iv[n + 1] if n + 1 < len(iv) else None
        if i < 0.8 * ritme:
            samen = volgende is not None and abs(i + volgende - ritme) < 0.15 * ritme
            if samen:
                uitslag["spoken"].append(i)
                overslaan = True      # de rest van die tel is geen aparte fout
            else:
                uitslag["snel"].append(i)
        elif i > 1.6 * ritme:
            veelvoud = round(i / ritme)
            if veelvoud >= 2 and abs(i - veelvoud * ritme) < 0.08 * veelvoud * ritme:
                uitslag["gemist"] += veelvoud - 1
            else:
                uitslag["pauzes"] += 1
        else:
            uitslag["normaal"] += 1
    return uitslag


def cooldown_advice(uitslag):
    """Welke cooldown_ratio scheidt de spoken van de echte sprongen?

    Geeft (ratio, uitleg). Ratio is None als er geen veilige waarde bestaat,
    en dan is het niet met tijd op te lossen maar met de potmeter.
    """
    ritme = uitslag.get("ritme")
    if not ritme:
        return None, "te weinig gemeten om iets te zeggen"
    spoken = uitslag["spoken"]
    echt = uitslag["snel"]
    if not spoken:
        return None, "geen spoken gezien, laat de cooldown staan"
    hoogste_spook = max(spoken) / ritme
    laagste_echt = (min(echt) / ritme) if echt else 0.95
    if hoogste_spook >= laagste_echt - 0.05:
        return None, ("spoken tot %.2f x het ritme en echte sprongen vanaf %.2f x: "
                      "die overlappen, dus geen enkele cooldown scheidt ze. "
                      "Potmetertje iets ongevoeliger." % (hoogste_spook, laagste_echt))
    return round((hoogste_spook + laagste_echt) / 2, 2), (
        "spoken tot %.2f x, echte sprongen vanaf %.2f x het ritme"
        % (hoogste_spook, laagste_echt))
