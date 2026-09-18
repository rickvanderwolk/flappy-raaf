#!/usr/bin/env python3
"""Tests voor het meten van sprongen, de besturing en het spel.

Heeft geen hardware nodig: de gesimuleerde springer levert dezelfde afstanden
als de echte sensor. De speltests hebben pygame nodig en worden anders
overgeslagen.

  python3 tests.py
"""

import math
import types
import unittest
from unittest import mock

from jump.bounce import G, Bounce, BounceTracker, Flight, Sample
from jump.config import Config
from jump.height import JumpModel, median
from jump.sensors import SimulatedSensor, UltrasonicSensor, create_sensor

try:
    from jump import flappy
except ImportError:            # pygame niet geinstalleerd
    flappy = None


def springer(target=30.0, seed=1, **kwargs):
    """Een gesimuleerde springer die na 2 s rust gaat springen."""
    sim = SimulatedSensor(seed=seed, **kwargs)
    sim.target_height = target
    samples = sim.samples(2.0)
    sim.toggle()
    return sim, samples


def flights(events):
    return [e for e in events if isinstance(e, Flight)]


def rust(seconds, afstand=70.0, rate=30, start=0.0, ruis=0.3):
    return [Sample(start + i / float(rate), afstand + (ruis if i % 2 else -ruis))
            for i in range(int(seconds * rate))]


