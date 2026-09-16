#!/usr/bin/env python3
"""Tests voor de sprongdetectie en de config. Heeft geen pygame of hardware nodig.

  python3 tests.py
"""

import types
import unittest

from jump.config import Config
from jump.detector import JumpDetector, Sample
from jump.tempo import neutral_cycle, tempo_settings

try:
    from jump import flappy
except ImportError:            # pygame niet geinstalleerd
    flappy = None


def stream(detector, values, start=0.0, step=0.001):
    """Voer een lijst waarden in als metingen van 1 kHz."""
    hits = []
    for index, value in enumerate(values):
        hits.extend(detector.feed([Sample(start + index * step, value)]))
    return hits


def quiet(count, value=0.5):
    return [value] * count


def spike(height, width=8, base=0.5):
    """Een piezo-piek: snel omhoog, dan uitdempen."""
    up = [base + height * (i + 1) / width for i in range(width)]
    down = [base + height * (0.7 ** i) for i in range(1, 40)]
    return up + down


class DetectorContinuousTest(unittest.TestCase):
    def detector(self, **kwargs):
        options = dict(threshold=0.1, release=0.04, cooldown_ms=250,
                       auto_baseline=True, baseline_alpha=0.01, strength_max=0.4)
        options.update(kwargs)
        return JumpDetector(**options)

    def test_rust_geeft_geen_sprongen(self):
        detector = self.detector()
        self.assertEqual(stream(detector, quiet(2000)), [])

    def test_ruis_onder_de_drempel_geeft_geen_sprongen(self):
        detector = self.detector()
        noise = [0.5 + (0.03 if i % 2 else -0.03) for i in range(2000)]
        self.assertEqual(stream(detector, noise), [])

    def test_een_piek_is_een_sprong(self):
        detector = self.detector()
        hits = stream(detector, quiet(200) + spike(0.3) + quiet(500))
        self.assertEqual(len(hits), 1)
        self.assertGreater(hits[0].level, 0.1)

    def test_natrillen_telt_niet_dubbel(self):
        """Vier pieken vlak achter elkaar binnen de cooldown = een sprong."""
        detector = self.detector()
        values = quiet(200)
        for _ in range(4):
            values += spike(0.3) + quiet(20)
        values += quiet(500)
        self.assertEqual(len(stream(detector, values)), 1)

    def test_twee_sprongen_na_de_cooldown(self):
        detector = self.detector()
        values = quiet(200) + spike(0.3) + quiet(400) + spike(0.3) + quiet(300)
        self.assertEqual(len(stream(detector, values)), 2)

    def test_negatieve_piek_telt_ook(self):
        """Een piezo slingert beide kanten op; een dal is net zo goed een tik."""
        detector = self.detector()
        values = quiet(200) + [0.5 - 0.3] * 8 + quiet(500)
        self.assertEqual(len(stream(detector, values)), 1)

    def test_kracht_schaalt_mee(self):
        zacht = stream(self.detector(), quiet(200) + spike(0.12) + quiet(500))
        hard = stream(self.detector(), quiet(200) + spike(0.45) + quiet(500))
        self.assertEqual((len(zacht), len(hard)), (1, 1))
        self.assertLess(zacht[0].strength, hard[0].strength)
        self.assertAlmostEqual(hard[0].strength, 1.0, places=5)

    def test_nullijn_loopt_mee_met_drift(self):
        """Langzaam wegdrijven van het rustniveau mag geen sprong opleveren."""
        detector = self.detector()
        drift = [0.5 + 0.3 * (i / 4000.0) for i in range(4000)]
        self.assertEqual(stream(detector, drift), [])

    def test_drempel_bijstellen_houdt_release_lager(self):
        detector = self.detector()
        detector.set_threshold(0.02)
        self.assertLess(detector.release, detector.threshold)


class PeakWindowTest(unittest.TestCase):
    def test_kracht_komt_van_de_piek_niet_van_de_flank(self):
        """Zonder piekvenster zou de kracht altijd net boven de drempel liggen."""
        detector = JumpDetector(threshold=0.1, release=0.04, strength_max=0.4,
                                peak_window_ms=25, baseline_alpha=0.01)
        hits = stream(detector, quiet(200) + spike(0.35) + quiet(300))
        self.assertEqual(len(hits), 1)
        self.assertAlmostEqual(hits[0].level, 0.35, places=2)

    def test_zonder_piekvenster_vuurt_hij_direct(self):
        detector = JumpDetector(threshold=0.1, release=0.04, strength_max=0.4,
                                peak_window_ms=0, baseline_alpha=0.01)
        hits = stream(detector, quiet(200) + spike(0.35) + quiet(300))
        self.assertEqual(len(hits), 1)
        self.assertLess(hits[0].level, 0.2)      # gepakt op de flank omhoog

    def test_piekvenster_verschuift_de_tijd_niet(self):
        """De sprong hoort op het moment van de tik te staan, niet 25ms later."""
        detector = JumpDetector(threshold=0.1, release=0.04, peak_window_ms=25,
                                baseline_alpha=0.01)
        hits = stream(detector, quiet(200) + spike(0.35) + quiet(300))
        self.assertLess(abs(hits[0].t - 0.201), 0.005)


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class PipeLayoutTest(unittest.TestCase):
    """Op een trampoline kun je je hoogte maar langzaam veranderen, dus het gat
    mag niet te ver verspringen tussen twee pijpen."""

    def gap_y(self, previous, max_step=130, gap=280):
        fake = types.SimpleNamespace(max_gap_step=max_step)
        return flappy.FlappyGame.random_gap_y(fake, gap, previous)

    def test_gat_verspringt_niet_te_ver(self):
        previous = 360.0
        for _ in range(200):
            nxt = self.gap_y(previous)
            self.assertLessEqual(abs(nxt - previous), 130.1)
            previous = nxt

    def test_gat_blijft_binnen_beeld(self):
        previous = 360.0
        for _ in range(200):
            previous = self.gap_y(previous)
            top = previous - 140
            bottom = previous + 140
            self.assertGreater(top, 0)
            self.assertLess(bottom, flappy.HEIGHT - flappy.GROUND_H)

    def test_zonder_limiet_mag_het_gat_overal_heen(self):
        # met een kleiner gat is de speelruimte groter, dus daar valt het op
        spread = [self.gap_y(360.0, max_step=0, gap=200) for _ in range(200)]
        self.assertGreater(max(spread) - min(spread), 200)

    def test_limiet_knijpt_die_spreiding_af(self):
        spread = [self.gap_y(360.0, max_step=60, gap=200) for _ in range(200)]
        self.assertLessEqual(max(spread) - min(spread), 120.1)


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class ThemeTest(unittest.TestCase):
    """Elk thema moet zijn plaatjes kunnen tekenen zonder scherm."""

    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        pygame.init()
        pygame.display.set_mode((32, 32))

    def test_alle_themas_tekenen(self):
        import pygame
        from jump.theme import THEMES, get_theme

        canvas = pygame.Surface((flappy.WIDTH, flappy.HEIGHT))
        for name in THEMES:
            theme = get_theme(name)
            self.assertIsNotNone(theme.make_background())
            frames = theme.make_bird_frames()
            self.assertEqual(len(frames), 3, name)
            theme.draw_far(canvas, 100.0)
            theme.draw_ground(canvas, 100.0)
            theme.draw_obstacle(canvas, flappy.Pipe(400, 360, 280))

    def test_onbekend_thema_valt_terug(self):
        from jump.theme import get_theme
        self.assertEqual(get_theme("bestaat-niet").name, get_theme("ravenstein-dag").name)

    def test_vleugelstanden_verschillen(self):
        from jump.theme import get_theme
        import pygame
        frames = get_theme("ravenstein-dag").make_bird_frames()
        data = [pygame.image.tostring(f, "RGBA") for f in frames]
        self.assertEqual(len(set(data)), 3, "de drie vleugelstanden zijn niet uniek")


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class FrameRateTest(unittest.TestCase):
    """Het spel moet op elke framerate hetzelfde spelen.

    Met een simpele "positie += snelheid * dt" is dat niet zo: de fout per stap
    is 0.5 * g * dt^2, dus bij 30 fps zakt het vogeltje per seconde meetbaar
    verder weg dan bij 60. Daarom loopt de natuurkunde in vaste stapjes.
    """

    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        import pygame
        pygame.init()
        pygame.display.set_mode((32, 32))

    def drift(self, fps, interval=1.08, cycli=6, start=360.0):
        """Hoeveel px per seconde zakt het vogeltje bij dit sprongritme?"""
        from jump.config import Config
        from jump.sensors import KeyboardSensor, make_detector

        config = Config.load()
        config.set("display.fullscreen", False, persist=False)
        config.set("sound.enabled", False, persist=False)
        sensor = KeyboardSensor()
        sensor.start()
        game = flappy.FlappyGame(config, sensor, make_detector(config, sensor))
        game.setup_display()
        game.reset()

        dt = 1.0 / fps
        clock, spaar, deltas = 1000.0, 0.0, []

        def stap():
            nonlocal clock, spaar
            clock += dt
            game.handle_sensor(dt)
            spaar += dt
            while spaar >= game.PHYSICS_DT:
                game.update(game.PHYSICS_DT)
                spaar -= game.PHYSICS_DT
            game.pipes = []

        for _ in range(cycli):
            sensor._push(1.0, t=clock)
            stap()
            game.bird_y = start
            verstreken = dt
            while verstreken < interval:
                stap()
                verstreken += dt
            deltas.append(game.bird_y - start)
        sensor.stop()
        return (sum(deltas[2:]) / len(deltas[2:])) / interval

    def test_zelfde_gedrag_op_30_en_60_fps(self):
        snel, langzaam = self.drift(60), self.drift(30)
        # het stuurbereik is ongeveer 90 px/s omhoog tot 140 omlaag, dus een
        # verschil van 20 px/s zou al voelbaar zijn
        self.assertLess(abs(snel - langzaam), 20.0,
                        "30 fps speelt anders dan 60 fps (%.1f vs %.1f px/s)"
                        % (snel, langzaam))

    def test_hoger_ritme_laat_je_stijgen(self):
        self.assertLess(self.drift(60, interval=0.80), self.drift(60, interval=1.35))