class BounceTrackerTest(unittest.TestCase):
    def test_rust_geeft_niets(self):
        self.assertEqual(BounceTracker().feed(rust(20)), [])

    def test_elke_sprong_wordt_gezien(self):
        sim, samples = springer(30)
        samples += sim.samples(25.0)
        gezien = flights(BounceTracker().feed(samples))
        self.assertEqual(len(gezien), len(sim.flights))

    def test_hoogte_klopt_met_de_vluchttijd(self):
        """Op 30 metingen per seconde zit er 33 ms tussen, en dat is op een
        vlucht van een halve seconde al 13% hoogte. Het moment van landen en
        loskomen moet daarom tussen de metingen door worden teruggerekend."""
        for target in (15, 30, 60):
            sim, samples = springer(target)
            samples += sim.samples(25.0)
            fouten = []
            for flight in flights(BounceTracker().feed(samples)):
                echt = min(sim.flights, key=lambda f: abs(f[0] - flight.takeoff))[2]
                fouten.append(abs(flight.height - echt) / echt)
            self.assertLess(median(fouten), 0.06, "doel %d cm" % target)

    def test_ook_op_20_metingen_per_seconde(self):
        sim, samples = springer(30, sample_rate_hz=20)
        samples += sim.samples(25.0)
        hoogtes = [f.height for f in flights(BounceTracker().feed(samples))]
        self.assertAlmostEqual(median(hoogtes), median([f[2] for f in sim.flights]), delta=3.0)

    def test_natrillen_is_geen_landing(self):
        """Na een lancering trilt het doek na, en hoe hard verschilt per
        trampoline. Dat mag een sprong nooit in tweeen breken, ook niet als het
        natrillen dieper gaat dan min_bounce_cm."""
        for natril in (1.5, 4.5, 8.0, 12.0):
            sim, samples = springer(30)
            sim.natril_cm = natril
            samples += sim.samples(20.0)
            gezien = flights(BounceTracker().feed(samples))
            self.assertEqual(len(gezien), len(sim.flights), "natrillen %.1f cm" % natril)

    def test_stug_mini_doek(self):
        """Een mini-trampoline: 27 cm vrij, stug doek, korte contacttijd."""
        sim = SimulatedSensor(seed=4)
        sim.REST, sim.SPRING, sim.target_height = 27.4, 0.25, 15.0
        samples = sim.samples(2.0)
        sim.toggle()
        samples += sim.samples(20.0)
        gezien = flights(BounceTracker().feed(samples))
        self.assertGreaterEqual(len(gezien), len(sim.flights) - 1)
        self.assertAlmostEqual(median([f.height for f in gezien]),
                               median([f[2] for f in sim.flights]), delta=2.0)

    def test_mislukte_metingen(self):
        sim, samples = springer(30, miss_rate=0.2)
        samples += sim.samples(25.0)
        hoogtes = [f.height for f in flights(BounceTracker().feed(samples))]
        self.assertGreaterEqual(len(hoogtes), len(sim.flights) - 2)
        self.assertAlmostEqual(median(hoogtes), median([f[2] for f in sim.flights]), delta=4.0)

    def test_stilstaan_is_geen_sprong(self):
        sim = SimulatedSensor(seed=1)
        samples = sim.samples(2.0)
        sim._phase = "staan"
        samples += sim.samples(10.0)
        events = BounceTracker().feed(samples)
        self.assertEqual(flights(events), [])
        self.assertLessEqual(len(events), 1)

    def test_begonnen_terwijl_er_iemand_op_stond(self):
        """Dan is de eerste rustafstand fout. Zodra het doek vrij is moet hij
        dat zelf rechtzetten."""
        sim = SimulatedSensor(seed=1)
        sim._phase = "staan"
        samples = sim.samples(3.0)
        sim.toggle()
        samples += sim.samples(20.0)
        tracker = BounceTracker()
        gezien = flights(tracker.feed(samples))
        self.assertAlmostEqual(tracker.baseline, sim.REST, delta=1.0)
        laatste = [f.height for f in gezien[-8:]]
        self.assertAlmostEqual(median(laatste), median([f[2] for f in sim.flights[-8:]]), delta=3.0)

    def test_foute_eerste_meting(self):
        """Een foute eerste meting maakte het doek voorgoed "bezet", ook als
        er meteen gesprongen werd. Binnen een paar seconden moet dat hersteld zijn."""
        sim, samples = springer(30)
        samples += sim.samples(20.0)
        samples[0] = Sample(samples[0].t, samples[0].value + 5.0)
        gezien = flights(BounceTracker().feed(samples))
        self.assertGreater(len(gezien), len(sim.flights) - 8)
        self.assertAlmostEqual(median([f.height for f in gezien[-8:]]),
                               median([f[2] for f in sim.flights[-8:]]), delta=3.0)

    def test_sensor_verschuift_een_beetje(self):
        """Rust komt 2.5 cm dichterbij: tussen release en contact in. Zonder
        herstel kwam het doek nooit meer 'los' en zag hij niets meer."""
        sim, samples = springer(30)
        samples += sim.samples(8.0)
        later = sim.samples(15.0)
        tracker = BounceTracker()
        tracker.feed(samples)
        gezien = flights(tracker.feed([Sample(x.t, x.value - 2.5) for x in later]))
        self.assertGreaterEqual(len(gezien), 12)

    def test_sensor_verschuift_veel(self):
        """Rust komt 8 cm dichterbij, en er springt niemand: dan lijkt het doek
        bezet. Binnen de tien seconden waarover de rust bepaald wordt, moet hij
        dat zelf rechtzetten."""
        tracker = BounceTracker()
        tracker.feed(rust(3))
        tracker.feed(rust(10, afstand=62.0, start=3.0))
        self.assertFalse(tracker.on_mat)
        self.assertAlmostEqual(tracker.baseline, 62.0, delta=1.0)
        sim = SimulatedSensor(seed=2)
        sim.REST = 62.0
        sim.toggle()
        gezien = flights(tracker.feed(sim.samples(15.0, start=13.0)))
        self.assertGreaterEqual(len(gezien), len(sim.flights) - 2)

    def test_losse_uitschieter_is_geen_landing(self):
        sim, samples = springer(30)
        samples += sim.samples(20.0)
        schoon = len(flights(BounceTracker().feed(samples)))
        vuil = list(samples)
        # Pas na de opbouwsprongen. Een uitschieter op een steile flank van
        # een landing is niet van echte beweging te onderscheiden; die schuift
        # een landing hooguit een meting op.
        for index in range(200, len(vuil), 40):
            vuil[index] = Sample(vuil[index].t, vuil[index].value - 20.0)
        tracker = BounceTracker()
        self.assertEqual(len(flights(tracker.feed(vuil))), schoon)
        self.assertGreater(tracker.spikes, 5)

    def test_gemiste_landing_wordt_geen_reuzensprong(self):
        sim, samples = springer(30)
        samples += sim.samples(20.0)
        # een landing ergens halverwege niet zien: daar hangt het doek "vrij"
        middle = samples[len(samples) // 2].t
        contact = [x for x in samples if abs(x.t - middle) < 0.5 and 70.0 - x.value > 3.0]
        gemist = set(id(x) for x in contact)
        vervalst = [Sample(x.t, 70.0) if id(x) in gemist else x for x in samples]
        hoogtes = [f.height for f in flights(BounceTracker().feed(vervalst))]
        self.assertLess(max(hoogtes), 1.5 * max(f[2] for f in sim.flights))

    def test_doek_omhoog_telt_niet(self):
        samples = rust(2) + rust(0.2, afstand=80.0, start=2.0) + rust(3, start=2.2)
        tracker = BounceTracker()
        self.assertEqual(tracker.feed(samples), [])
        self.assertAlmostEqual(tracker.baseline, 70.0, delta=1.0)

    def test_eraf_en_later_weer_op_is_geen_sprong(self):
        samples = (rust(2) + rust(2, afstand=58.0, start=2.0)
                   + rust(3, start=4.0) + rust(2, afstand=58.0, start=7.0))
        self.assertEqual(flights(BounceTracker().feed(samples)), [])

    def test_diepste_punt_komt_voor_het_loskomen(self):
        """Op het diepste punt bestuurt het spel de raaf; dat moet dus eerder
        komen dan het moment dat je loskomt."""
        sim, samples = springer(30)
        samples += sim.samples(10.0)
        events = BounceTracker().feed(samples)
        bodems = [e for e in events if isinstance(e, Bounce)]
        for flight in flights(events):
            ervoor = [b for b in bodems if b.t <= flight.takeoff + 0.001]
            self.assertTrue(ervoor)
            self.assertAlmostEqual(ervoor[-1].depth, flight.depth, places=5)

    def test_in_de_lucht_is_nooit_langer_dan_de_sprong(self):
        """Het spel geeft de raaf al een zetje terwijl je nog in de lucht hangt.
        Dat mag nooit meer zijn dan de sprong straks blijkt te zijn."""
        sim, samples = springer(30)
        samples += sim.samples(15.0)
        tracker = BounceTracker()
        gezien = []
        for sample in samples:
            tracker.feed([sample])
            if tracker.in_flight() is not None:
                gezien.append(tracker.in_flight())
            elif tracker.on_mat:
                self.assertIsNone(tracker.in_flight())
        self.assertTrue(gezien)
        for loskomen, lucht in gezien:
            echt = min(sim.flights, key=lambda f: abs(f[0] - loskomen))
            # Tussen het neerkomen en 1.5 cm diep zitten een paar ms, en daar
            # kan net een meting in vallen. Verder nooit.
            self.assertLessEqual(loskomen + lucht, echt[1] + 0.01)

    def test_afzetsnelheid(self):
        """Met die snelheid ga je de lucht in: h = v^2 / 2g. Op 30 metingen per
        seconde schat hij hem wat te hoog, maar dat is vast en leert de monitor
        weg. Een gemiste meting mag geen uitschieter geven."""
        sim, samples = springer(20)
        samples += sim.samples(30.0)
        verhouding = []
        for f in flights(BounceTracker().feed(samples)):
            verhouding.append(f.speed / math.sqrt(2 * G * f.height))
        self.assertGreater(len(verhouding), 20)
        self.assertAlmostEqual(median(verhouding), 1.1, delta=0.15)
        self.assertGreater(min(verhouding[2:]), 0.75)


class JumpModelTest(unittest.TestCase):
    def sprong(self, depth, spring=0.05):
        height = spring * depth ** 2 - depth
        return Flight(0.0, (8.0 * height / G) ** 0.5, depth)

    def test_zonder_sprongen_geen_voorspelling(self):
        self.assertIsNone(JumpModel().predict(30.0))

    def test_leert_hoe_het_doek_op_jou_reageert(self):
        model = JumpModel()
        for depth in (35, 40, 38):
            model.learn(self.sprong(depth))
        self.assertAlmostEqual(model.predict(50.0), 0.05 * 50 ** 2 - 50, delta=0.5)

    def test_zwaarder_is_dieper_voor_dezelfde_sprong(self):
        """Twee keer zo zwaar is een halve c. Voor 40 cm hoog duwt de een het doek
        30 cm in en de ander 46; allebei moeten ze 40 cm voorspeld krijgen."""
        licht, zwaar = JumpModel(), JumpModel()
        for depth in (26, 30, 34):
            licht.learn(self.sprong(depth, spring=0.08))
            zwaar.learn(self.sprong(depth + 16, spring=0.04))

        def diepte(spring, hoogte=40.0):
            return (1 + (1 + 4 * spring * hoogte) ** 0.5) / (2 * spring)
        self.assertAlmostEqual(licht.predict(diepte(0.08)), 40.0, delta=0.5)
        self.assertAlmostEqual(zwaar.predict(diepte(0.04)), 40.0, delta=0.5)
        self.assertGreater(diepte(0.04), diepte(0.08) + 10)

    def test_hoogte_is_een_verhouding(self):
        model = JumpModel(height_range=2.0)
        model.reference = 30.0
        self.assertAlmostEqual(model.level(30.0), 0.5)
        self.assertAlmostEqual(model.level(60.0), 1.0)
        self.assertAlmostEqual(model.level(15.0), 0.0)
        self.assertEqual(model.level(500.0), 1.0)
        self.assertEqual(model.level(1.0), 0.0)
        kind = JumpModel(height_range=2.0)
        kind.reference = 12.0
        self.assertAlmostEqual(kind.level(24.0), model.level(60.0))

    def test_nieuwe_speler_begint_blanco(self):
        model = JumpModel()
        model.reference = 30.0
        model.learn(self.sprong(40))
        model.forget()
        self.assertIsNone(model.reference)
        self.assertIsNone(model.predict(40))


class SimulatorTest(unittest.TestCase):
    def test_springt_ongeveer_zo_hoog_als_gevraagd(self):
        sim, _ = springer(45)
        sim.samples(15.0)
        self.assertAlmostEqual(median([f[2] for f in sim.flights[-6:]]), 45.0, delta=7.0)

    def test_voorspelling_klopt_in_de_simulatie(self):
        """De simulatie volgt precies het veermodel, dus hier moet het kloppen.
        Op een echte trampoline laat monitor.py zien hoe goed het gaat."""
        sim, samples = springer(30)
        samples += sim.samples(25.0)
        model, voorspeld, fouten = JumpModel(), None, []
        for event in BounceTracker().feed(samples):
            if isinstance(event, Bounce):
                voorspeld = model.predict(event.depth)
                continue
            if voorspeld is not None:
                fouten.append(abs(voorspeld - event.height) / event.height)
            model.learn(event)
            voorspeld = None
        self.assertLess(median(fouten[2:]), 0.08)


class UltrasonicPingTest(unittest.TestCase):
    """De pulsbreedte op ECHO omrekenen naar cm, zonder Pi.

    Een nep-trigger laat meteen twee flanken op ECHO volgen, zoals de module
    doet. De tijdstempels komen in het echt van gpiozero.
    """

    class Pin:
        def __init__(self, on_change=None):
            self._state = False
            self.on_change = on_change

        @property
        def state(self):
            return self._state

        @state.setter
        def state(self, value):
            self._state = value
            if self.on_change:
                self.on_change(value)

    def sensor(self, echo_seconds):
        sensor = UltrasonicSensor(max_distance_cm=200)
        sensor.timeout = 0.05

        def trigger(state):
            if not state and echo_seconds is not None:
                sensor._on_echo(1000.0, True)
                sensor._on_echo(1000.0 + echo_seconds, False)

        factory = types.SimpleNamespace(ticks_diff=lambda later, earlier: later - earlier)
        sensor._trigger = types.SimpleNamespace(pin=self.Pin(trigger))
        sensor._echo = types.SimpleNamespace(pin=self.Pin(), pin_factory=factory)
        return sensor

    def test_pulsbreedte_wordt_afstand(self):
        # 70 cm heen en terug bij 343 m/s
        seconds = 2 * 70.0 / 34300.0
        distance, _ = self.sensor(seconds)._ping()
        self.assertAlmostEqual(distance, 70.0, places=3)

    def test_geen_echo_is_geen_meting(self):
        self.assertIsNone(self.sensor(None)._ping())

    def test_buiten_bereik_is_geen_meting(self):
        self.assertIsNone(self.sensor(2 * 250.0 / 34300.0)._ping())
        self.assertIsNone(self.sensor(2 * 0.5 / 34300.0)._ping())

    def test_start_hij_niet_dan_staat_dat_in_beeld(self):
        """Zonder Pi (of met bezette pinnen) geen crash en geen stille
        simulatie, maar een melding. En hij blijft het proberen."""
        sensor = UltrasonicSensor()
        with mock.patch("sys.stderr"):
            sensor.start()
            try:
                for _ in range(50):
                    if sensor.problem:
                        break
                    import time
                    time.sleep(0.02)
                if not sensor.open_error:
                    self.skipTest("gpiozero werkt hier gewoon")
                self.assertIn("sensor start niet", sensor.problem)
            finally:
                sensor.stop()

    def test_geen_metingen_meer_staat_ook_in_beeld(self):
        import time
        sensor = SimulatedSensor()
        sensor._running = True
        sensor._last_valid = time.monotonic()
        self.assertIsNone(sensor.problem)
        sensor._last_valid -= 3.0
        self.assertIn("geen echo", sensor.problem)

    def test_losse_dalende_flank_telt_niet(self):
        """Een late flank van de vorige meting mag geen nieuwe afstand geven."""
        sensor = self.sensor(None)
        sensor._on_echo(5.0, False)
        self.assertFalse(sensor._done.is_set())


class GameTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        import pygame
        pygame.init()
        pygame.display.set_mode((32, 32))

    def setUp(self):
        patcher = mock.patch.object(flappy, "save_highscore", lambda best: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def game(self, seed=3, **control):
        from jump.bounce import make_tracker
        config = Config()
        config.set("display.fullscreen", False, persist=False)
        config.set("sound.enabled", False, persist=False)
        for key, value in control.items():
            config.set("control." + key, value, persist=False)
        sim = SimulatedSensor(seed=seed)
        spel = flappy.FlappyGame(config, sim, make_tracker(config))
        spel.setup_display()
        spel.clock_now = 1000.0
        return spel, sim

    def play(self, spel, sim, seconds, pipes=False, fps=None, watch=None):
        """Laat de gesimuleerde springer en het spel samen lopen, op een eigen klok."""
        stap = spel.PHYSICS_DT
        frame = stap if fps is None else 1.0 / fps
        eind = spel.clock_now + seconds
        # De simulatie precies tot de eindtijd laten lopen, en wat er nog niet
        # aan de beurt was bewaren voor de volgende keer. Anders loopt de klok
        # van de simulatie bij korte stukjes weg van die van het spel.
        pending = getattr(spel, "_test_pending", [])
        pending += sim.samples(max(0.0, eind - 1000.0 - sim._clock), start=1000.0)
        with mock.patch.object(flappy.time, "monotonic", lambda: spel.clock_now):
            opgespaard = 0.0
            while spel.clock_now < eind:
                spel.clock_now += frame
                klaar = [s for s in pending if s.t <= spel.clock_now]
                pending = pending[len(klaar):]
                for event in spel.tracker.feed(klaar):
                    if isinstance(event, Flight):
                        spel.on_flight(event)
                    else:
                        spel.on_bounce(event)
                opgespaard += frame
                while opgespaard >= stap - 1e-9:
                    if not pipes:
                        spel.pipes = []
                    spel.update(stap)
                    opgespaard -= stap
                if watch:
                    watch(spel)
        spel._test_pending = pending

    def warm(self, target=30.0, **control):
        spel, sim = self.game(**control)
        sim.target_height = target
        self.play(spel, sim, 2.0)
        sim.toggle()
        self.play(spel, sim, 12.0)
        self.assertEqual(spel.state, "playing")
        return spel, sim


class SharedControl:
    """Wat voor allebei de besturingen geldt. Zelf geen TestCase: de twee
    klassen hieronder draaien dit elk met hun eigen control.mode."""

    def niveau(self, spel):
        return flappy.y_to_level(spel.bird_y)

    def test_nieuwe_speler_wordt_eerst_gemeten(self):
        spel, sim = self.warm(target=30.0)
        self.assertAlmostEqual(spel.model.reference, 30.0, delta=6.0)

    def test_ophouden_is_neerstorten(self):
        spel, sim = self.warm()
        sim.toggle()
        self.play(spel, sim, 6.0)
        self.assertEqual(spel.state, "dead")

    def test_je_gaat_niet_dood_tijdens_het_meten(self):
        spel, sim = self.game()
        sim.toggle()
        self.play(spel, sim, 3.0)
        self.assertEqual(spel.state, "warmup")
        sim.toggle()
        self.play(spel, sim, 8.0)
        self.assertEqual(spel.state, "warmup")

    def test_na_te_lang_wachten_begint_hij_toch(self):
        spel, sim = self.game(warmup_timeout_ms=4000)
        sim.toggle()
        self.play(spel, sim, 2.0)
        sim.toggle()
        standen = set()
        self.play(spel, sim, 6.0, watch=lambda s: standen.add(s.state))
        self.assertIn("playing", standen)
        self.assertIsNotNone(spel.model.reference)

    def test_doorspringen_na_game_over_hoeft_niet_opnieuw_te_meten(self):
        spel, sim = self.warm()
        with mock.patch.object(flappy.time, "monotonic", lambda: spel.clock_now):
            spel.die()
        self.play(spel, sim, spel.restart_delay + 2.0)
        self.assertEqual(spel.state, "playing")

    def test_nieuwe_speler_na_een_pauze_wordt_opnieuw_gemeten(self):
        spel, sim = self.warm()
        sim.toggle()
        self.play(spel, sim, 10.0)
        self.assertEqual(spel.state, "dead")
        sim.toggle()
        self.play(spel, sim, 3.0)
        self.assertEqual(spel.state, "warmup")

    def test_opstappen_en_stilstaan_is_geen_doorspringen(self):
        """Een nieuwe speler die na game over opstapt en even stilstaat moet
        gemeten worden, en niet de afstelling van de vorige krijgen."""
        spel, sim = self.warm()
        sim.toggle()
        self.play(spel, sim, 4.0)
        self.assertEqual(spel.state, "dead")
        sim._phase, sim._phase_t = "leeg", 0.0
        self.play(spel, sim, 2.0)
        sim._phase = "staan"
        self.play(spel, sim, 2.0)
        sim.toggle()
        self.play(spel, sim, 2.5)
        self.assertEqual(spel.state, "warmup")

    def speel(self, seed, sturen, seconds=40.0):
        """Een gesimuleerde speler: springt normaal, of stuurt naar het gat."""
        import random
        random.seed(seed)
        spel, sim = self.warm()
        ref = spel.model.reference
        gespeeld = 0.0
        while spel.state == "playing" and gespeeld < seconds:
            if sturen:
                sim.target_height = self.stuur(spel, sim, ref)
            self.play(spel, sim, 0.25, pipes=True)
            gespeeld += 0.25
        return spel.score

    def test_je_moet_sturen(self):
        """De kern van het spel. Met de afstelling van de oude ritmebesturing
        haalde gewoon doorspringen zonder te sturen zo'n 20 punten: dan doet
        je sprong er niet toe. Sturen moet het verschil maken."""
        doorspringen = [self.speel(seed, sturen=False) for seed in range(3)]
        sturen = [self.speel(seed, sturen=True) for seed in range(3)]
        self.assertLess(sum(doorspringen) / 3.0, 5)
        self.assertGreater(min(sturen), 2 * max(doorspringen))

    def test_na_een_tijd_niemand_terug_naar_het_begin(self):
        """Anders ziet de volgende bezoeker de game over van de vorige."""
        spel, sim = self.warm()
        sim.toggle()
        self.play(spel, sim, 6.0)
        self.assertEqual(spel.state, "dead")
        self.play(spel, sim, flappy.BACK_TO_MENU_S)
        self.assertEqual(spel.state, "menu")
        sim.toggle()
        self.play(spel, sim, 3.0)
        self.assertEqual(spel.state, "warmup", "een nieuwe bezoeker wordt opnieuw gemeten")

    def test_zelfde_gedrag_op_30_en_60_fps(self):
        uitkomst = []
        for fps in (30, 60):
            spel, sim = self.game()
            sim.toggle()
            self.play(spel, sim, 12.0, fps=fps)
            sim.target_height = 50.0
            self.play(spel, sim, 4.0, fps=fps)
            uitkomst.append(self.niveau(spel))
        self.assertAlmostEqual(uitkomst[0], uitkomst[1], delta=0.05)


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class FlapControlTest(SharedControl, GameTestBase):
    """Zoals Flappy Bird: elke sprong een wipje, harder springen is stijgen,
    zachter springen is zakken, en wie ophoudt valt."""

    def test_is_de_standaard(self):
        spel, sim = self.game()
        self.assertEqual(spel.mode, "flap")

    def test_normaal_springen_blijft_op_hoogte(self):
        spel, sim = self.warm(target=30.0)
        start = spel.base_y
        self.play(spel, sim, 8.0)
        self.assertAlmostEqual(flappy.y_to_level(spel.base_y), flappy.y_to_level(start),
                               delta=0.1)

    def test_hangt_niet_stil(self):
        """De klacht over de oude besturing: bij gewoon doorspringen hing de
        raaf stil. Nu wipt hij bij elke sprong zichtbaar mee."""
        spel, sim = self.warm(target=30.0)
        hoogtes = []
        self.play(spel, sim, 4.0, watch=lambda s: hoogtes.append(s.bird_y))
        self.assertGreater(max(hoogtes) - min(hoogtes), 0.8 * spel.flap_px)

    def test_raaf_is_boven_als_jij_boven_bent(self):
        """Het wipje loopt gelijk op met jou: hoog als jij hoog bent, laag
        als jij onderin het doek zit."""
        spel, sim = self.warm(target=30.0)
        start = sim._clock
        gezien = {}
        self.play(spel, sim, 6.0,
                  watch=lambda s: gezien.setdefault(round(s.clock_now - 1000.0, 3), s.bird_y))
        tijden = sorted(gezien)

        def raaf_op(t):
            return gezien[min(tijden, key=lambda x: abs(x - t))]

        verschil = []
        for vorige, sprong in zip(sim.flights, sim.flights[1:]):
            loskomen, landen, _ = sprong
            if loskomen > start + 0.5 and landen < sim._clock - 0.5:
                onderin = (vorige[1] + loskomen) / 2.0     # midden van het contact
                bovenin = (loskomen + landen) / 2.0
                # hoger in beeld is een kleinere y
                verschil.append(raaf_op(onderin) - raaf_op(bovenin))
        self.assertGreater(len(verschil), 3)
        self.assertGreater(median(verschil), 0.8 * spel.flap_px)

    def hoogte(self, spel):
        """Waar de raaf na deze sprong uitkomt, zonder het wipje."""
        return flappy.y_to_level(spel.base_y)

    def test_harder_springen_is_stijgen(self):
        spel, sim = self.warm(target=30.0)
        voor = self.hoogte(spel)
        sim.target_height = 60.0
        self.play(spel, sim, 4.0)
        self.assertGreater(self.hoogte(spel), voor + 0.2)

    def een_harde_sprong(self, normaal=11.0, factor=1.8):
        """Springt normaal, dan een keer 1.8 keer zo hoog, zoals in de meting
        op de mini-trampoline (11 en 21 cm). Geeft het spel, de simulatie, en
        het verloop van de raaf (zonder wipje) vanaf die sprong."""
        spel, sim = self.warm(target=normaal)
        self.play(spel, sim, 3.0)
        while sim._phase != "vlucht":
            self.play(spel, sim, 0.02)
        voor = len(sim.flights)
        sim.target_height = sim.height = normaal * factor
        verloop = []
        watch = lambda s: verloop.append((s.clock_now - 1000.0, s.float_y))
        while not (len(sim.flights) > voor and sim._phase == "vlucht"):
            self.play(spel, sim, 0.02, watch=watch)
        sim.target_height = sim.height = normaal
        self.play(spel, sim, 1.5, watch=watch)
        return spel, sim.flights[voor + 1], verloop

    def test_harder_springen_telt_al_in_de_lucht(self):
        """Wie na een normale vluchttijd nog in de lucht hangt, springt hoger.
        Dat stuk krijgt de raaf meteen, niet pas bij het landen."""
        spel, sim = self.warm(target=11.0)
        in_de_lucht = []
        steer = spel.steer_flap

        def bij_landen(flight):
            if flight.height > 1.4 * spel.model.reference:
                in_de_lucht.append((spel._lift, spel.climb(flight.height)))
            steer(flight)
        spel.steer_flap = bij_landen
        sim.target_height = 20.0
        self.play(spel, sim, 4.0)
        self.assertTrue(in_de_lucht)
        for al, totaal in in_de_lucht:
            self.assertGreater(al, 0.25 * totaal)
            self.assertLessEqual(al, totaal + 1.0)

    def test_reageert_binnen_een_sprong(self):
        """De klacht: harder springen deed weinig, en pas een sprong later."""
        spel, (loskomen, landen, _), verloop = self.een_harde_sprong()
        hoogte = G * (landen - loskomen) ** 2 / 8.0
        zetje = spel.climb(hoogte)
        self.assertGreater(zetje, 60)
        start = [y for t, y in verloop if t <= loskomen][-1]
        half = [t for t, y in verloop if t >= loskomen and start - y >= zetje / 2.0]
        self.assertTrue(half)
        # je landt na de vlucht; de raaf is dan al bijna halverwege
        self.assertLess(half[0] - landen, 0.1)

    def test_zachter_springen_is_zakken(self):
        spel, sim = self.warm(target=30.0)
        voor = self.hoogte(spel)
        sim.target_height = 20.0
        laagste = []
        self.play(spel, sim, 4.0, watch=lambda s: laagste.append(self.hoogte(s)))
        self.assertLess(min(laagste), voor - 0.2)

    def test_kind_stijgt_net_zo_goed_als_volwassene(self):
        """Een verhouding met je eigen normaal, geen vaste centimeters."""
        for normaal in (12.0, 30.0):
            spel, sim = self.warm(target=normaal)
            voor = self.hoogte(spel)
            sim.target_height = 1.5 * normaal
            self.play(spel, sim, 4.0)
            self.assertGreater(self.hoogte(spel), voor + 0.15, "normaal %d cm" % normaal)

    def test_ophouden_is_meteen_zakken(self):
        spel, sim = self.warm()
        sim.toggle()
        self.play(spel, sim, 1.2)
        self.assertTrue(spel._falling)
        self.play(spel, sim, 4.0)
        self.assertEqual(spel.state, "dead")

    def test_ophouden_is_rustig_zakken(self):
        """Stoppen is ook een manier om te zakken, en dan wil je hem op tijd
        weer opvangen. Dus eerst rustig, steeds iets sneller: kort stoppen
        kost een beetje hoogte, echt stoppen alles. Nooit ineens omlaag."""
        spel, sim = self.warm(target=11.0)
        verloop = []
        watch = lambda s: verloop.append(
            (s.clock_now - 1000.0, s.bird_y, s.bird_vy, s._falling, s.state))
        self.play(spel, sim, 1.0, watch=watch)
        sim.toggle()
        self.play(spel, sim, 5.0, watch=watch)
        landen = sim.flights[-1][1]
        zakken = [t for t, y, vy, f, st in verloop if f and t > landen]
        self.assertLess(zakken[0] - landen, 1.0, "meteen gaan zakken")
        hoogte = lambda na: [y for t, y, vy, f, st in verloop if t >= zakken[0] + na][0]
        self.assertLess(hoogte(0.5) - hoogte(0.0), 25, "eerst rustig")
        self.assertGreater(hoogte(1.5) - hoogte(0.0), 80, "maar wel echt zakken")
        self.assertLessEqual(max(vy for t, y, vy, f, st in verloop if f and st == "playing"),
                             spel.fall_speed + 1.0)
        self.assertEqual(verloop[-1][4], "dead")

    def test_vallend_kun_je_hem_nog_opvangen(self):
        """Ook met de eerste sprong vanuit stilstaan: daar zit geen landing
        voor, dus die afzet zie je pas als je loskomt."""
        spel, sim = self.warm(target=11.0)
        sim.toggle()
        self.play(spel, sim, 0.3)
        hoogte = spel.bird_y
        while not (spel._falling and spel.bird_y > hoogte + 60):
            self.play(spel, sim, 0.02)
        sim.toggle()
        sim.height = 11.0          # gewoon weer springen, geen aanloopje
        self.play(spel, sim, 3.0)
        self.assertEqual(spel.state, "playing")
        self.assertFalse(spel._falling)

    def test_gewoon_springen_valt_nooit(self):
        """Het diepste punt zie je pas als het doek alweer terugveert. In die
        tussentijd mag de raaf niet alvast gaan zakken: dat kostte bij elke
        sprong een paar pixels."""
        for normaal in (11.0, 30.0):
            spel, sim = self.warm(target=normaal)
            gevallen = []
            self.play(spel, sim, 10.0, watch=lambda s: gevallen.append(s._falling))
            self.assertFalse(any(gevallen), "normaal %d cm" % normaal)

    def test_harder_springen_zakt_niet_eerst(self):
        """Een hogere sprong duurt langer dan het wipje van de vorige. Dan mag
        de raaf niet eerst doorzakken: dat was precies het probleem van de
        oude ritmebesturing."""
        spel, sim = self.warm(target=30.0)
        normaal = []
        self.play(spel, sim, 3.0, watch=lambda s: normaal.append(s.bird_y))
        sim.target_height = 60.0
        harder = []
        self.play(spel, sim, 2.0, watch=lambda s: harder.append(s.bird_y))
        self.assertLess(max(harder), max(normaal) + 10)

    def test_je_normaal_loopt_mee(self):
        """Wie moe wordt en lager gaat springen, zakt niet eindeloos door."""
        spel, sim = self.warm(target=30.0)
        sim.target_height = 22.0
        self.play(spel, sim, 20.0)
        voor = spel.base_y
        self.play(spel, sim, 5.0)
        self.assertEqual(spel.state, "playing")
        self.assertAlmostEqual(spel.base_y, voor, delta=40)

    def stuur(self, spel, sim, ref):
        """Een mens kijkt vooruit: hoeveel moet de raaf nog omhoog tot het
        volgende gat, en over hoeveel sprongen kan dat nog? Harder dan 1.5 keer
        normaal of zachter dan 0.65 keer lukt niet."""
        from jump.layout import BIRD_X, BIRD_R, PIPE_W
        import math
        voor = [p for p in spel.pipes if p.x + PIPE_W > BIRD_X - BIRD_R]
        if not voor:
            return sim.target_height
        # bij een toren kan hij niets meer doen, dan al naar de volgende
        gat = voor[1] if len(voor) > 1 and voor[0].x - BIRD_X < 80 else voor[0]
        nodig = spel.base_y - spel.flap_px / 2 - gat.gap_y
        nodig -= spel.climb_px * math.log(sim.height / ref, 2)   # de sprong van nu telt nog
        sprongen = max(1.0, (gat.x - BIRD_X) / spel.speed / spel.period - 1.0)
        return ref * max(0.65, min(1.5, 2 ** (nodig / sprongen / spel.climb_px)))


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class LevelControlTest(SharedControl, GameTestBase):
    """Hoe hoger je springt, hoe hoger de raaf hangt."""

    def game(self, seed=3, **control):
        control.setdefault("mode", "level")
        spel, sim = super().game(seed, **control)
        # zo is level afgesteld: met 130 haalt doorspringen hier al zo'n 20 punten
        spel.max_gap_step = 200
        return spel, sim

    def test_normaal_springen_is_het_midden(self):
        spel, sim = self.warm(target=30.0)
        self.play(spel, sim, 6.0)
        self.assertAlmostEqual(self.niveau(spel), 0.5, delta=0.2)

    def test_hoger_springen_is_hoger_vliegen(self):
        spel, sim = self.warm(target=30.0)
        sim.target_height = 60.0
        self.play(spel, sim, 6.0)
        self.assertGreater(self.niveau(spel), 0.75)

    def test_zachter_springen_is_lager_vliegen(self):
        spel, sim = self.warm(target=30.0)
        sim.target_height = 15.0
        self.play(spel, sim, 6.0)
        self.assertLess(self.niveau(spel), 0.25)
        self.assertEqual(spel.state, "playing", "laag springen hoort nog net boven de grond")

    def test_kind_speelt_net_zo_als_volwassene(self):
        kind, kind_sim = self.warm(target=12.0)
        kind_sim.target_height = 24.0
        self.play(kind, kind_sim, 6.0)
        self.assertGreater(self.niveau(kind), 0.75)

    def test_de_raaf_gaat_al_mee_omhoog_voor_je_landt(self):
        """Het trucje: op het diepste punt weet hij al hoe hoog je gaat."""
        def wanneer(predict):
            spel, sim = self.warm(target=30.0, predict=predict)
            sim.target_height = 70.0
            start = spel.clock_now
            gezien = []

            def watch(s):
                if not gezien and self.niveau(s) > 0.7:
                    gezien.append(s.clock_now - start)
            self.play(spel, sim, 6.0, watch=watch)
            return gezien[0]

        self.assertLess(wanneer(True), wanneer(False) - 0.2)

    def test_je_moet_sturen(self):
        """Bij level is het verschil kleiner dan bij flap. Over 24 potjes haalde
        gewoon doorspringen gemiddeld 5 van de 11 punten, sturen ze allemaal.
        Met 3 potjes hing de strengere toets van flap van geluk aan elkaar."""
        doorspringen = [self.speel(seed, sturen=False) for seed in range(6)]
        sturen = [self.speel(seed, sturen=True) for seed in range(6)]
        self.assertLess(sum(doorspringen) / 6.0, 7)
        self.assertGreater(sum(sturen), 1.5 * sum(doorspringen))

    def stuur(self, spel, sim, ref):
        from jump.layout import BIRD_X, BIRD_R, PIPE_W
        voor = [p for p in spel.pipes if p.x + PIPE_W > BIRD_X - BIRD_R]
        if not voor:
            return sim.target_height
        niveau = flappy.y_to_level(voor[0].gap_y)
        # een mens kan niet onbeperkt hoger: hooguit 1.3 keer normaal
        return min(1.3 * ref, ref * spel.model.height_range ** ((niveau - 0.5) * 2))


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class PipeLayoutTest(unittest.TestCase):
    """Je spronghoogte verander je maar langzaam, dus het gat mag niet te ver
    verspringen tussen twee pijpen."""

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

    def test_elk_gat_is_bereikbaar(self):
        """Het hele bereik van gaten moet binnen hoogte 0 tot 1 van de raaf liggen."""
        for _ in range(200):
            y = self.gap_y(None, gap=240)
            self.assertGreaterEqual(y, flappy.TOP_Y)
            self.assertLessEqual(y, flappy.FLOOR_Y)

    def test_zonder_limiet_mag_het_gat_overal_heen(self):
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
class DrawTest(GameTestBase):
    """Elk scherm moet te tekenen zijn, ook met de meter aan."""

    def test_alle_schermen_tekenen(self):
        spel, sim = self.game()
        spel.show_debug = True
        spel.draw()                      # menu
        sim.toggle()
        self.play(spel, sim, 3.0)
        spel.draw()                      # meten
        self.play(spel, sim, 10.0, pipes=True)
        spel.draw()                      # spelen
        spel.die()
        spel.draw()                      # game over


class ConfigTest(unittest.TestCase):
    def test_onbekende_sleutels_vallen_terug_op_default(self):
        config = Config(raw={"game": {"pipe_speed": 42}})
        self.assertEqual(config.get("game.pipe_speed"), 42)
        self.assertEqual(config.get("game.pipe_gap"), 260)
        self.assertEqual(config.get("detection.min_bounce_cm"), 4.0)

    def test_commentaarsleutels_worden_genegeerd(self):
        config = Config(raw={"_comment": "hoi", "game": {"_comment": "x", "pipe_speed": 1}})
        self.assertNotIn("_comment", config.data)
        self.assertNotIn("_comment", config.data["game"])

    def test_ontbrekend_pad_geeft_default(self):
        config = Config()
        self.assertIsNone(config.get("bestaat.niet"))
        self.assertEqual(config.get("bestaat.niet", 7), 7)

    def test_set_schrijft_in_raw_en_data(self):
        config = Config(raw={"_comment": "bewaar mij"})
        config.set("detection.contact_cm", 2.5)
        self.assertEqual(config.get("detection.contact_cm"), 2.5)
        self.assertEqual(config.raw["detection"]["contact_cm"], 2.5)
        self.assertEqual(config.raw["_comment"], "bewaar mij")

    def test_oude_config_met_piezo_gebruikt_de_sensor(self):
        """Een config van de piezo-versie zegt backend "gpio". Dat moet gewoon de
        afstandssensor worden, niet stilletjes de simulatie."""
        with mock.patch("sys.stderr"):
            sensor, notes = create_sensor(Config(raw={"input": {"backend": "gpio"}}))
            try:
                self.assertEqual(sensor.name, "ultrasoon")
                self.assertTrue(any("gpio" in note for note in notes))
            finally:
                sensor.stop()

    def test_meegeleverde_config_is_geldig(self):
        config = Config.load()
        self.assertIn(config.get("input.backend"), ("ultrasonic", "sim"))
        self.assertLess(config.get("detection.release_cm"), config.get("detection.contact_cm"))
        self.assertGreaterEqual(config.get("detection.min_bounce_cm"),
                                config.get("detection.contact_cm"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