class TempoTest(unittest.TestCase):
    """Het spel moet af te stemmen zijn op het ritme van jouw trampoline."""

    def setUp(self):
        from jump.tempo import tempo_settings
        self.tempo_settings = tempo_settings

    def test_ritme_komt_terug_uit_de_instellingen(self):
        for cycle in (0.8, 1.0, 1.2, 1.5):
            s = self.tempo_settings(cycle)
            gravity, flap = s["game.gravity"], s["game.flap_speed"]
            self.assertAlmostEqual(2 * flap / gravity, cycle, places=2)

    def test_boog_blijft_even_hoog(self):
        for cycle in (0.8, 1.2, 1.5):
            s = self.tempo_settings(cycle)
            gravity, flap = s["game.gravity"], s["game.flap_speed"]
            self.assertAlmostEqual(flap ** 2 / (2 * gravity), 97, delta=2)

    def test_grenzen_schalen_mee_met_de_vleugelslag(self):
        from jump.tempo import FLAP_MAX, FLAP_MIN, MAX_FALL
        for cycle in (0.6, 1.0, 1.5):
            s = self.tempo_settings(cycle)
            flap = s["game.flap_speed"]
            self.assertAlmostEqual(s["game.max_fall_speed"] / flap, MAX_FALL, places=2)
            self.assertAlmostEqual(s["game.flap_speed_min"] / flap, FLAP_MIN, places=2)
            self.assertAlmostEqual(s["game.flap_speed_max"] / flap, FLAP_MAX, places=2)

    def test_zakken_blijft_bestuurbaar(self):
        """Een overgeslagen sprong mag je niet het halve scherm kosten.

        Dat was de reden om max_fall onder flap_speed te zetten: met een hoge
        valgrens is het spel alles of niets - je zweeft of je ligt beneden.
        """
        from jump.layout import GROUND_H, HEIGHT
        speelhoogte = HEIGHT - GROUND_H
        for cycle in (0.5, 0.61, 0.8, 1.0):
            s = self.tempo_settings(cycle)
            gravity = float(s["game.gravity"])
            flap = float(s["game.flap_speed"])
            top = float(s["game.max_fall_speed"])
            # een tel overslaan = twee keer het neutrale ritme geen vleugelslag
            duur = 2 * neutral_cycle(gravity, flap, top)
            vy, y = -flap, 0.0
            stap = 1.0 / 120.0
            verstreken = 0.0
            while verstreken < duur:
                vy = min(top, vy + gravity * stap)
                y += vy * stap
                verstreken += stap
            self.assertLess(y, speelhoogte / 2,
                            "bij %.2fs val je %.0fpx door" % (cycle, y))

    def test_onzin_wordt_afgekapt(self):
        self.assertEqual(self.tempo_settings(0.01), self.tempo_settings(0.4))
        self.assertEqual(self.tempo_settings(99), self.tempo_settings(3.0))


class DiagnoseTest(unittest.TestCase):
    """Kort betekent niet automatisch fout.

    Het verschil tussen een spooktik en een echte snelle sprong zit niet in de
    lengte van het interval zelf maar in wat erna komt: een spook hakt een tel
    doormidden, dus de twee intervallen tellen samen op tot een volle tel. Een
    echte snelle sprong wordt gevolgd door een volle tel. Zonder dat onderscheid
    filter je opstartsprongen weg en kan een speler na een pauze niet meer op
    gang komen.
    """

    def test_spook_wordt_herkend(self):
        from jump.tempo import diagnose
        # 0.20 + 0.36 = 0.56: samen een tel, dus de eerste is een spook
        u = diagnose([0.56, 0.20, 0.36, 0.57, 0.56])
        self.assertEqual(len(u["spoken"]), 1)
        self.assertEqual(len(u["snel"]), 0)

    def test_snelle_sprong_is_geen_spook(self):
        from jump.tempo import diagnose
        # 0.40 gevolgd door een volle tel: echte landing, niet wegfilteren
        u = diagnose([0.56, 0.40, 0.57, 0.56, 0.57])
        self.assertEqual(len(u["spoken"]), 0)
        self.assertEqual(len(u["snel"]), 1)

    def test_gemiste_landing_wordt_herkend(self):
        from jump.tempo import diagnose
        u = diagnose([0.56, 1.12, 0.57, 1.68, 0.56])
        self.assertEqual(u["gemist"], 3)

    def test_schone_meting_geeft_geen_klachten(self):
        from jump.tempo import diagnose
        u = diagnose([0.56, 0.57, 0.55, 0.58, 0.56, 0.57])
        self.assertEqual(len(u["spoken"]), 0)
        self.assertEqual(u["gemist"], 0)

    def test_geen_cooldown_advies_als_spoken_overlappen(self):
        """Overlappen spoken en echte sprongen, dan helpt geen enkele cooldown."""
        from jump.tempo import cooldown_advice, diagnose
        u = diagnose([0.56, 0.24, 0.32, 0.40, 0.57, 0.56])
        ratio, uitleg = cooldown_advice(u)
        u2 = diagnose([0.56, 0.57, 0.55, 0.58])
        self.assertIsNone(cooldown_advice(u2)[0])


class NeutralCycleTest(unittest.TestCase):
    """Het ritme waarop je op hoogte blijft moet kloppen met de natuurkunde."""

    def hoogteverschil(self, gravity, flap, top, duur):
        vy, y, t = -float(flap), 0.0, 0.0
        stap = 1.0 / 2000.0
        while t < duur:
            vy = min(top, vy + gravity * stap)
            y += vy * stap
            t += stap
        return y

    def test_op_het_neutrale_ritme_blijf_je_hangen(self):
        for cycle in (0.5, 0.61, 1.0, 1.5):
            s = tempo_settings(cycle)
            gravity = float(s["game.gravity"])
            flap = float(s["game.flap_speed"])
            top = float(s["game.max_fall_speed"])
            duur = neutral_cycle(gravity, flap, top)
            self.assertAlmostEqual(self.hoogteverschil(gravity, flap, top, duur),
                                   0.0, delta=3.0)

    def test_sneller_stijgt_en_trager_zakt(self):
        s = tempo_settings(0.61)
        gravity = float(s["game.gravity"])
        flap = float(s["game.flap_speed"])
        top = float(s["game.max_fall_speed"])
        duur = neutral_cycle(gravity, flap, top)
        self.assertLess(self.hoogteverschil(gravity, flap, top, duur * 0.85), -10)
        self.assertGreater(self.hoogteverschil(gravity, flap, top, duur * 1.15), 10)

    def test_zonder_valgrens_is_het_gewoon_de_boog(self):
        self.assertAlmostEqual(neutral_cycle(650, 350, 10000), 2 * 350 / 650.0, places=6)

class GapTest(unittest.TestCase):
    """Een gat moet te halen zijn, ook als de boog groter wordt.

    Je boogje en de vogel zitten *in* het gat. Wat overblijft is de ruimte waarin
    je ernaast mag zitten, en alleen dat bepaalt of een gat haalbaar is. Zonder
    deze koppeling maakte een grotere arc_height het spel stiekem onspeelbaar:
    bij een gat van 200 en een boog van 140 bleef er 12 px over.
    """

    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        import pygame
        pygame.init()
        pygame.display.set_mode((32, 32))

    def game(self, arc):
        from jump.sensors import KeyboardSensor, make_detector
        config = Config.load()
        config.set("display.fullscreen", False, persist=False)
        config.set("sound.enabled", False, persist=False)
        config.set("game.arc_height", arc, persist=False)
        sensor = KeyboardSensor()
        sensor.start()
        return flappy.FlappyGame(config, sensor, make_detector(config, sensor))

    def ruimte(self, spel, gap):
        return gap - 2 * flappy.BIRD_R - spel.arc_height

    def test_ook_het_krapste_gat_blijft_haalbaar(self):
        for arc in (97, 120, 140, 170):
            spel = self.game(arc)
            self.assertGreaterEqual(self.ruimte(spel, spel.min_gap), spel.min_playroom - 1,
                                    "boog %d: krapste gat is niet te halen" % arc)

    def test_grotere_boog_geeft_grotere_gaten(self):
        klein, groot = self.game(97), self.game(170)
        self.assertGreater(groot.base_gap, klein.base_gap)
        self.assertGreater(groot.min_gap, klein.min_gap)

    def test_het_startgat_is_ruimer_dan_het_krapste(self):
        spel = self.game(97)
        self.assertGreater(spel.base_gap, spel.min_gap)


class WarmupTest(unittest.TestCase):
    """Het spel stelt zich bij elke beurt in op wie er op de trampoline staat.

    Het neutrale ritme ligt vast in gravity en flap_speed, maar het ritme van
    een speler niet: kinderen bouncen rond 0.5s, volwassenen rond 0.6-0.7s, wie
    dieper in het doek zakt rond 1.0s. Zonder deze meting heeft een groot deel
    van je publiek geen enkele controle.
    """

    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        import pygame
        pygame.init()
        pygame.display.set_mode((32, 32))

    def game(self):
        from jump.sensors import KeyboardSensor, make_detector
        config = Config.load()
        config.set("display.fullscreen", False, persist=False)
        config.set("sound.enabled", False, persist=False)
        sensor = KeyboardSensor()
        sensor.start()
        spel = flappy.FlappyGame(config, sensor, make_detector(config, sensor))
        spel.setup_display()
        spel.auto_tempo = True      # staat uit voor het toetsenbord
        return spel

    def bounce(self, spel, interval, aantal):
        """Spring in een vast ritme, met een klok die we zelf vooruitzetten."""
        from unittest import mock
        klok = [1000.0]
        with mock.patch.object(flappy.time, "monotonic", lambda: klok[0]):
            for _ in range(aantal):
                spel.on_jump(1.0)
                verstreken = 0.0
                while verstreken < interval:
                    klok[0] += spel.PHYSICS_DT
                    spel.update(spel.PHYSICS_DT)
                    verstreken += spel.PHYSICS_DT

    def test_meet_het_ritme_en_stelt_daarop_af(self):
        spel = self.game()
        self.bounce(spel, 0.50, spel.warmup_jumps + 1)
        self.assertEqual(spel.state, "playing")
        self.assertAlmostEqual(spel.measured_cycle, 0.50, delta=0.03)
        # het neutrale punt ligt bewust trager dan de speler zelf bouncet
        self.assertAlmostEqual(2 * spel.flap_speed / spel.gravity,
                               0.50 * spel.tempo_bias, delta=0.03)

    def test_doorbouncen_laat_je_stijgen(self):
        """De kern van de afstelling.

        Op een trampoline is sneller springen moeilijk (het kan alleen door
        lager te stuiteren) en trager springen makkelijk. Ligt het neutrale punt
        op je eigen ritme, dan is doorbouncen zweven en moet je voor omhoog
        precies de kant op die je lichaam het slechtst kan. Dus moet doorgaan
        met je gemeten ritme je laten stijgen, en ophouden je laten zakken.
        """
        spel = self.game()
        spel.pipes = []
        self.bounce(spel, 0.56, spel.warmup_jumps + 1)
        self.assertEqual(spel.state, "playing")

        hoogte = spel.bird_y
        spel.pipes = []
        self.bounce(spel, 0.56, 6)
        self.assertLess(spel.bird_y, hoogte - 100, "doorbouncen laat je niet stijgen")

        spel.bird_y = 300.0
        spel.bird_vy = 0.0
        from unittest import mock
        klok = [5000.0]
        with mock.patch.object(flappy.time, "monotonic", lambda: klok[0]):
            for _ in range(int(1.2 / spel.PHYSICS_DT)):
                klok[0] += spel.PHYSICS_DT
                spel.pipes = []
                spel.update(spel.PHYSICS_DT)
                if spel.state != "playing":
                    break
        self.assertGreater(spel.bird_y, 340.0, "ophouden laat je niet zakken")

    def test_cooldown_schaalt_mee_met_de_speler(self):
        """Een vaste cooldown in ms kan niet kloppen voor iedereen.

        Bij een snelle bouncer gooit 400 ms echte sprongen weg, bij een trage
        glipt het natrillen er juist onderdoor. Uitgedrukt in het gemeten ritme
        klopt hij voor allebei.
        """
        snel = self.game()
        self.bounce(snel, 0.45, snel.warmup_jumps + 1)
        traag = self.game()
        self.bounce(traag, 1.10, traag.warmup_jumps + 1)

        self.assertLess(snel.detector.cooldown, 0.45)
        self.assertGreater(traag.detector.cooldown, 0.60)
        for spel, ritme in ((snel, 0.45), (traag, 1.10)):
            self.assertAlmostEqual(spel.detector.cooldown / ritme,
                                   spel.cooldown_ratio, delta=0.05)

    def test_rommel_bederft_de_meting_niet(self):
        """De meting moet tegen fouten in beide richtingen kunnen.

        Te lang: een gemiste landing geeft twee of drie keer het ritme.
        Te kort: een diepe stuit geeft een extra tik op de contacttijd, omdat
        aankomen en gelanceerd worden twee losse klappen zijn.
        """
        from jump.tempo import player_cycle
        netjes = [0.56, 0.57, 0.55, 0.56, 0.58]
        met_gaten = [0.56, 1.13, 0.55, 0.56, 1.71]
        met_dubbele = [0.35, 0.56, 0.57, 0.55, 0.56]
        allebei = [0.35, 0.56, 1.13, 0.55, 0.57, 0.56]
        for reeks in (met_gaten, met_dubbele, allebei):
            self.assertAlmostEqual(player_cycle(reeks), player_cycle(netjes), delta=0.03)

    def test_iedere_speler_zijn_eigen_afstelling(self):
        snel = self.game()
        self.bounce(snel, 0.50, snel.warmup_jumps + 1)
        traag = self.game()
        self.bounce(traag, 1.00, traag.warmup_jumps + 1)
        self.assertLess(traag.gravity, snel.gravity / 2)
        self.assertGreater(traag.flap_speed, 0)

    def test_geen_sprongen_dan_maar_op_de_config(self):
        spel = self.game()
        spel.warmup_timeout = 0.5
        self.bounce(spel, 1.0, 1)          # een sprong: warmup begint
        self.bounce(spel, 2.0, 0)
        from unittest import mock
        klok = [2000.0]
        with mock.patch.object(flappy.time, "monotonic", lambda: klok[0]):
            for _ in range(200):
                klok[0] += spel.PHYSICS_DT
                spel.update(spel.PHYSICS_DT)
                if spel.state != "warmup":
                    break       # verder doorspelen zou hem gewoon laten vallen
        self.assertEqual(spel.state, "playing")
        self.assertIsNone(spel.measured_cycle)
        self.assertEqual(spel.gravity, spel._config_tempo["gravity"])

    def test_je_gaat_niet_dood_tijdens_het_meten(self):
        spel = self.game()
        self.bounce(spel, 1.0, 1)
        self.assertEqual(spel.state, "warmup")
        from unittest import mock
        klok = [3000.0]
        with mock.patch.object(flappy.time, "monotonic", lambda: klok[0]):
            for _ in range(400):        # ruim genoeg om de grond te raken
                klok[0] += spel.PHYSICS_DT
                spel.update(spel.PHYSICS_DT)
                if spel.state != "warmup":
                    break
        self.assertNotEqual(spel.state, "dead")


class DetectorImpulseTest(unittest.TestCase):
    def detector(self, cooldown_ms=250):
        return JumpDetector(cooldown_ms=cooldown_ms, impulse_mode=True)

    def test_elke_puls_is_een_sprong(self):
        detector = self.detector()
        hits = detector.feed([Sample(0.0, 1.0), Sample(1.0, 1.0), Sample(2.0, 1.0)])
        self.assertEqual(len(hits), 3)
        self.assertEqual([hit.strength for hit in hits], [1.0, 1.0, 1.0])

    def test_pulsen_binnen_de_cooldown_tellen_een_keer(self):
        detector = self.detector()
        pulses = [Sample(t, 1.0) for t in (0.0, 0.05, 0.1, 0.2)]
        self.assertEqual(len(detector.feed(pulses)), 1)

    def test_auto_baseline_staat_uit_in_impulsmodus(self):
        detector = JumpDetector(auto_baseline=True, impulse_mode=True)
        self.assertFalse(detector.auto_baseline)

    def test_sprongen_per_minuut(self):
        detector = self.detector(cooldown_ms=100)
        for index in range(10):
            detector.feed([Sample(index * 0.5, 1.0)])
        self.assertGreater(detector.hits_per_minute(window=10.0, now=5.0), 0)


class ConfigTest(unittest.TestCase):
    def test_onbekende_sleutels_vallen_terug_op_default(self):
        config = Config(raw={"game": {"gravity": 42}})
        self.assertEqual(config.get("game.gravity"), 42)
        self.assertEqual(config.get("game.pipe_gap"), 280)
        self.assertEqual(config.get("display.fps"), 60)

    def test_commentaarsleutels_worden_genegeerd(self):
        config = Config(raw={"_comment": "hoi", "game": {"_comment": "x", "gravity": 1}})
        self.assertNotIn("_comment", config.data)
        self.assertNotIn("_comment", config.data["game"])

    def test_ontbrekend_pad_geeft_default(self):
        config = Config()
        self.assertIsNone(config.get("bestaat.niet"))
        self.assertEqual(config.get("bestaat.niet", 7), 7)

    def test_set_schrijft_in_raw_en_data(self):
        config = Config(raw={"_comment": "bewaar mij"})
        config.set("detection.threshold", 0.33)
        self.assertEqual(config.get("detection.threshold"), 0.33)
        self.assertEqual(config.raw["detection"]["threshold"], 0.33)
        self.assertEqual(config.raw["_comment"], "bewaar mij")


if __name__ == "__main__":
    unittest.main(verbosity=2)
