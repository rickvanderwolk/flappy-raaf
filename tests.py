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

from jump.bounce import G, Bounce, BounceTracker, Flight, Sample, Takeoff, median
from jump.config import Config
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
        bezet door iemand die stilstaat. Wie stilstaat telt niet mee voor de
        rust (anders wordt de volgende speler verkeerd gemeten), maar na een
        halve minuut is het geen mens meer, en moet hij het zelf rechtzetten."""
        tracker = BounceTracker()
        tracker.feed(rust(3))
        tracker.feed(rust(10, afstand=62.0, start=3.0))
        self.assertTrue(tracker.on_mat, "de eerste tien seconden: iemand die stilstaat")
        tracker.feed(rust(35, afstand=62.0, start=13.0))
        self.assertFalse(tracker.on_mat)
        self.assertAlmostEqual(tracker.baseline, 62.0, delta=1.0)
        sim = SimulatedSensor(seed=2)
        sim.REST = 62.0
        sim.toggle()
        gezien = flights(tracker.feed(sim.samples(15.0, start=48.0)))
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

    def test_stilstaan_wordt_gezien_springen_niet(self):
        """Ook op een stug mini-doek, waar wie stilstaat het doek maar net
        verder indrukt dan contact_cm."""
        sim = SimulatedSensor.mini(seed=1)
        tracker = BounceTracker()
        tracker.feed(sim.samples(2.0))

        def stil(seconds):
            uit = []
            for sample in sim.samples(seconds):
                tracker.feed([sample])
                uit.append(tracker.standing)
            return uit
        sim.toggle()
        tijdens = stil(10.0)
        sim.toggle()
        na = stil(4.0)
        self.assertFalse(any(tijdens))
        self.assertTrue(all(na[-60:]), "de laatste twee seconden staat hij stil")

    def test_afzet_vanuit_stilstaan(self):
        """De eerste sprong vanuit stilstaan is een aanloopje. Weet het spel
        dat, dan laat het de raaf daar niet van zakken."""
        sim = SimulatedSensor.mini(seed=2)
        samples = sim.samples(1.0)
        sim._phase = "staan"
        samples += sim.samples(3.0)
        sim.toggle()
        samples += sim.samples(5.0)
        events = BounceTracker().feed(samples)
        loskomen = [e for e in events if isinstance(e, Takeoff)]
        sprongen = flights(events)
        self.assertTrue(loskomen[0].from_standing)
        self.assertFalse(any(e.from_standing for e in loskomen[1:]))
        self.assertTrue(sprongen[0].from_standing)
        # een diepste punt is alleen een afzet als je uit de lucht kwam
        for bodem in (e for e in events if isinstance(e, Bounce)):
            self.assertEqual(bodem.from_air, bodem.t > sprongen[0].landing)

    def test_lang_stilstaan_verschuift_de_rust_niet(self):
        """Wie een tijd stilstaat en dan gaat springen, werd verkeerd gemeten:
        na acht seconden was stilstaan de rust geworden. Het meten van een
        nieuwe speler ging dan 30 tot 80% mis."""
        sim = SimulatedSensor.mini(seed=3)
        samples = sim.samples(2.0)
        sim._phase = "staan"
        samples += sim.samples(15.0)
        sim.toggle()
        samples += sim.samples(8.0)
        tracker = BounceTracker()
        gezien = flights(tracker.feed(samples))
        self.assertAlmostEqual(tracker.baseline, sim.REST, delta=1.0)
        self.assertAlmostEqual(median([f.height for f in gezien[2:]]),
                               median([f[2] for f in sim.flights[2:]]), delta=2.0)


class SimulatorTest(unittest.TestCase):
    def test_springt_ongeveer_zo_hoog_als_gevraagd(self):
        sim, _ = springer(45)
        sim.samples(15.0)
        self.assertAlmostEqual(median([f[2] for f in sim.flights[-6:]]), 45.0, delta=7.0)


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
    """Speltests op de gesimuleerde mini-trampoline uit de meting: normaal
    11 cm springen, 9 tot 14 cm per sprong."""

    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        import pygame
        pygame.init()
        pygame.display.set_mode((32, 32))

    def setUp(self):
        self.saved, self.logged = [], []
        for name, fake in (("save_highscore", lambda *scores: self.saved.append(scores)),
                           ("load_highscore", lambda: (0, None, 0)),
                           ("log_game", self.logged.append)):
            patcher = mock.patch.object(flappy, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def game(self, seed=3, **control):
        from jump.bounce import make_tracker
        config = Config()
        config.set("display.fullscreen", False, persist=False)
        config.set("sound.enabled", False, persist=False)
        for key, value in control.items():
            config.set("control." + key, value, persist=False)
        sim = SimulatedSensor.mini(seed=seed)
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
                    spel.on_event(event)
                opgespaard += frame
                while opgespaard >= stap - 1e-9:
                    if not pipes:
                        spel.pipes = []
                    spel.update(stap)
                    opgespaard -= stap
                if watch:
                    watch(spel)
        spel._test_pending = pending

    def play_until(self, spel, sim, done, limit=10.0, watch=None):
        """In kleine stapjes tot done(spel, sim), om iets op het goede moment te doen."""
        gespeeld = 0.0
        while not done(spel, sim):
            self.assertLess(gespeeld, limit)
            self.play(spel, sim, 0.02, watch=watch)
            gespeeld += 0.02

    def warm(self, target=11.0, **control):
        spel, sim = self.game(**control)
        sim.target_height = target
        self.play(spel, sim, 2.0)
        sim.toggle()
        self.play(spel, sim, 12.0)
        self.assertEqual(spel.state, "playing")
        return spel, sim


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class GameControlTest(GameTestBase):
    """Elke sprong een wipje, hoger springen is stijgen, lager springen is
    zakken, en wie ophoudt zakt rustig."""

    def niveau(self, spel):
        return flappy.y_to_level(spel.bird_y)

    def hoogte(self, spel):
        """Waar de raaf na deze sprong uitkomt, zonder het wipje."""
        return flappy.y_to_level(spel.base_y)

    # -- spelers en beurten ------------------------------------------------

    def test_nieuwe_speler_wordt_eerst_gemeten(self):
        spel, sim = self.warm(target=11.0)
        self.assertAlmostEqual(spel.reference, 11.0, delta=2.5)

    def test_je_gaat_niet_dood_tijdens_het_meten(self):
        spel, sim = self.game()
        sim.toggle()
        self.play(spel, sim, 1.5)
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
        self.assertIsNotNone(spel.reference)

    def test_doorspringen_na_game_over_hoeft_niet_opnieuw_te_meten(self):
        spel, sim = self.warm()
        with mock.patch.object(flappy.time, "monotonic", lambda: spel.clock_now):
            spel.die()
        self.play(spel, sim, spel.restart_delay + 2.0)
        self.assertEqual(spel.state, "playing")

    def test_nieuwe_speler_die_snel_opstapt_wordt_gemeten(self):
        """Na game over stapt de een eraf en de volgende meteen op, nog
        tijdens het game-over-scherm. Dat is een nieuwe speler: een kind mag
        niet de afstelling van de volwassene voor hem krijgen."""
        spel, sim = self.warm()
        with mock.patch.object(flappy.time, "monotonic", lambda: spel.clock_now):
            spel.die()
        sim.toggle()
        self.play_until(spel, sim, lambda s, m: m._phase in ("neerkomen", "staan"))
        sim._phase, sim._phase_t = "leeg", 0.0      # eraf
        self.play(spel, sim, 1.5)
        sim.toggle()                                 # de volgende erop, springen
        self.play(spel, sim, 3.0)
        self.assertEqual(spel.state, "warmup")

    def test_blijven_staan_na_game_over_is_dezelfde_speler(self):
        """Wie na game over op het doek blijft staan en rustig zijn score leest,
        hoeft daarna niet opnieuw in te springen."""
        spel, sim = self.warm()
        sim.toggle()
        self.play(spel, sim, 10.0)
        self.assertEqual(spel.state, "dead")
        self.assertFalse(spel._left_after_death)
        sim.toggle()
        self.play(spel, sim, 3.0)
        self.assertEqual(spel.state, "playing")

    def test_gemiste_wissel_herstelt_zich_in_de_aanloop(self):
        """Een kind stapt op terwijl de volwassene er nog staat: het doek is nooit
        leeg, dus het spel denkt dat het dezelfde speler is. Na drie sprongen in
        de aanloop ziet het dat die veel lager springen, en neemt het ze over."""
        spel, sim = self.warm(target=11.0)
        with mock.patch.object(flappy.time, "monotonic", lambda: spel.clock_now):
            spel.die()
        sim.target_height = 6.0                      # het kind springt door
        self.play(spel, sim, spel.restart_delay + 0.5)
        self.play_until(spel, sim, lambda s, m: s.state == "playing")
        self.assertIsNotNone(spel._check, "er wordt niet gecontroleerd")
        self.play(spel, sim, 3.0)
        self.assertIsNone(spel._check)
        self.assertAlmostEqual(spel.reference, 6.0, delta=1.5)
        self.assertIn("6 cm", spel.toast)
        self.assertEqual(spel.score, 0, "gecorrigeerd voor de eerste toren")

    def test_zelfde_speler_houdt_zijn_normaal(self):
        spel, sim = self.warm(target=11.0)
        voor = spel.reference
        with mock.patch.object(flappy.time, "monotonic", lambda: spel.clock_now):
            spel.die()
        self.play(spel, sim, spel.restart_delay + 0.5)
        self.play_until(spel, sim, lambda s, m: s.state == "playing")
        spel.toast = ""
        self.play(spel, sim, 3.0)
        self.assertIsNone(spel._check)
        self.assertAlmostEqual(spel.reference, voor, delta=0.15 * voor)
        self.assertEqual(spel.toast, "")

    def test_eraf_telt_pas_na_je_langste_vlucht(self):
        """Op een grote trampoline duurt een hoge sprong langer dan 0,7 s; die
        mag nooit als eraf stappen tellen."""
        spel, sim = self.warm()
        spel._flight_times.clear()
        self.assertEqual(spel.left_mat_s(), flappy.LEFT_MAT_S)
        spel._flight_times.extend([0.3, 0.8, 0.4])
        self.assertAlmostEqual(spel.left_mat_s(), 1.2)

    def test_eraf_is_volgende_speler_en_later_het_beginscherm(self):
        spel, sim = self.warm()
        with mock.patch.object(flappy.time, "monotonic", lambda: spel.clock_now):
            spel.die()
        sim.toggle()
        self.play_until(spel, sim, lambda s, m: m._phase in ("neerkomen", "staan"))
        sim._phase, sim._phase_t = "leeg", 0.0      # eraf
        self.play(spel, sim, 1.0)
        self.assertTrue(spel._left_after_death, "volgende speler: spring maar")
        self.assertEqual(spel.state, "dead")
        self.play(spel, sim, flappy.EMPTY_TO_MENU_S)
        self.assertEqual(spel.state, "menu")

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

    # -- het wipje ---------------------------------------------------------

    def test_normaal_springen_blijft_op_hoogte(self):
        spel, sim = self.warm()
        start = spel.base_y
        self.play(spel, sim, 8.0)
        self.assertAlmostEqual(self.hoogte(spel), flappy.y_to_level(start), delta=0.15)

    def test_hangt_niet_stil(self):
        """De klacht over de eerste besturing: bij gewoon doorspringen hing de
        raaf stil. Nu wipt hij bij elke sprong zichtbaar mee."""
        spel, sim = self.warm()
        hoogtes = []
        self.play(spel, sim, 4.0, watch=lambda s: hoogtes.append(s.bird_y))
        self.assertGreater(max(hoogtes) - min(hoogtes), 0.8 * spel.flap_px)

    def test_raaf_is_boven_als_jij_boven_bent(self):
        """Het wipje loopt gelijk op met jou: hoog als jij hoog bent, laag
        als jij onderin het doek zit."""
        spel, sim = self.warm()
        start = sim._clock
        gezien = {}
        self.play(spel, sim, 6.0,
                  watch=lambda s: gezien.setdefault(round(s.clock_now - 1000.0, 3), s.float_y - s.bird_y))
        tijden = sorted(gezien)

        def wipje_op(t):
            return gezien[min(tijden, key=lambda x: abs(x - t))]

        verschil = []
        for vorige, sprong in zip(sim.flights, sim.flights[1:]):
            loskomen, landen, _ = sprong
            if loskomen > start + 0.5 and landen < sim._clock - 0.5:
                onderin = (vorige[1] + loskomen) / 2.0     # midden van het contact
                bovenin = (loskomen + landen) / 2.0
                verschil.append(wipje_op(bovenin) - wipje_op(onderin))
        self.assertGreater(len(verschil), 3)
        self.assertGreater(median(verschil), 0.8 * spel.flap_px)

    def test_geen_schokken(self):
        """Het wipje begon op het echte diepste punt, maar dat zie je pas een
        meting of twee later: dan schoot de raaf in een frame tot 22 px omhoog.
        Snel van richting veranderen mag (een wipje begint, een zetje komt
        binnen), springen van plek niet."""
        spel, sim = self.warm()
        ys = []
        self.play(spel, sim, 8.0, fps=60, watch=lambda s: ys.append(s.bird_y))
        stappen = [b - a for a, b in zip(ys, ys[1:])]
        schok = max(abs(b - a) for a, b in zip(stappen, stappen[1:]))
        self.assertLess(schok, 15.0)

    def test_gewoon_springen_valt_nooit(self):
        """Het diepste punt zie je pas als het doek alweer terugveert. In die
        tussentijd mag de raaf niet alvast gaan zakken."""
        spel, sim = self.warm()
        gevallen = []
        self.play(spel, sim, 10.0, watch=lambda s: gevallen.append(s._falling))
        self.assertFalse(any(gevallen))

    # -- sturen ------------------------------------------------------------

    def test_hoger_springen_is_stijgen(self):
        spel, sim = self.warm()
        voor = self.hoogte(spel)
        sim.target_height = 22.0
        self.play(spel, sim, 4.0)
        self.assertGreater(self.hoogte(spel), voor + 0.2)

    def test_lager_springen_is_zakken(self):
        spel, sim = self.warm()
        voor = self.hoogte(spel)
        sim.target_height = 7.0
        laagste = []
        self.play(spel, sim, 4.0, watch=lambda s: laagste.append(self.hoogte(s)))
        self.assertLess(min(laagste), voor - 0.2)

    def test_kind_stijgt_net_zo_goed_als_volwassene(self):
        """Een verhouding met je eigen normaal, geen vaste centimeters."""
        for normaal in (7.0, 14.0):
            spel, sim = self.warm(target=normaal)
            voor = self.hoogte(spel)
            sim.target_height = 1.8 * normaal
            self.play(spel, sim, 4.0)
            self.assertGreater(self.hoogte(spel), voor + 0.15, "normaal %d cm" % normaal)

    def een_harde_sprong(self, factor=1.8):
        """Springt normaal, dan een keer 1.8 keer zo hoog, zoals in de meting
        (11 en 21 cm). Geeft het spel, die sprong, en het verloop van de raaf
        (zonder wipje) vanaf daar."""
        spel, sim = self.warm()
        normaal = sim.target_height
        self.play(spel, sim, 3.0)
        self.play_until(spel, sim, lambda s, m: m._phase == "vlucht")
        voor = len(sim.flights)
        sim.target_height = sim.height = normaal * factor
        verloop = []
        watch = lambda s: verloop.append((s.clock_now - 1000.0, s.float_y))
        self.play_until(spel, sim, lambda s, m: len(m.flights) > voor and m._phase == "vlucht",
                        watch=watch)
        sim.target_height = sim.height = normaal
        self.play(spel, sim, 1.5, watch=watch)
        return spel, sim.flights[voor + 1], verloop

    def test_hoger_springen_telt_al_in_de_lucht(self):
        """Wie na een normale vluchttijd nog in de lucht hangt, springt hoger.
        Dat stuk krijgt de raaf meteen, niet pas bij het landen."""
        spel, sim = self.warm()
        in_de_lucht = []
        steer = spel.steer

        def bij_landen(flight):
            ruimte = spel._takeoff and spel._takeoff[1] > flappy.TOP_Y + spel.flap_px + 150
            if ruimte and flight.height > 1.4 * spel.reference:
                in_de_lucht.append((spel._takeoff[1] - spel.base_y, spel.climb(flight.height)))
            steer(flight)
        spel.steer = bij_landen
        sim.target_height = 20.0
        self.play(spel, sim, 4.0)
        self.assertTrue(in_de_lucht)
        for al, totaal in in_de_lucht:
            self.assertGreater(al, 0.1 * totaal)
            self.assertLessEqual(al, totaal + 1.0)

    def test_harde_afzet_geeft_een_voorschot(self):
        """Wie duidelijk harder afzet, ziet de raaf al omhoog gaan bij het
        loskomen, niet pas als hij landt, een hele vlucht later."""
        spel, sim = self.warm()
        sim.target_height = spel.reference * 2.5
        vroeg = []

        def kijk(s):
            flight = s.tracker.in_flight()
            # in het eerste tiende van de vlucht zegt de vluchttijd nog niets
            if flight and s._takeoff and flight[0] == s._takeoff[0] and flight[1] < 0.1:
                vroeg.append(s._takeoff[1] - s.base_y)
        self.play(spel, sim, 4.0, watch=kijk)
        self.assertGreater(max(vroeg), 20, "geen voorschot bij een harde afzet")
        self.assertLessEqual(max(vroeg), flappy.EARLY_MAX_UP_PX + 0.5)

    def test_gewone_sprongen_krijgen_geen_voorschot(self):
        """Je sprong varieert uit zichzelf; daar mag de raaf niet van op en neer."""
        spel, sim = self.warm()
        voorschotten = []
        early = spel.early_climb

        def onthoud(takeoff):
            voorschotten.append(early(takeoff))
            return voorschotten[-1]
        spel.early_climb = onthoud
        self.play(spel, sim, 20.0)
        self.assertGreater(len(voorschotten), 20)
        self.assertLessEqual(sum(1 for v in voorschotten if v), 1)

    def test_reageert_binnen_een_sprong(self):
        """De klacht: hoger springen deed weinig, en pas een sprong later."""
        spel, (loskomen, landen, _), verloop = self.een_harde_sprong()
        zetje = spel.climb(G * (landen - loskomen) ** 2 / 8.0)
        self.assertGreater(zetje, 60)
        start = [y for t, y in verloop if t <= loskomen][-1]
        half = [t for t, y in verloop if t >= loskomen and start - y >= zetje / 2.0]
        self.assertTrue(half)
        # je landt na de vlucht; de raaf is dan al bijna halverwege
        self.assertLess(half[0] - landen, 0.1)

    def test_hoger_springen_zakt_niet_eerst(self):
        """Een hogere sprong duurt langer dan het wipje van de vorige. Dan mag
        de raaf niet eerst doorzakken: dat was precies het probleem van de
        oude ritmebesturing."""
        spel, sim = self.warm()
        normaal = []
        self.play(spel, sim, 3.0, watch=lambda s: normaal.append(s.bird_y))
        sim.target_height = 22.0
        harder = []
        self.play(spel, sim, 2.0, watch=lambda s: harder.append(s.bird_y))
        self.assertLess(max(harder), max(normaal) + 10)

    def test_je_normaal_loopt_mee(self):
        """Wie moe wordt en lager gaat springen, zakt niet eindeloos door."""
        spel, sim = self.warm()
        sim.target_height = 8.0
        self.play(spel, sim, 20.0)
        voor = spel.base_y
        self.play(spel, sim, 5.0)
        self.assertEqual(spel.state, "playing")
        self.assertAlmostEqual(spel.base_y, voor, delta=60)

    def test_meetfout_geeft_geen_reuzensprong(self):
        """Een gemiste landing (een licht kind, of ver van het midden) lijkt
        een sprong van twee vluchten plus een afzet lang: op de mini zo'n
        80 cm. Dat mag de raaf niet de hoogte in schieten."""
        spel, sim = self.warm()
        echt = sim.measure
        gemist = [False]

        def measure(dt):
            waarde = echt(dt)
            if gemist[0] and sim._phase == "contact" and waarde is not None:
                return sim.REST + sim.random.gauss(0.0, sim.noise_cm)    # doek lijkt vrij
            return waarde
        sim.measure = measure
        self.play_until(spel, sim, lambda s, m: m._phase == "vlucht")
        start = spel.base_y
        gemist[0] = True
        self.play_until(spel, sim, lambda s, m: m._phase == "contact")
        self.play_until(spel, sim, lambda s, m: m._phase == "vlucht")
        gemist[0] = False
        basis = []
        self.play(spel, sim, 1.5, watch=lambda s: basis.append(s.base_y))
        self.assertEqual(spel.state, "playing")
        self.assertLess(abs(basis[-1] - start), 40, "terug waar hij was")
        self.assertGreater(min(basis), start - spel.climb(2.0 * spel.reference) - 5)

    # -- stoppen -----------------------------------------------------------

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
        spel, sim = self.warm()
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

    def test_vallend_opvangen_ook_vanuit_stilstaan(self):
        """Wie stopt om te zakken en weer begint, zet af vanuit stilstaan. Die
        eerste sprong is een aanloopje van een paar cm: dat mag de raaf niet
        nog verder laten zakken, anders is weer beginnen een straf."""
        spel, sim = self.warm()
        sim.toggle()
        self.play(spel, sim, 0.3)
        hoogte = spel.bird_y
        self.play_until(spel, sim, lambda s, m: s._falling and s.bird_y > hoogte + 60)
        sim.toggle()
        zetjes = []
        steer = spel.steer

        def bij_landen(flight):
            steer(flight)
            zetjes.append((flight.from_standing, spel.last_climb))
        spel.steer = bij_landen
        self.play(spel, sim, 3.0)
        self.assertEqual(spel.state, "playing")
        self.assertFalse(spel._falling)
        self.assertTrue(zetjes[0][0], "de eerste is vanuit stilstaan")
        self.assertGreaterEqual(zetjes[0][1], 0.0)

    # -- speelbaarheid -----------------------------------------------------

    def speel(self, seed, sturen, seconds=40.0):
        """Een gesimuleerde speler: springt normaal, of stuurt naar het gat."""
        import random
        random.seed(seed)
        spel, sim = self.warm()
        ref = spel.reference
        gespeeld = 0.0
        while spel.state == "playing" and gespeeld < seconds:
            if sturen:
                sim.target_height = self.stuur(spel, sim, ref)
            self.play(spel, sim, 0.25, pipes=True)
            gespeeld += 0.25
        return spel.score

    def stuur(self, spel, sim, ref):
        """Een mens kijkt vooruit naar het volgende gat, en kiest per sprong
        hoe hard: zachter, normaal of harder, zoveel als nodig. De sprong waar
        hij mee bezig is telt nog. Harder dan 1.5 keer normaal of zachter dan
        0.65 keer lukt niet."""
        from jump.layout import BIRD_X, BIRD_R, PIPE_W
        voor = [p for p in spel.pipes if p.x + PIPE_W > BIRD_X - BIRD_R]
        if not voor:
            return ref
        # bij een toren kan hij niets meer doen, dan al naar de volgende
        gat = voor[1] if len(voor) > 1 and voor[0].x - BIRD_X < 80 else voor[0]
        nodig = spel.base_y - spel.flap_px / 2 - gat.gap_y - spel.climb(sim.height)
        keuzes = (0.65, 0.75, 1.0, 1.4, 1.5)
        return ref * min(keuzes, key=lambda f: abs(spel.climb(f * ref) - nodig))

    def test_je_moet_sturen(self):
        """De kern van het spel: je sprong moet ertoe doen. Een raaf die netjes
        in het midden blijft, mag niet vanzelf door de gaten komen, en wie
        stuurt moet ver komen. Met echte spreiding in je sprongen scheelt het
        per potje veel, dus over zes potjes (11 punten is de hele 40 s)."""
        doorspringen = [self.speel(seed, sturen=False) for seed in range(6)]
        sturen = [self.speel(seed, sturen=True) for seed in range(6)]
        self.assertLessEqual(sum(doorspringen) / 6.0, 3)
        self.assertGreaterEqual(sum(sturen) / 6.0, 7)

    def test_zelfde_gedrag_op_30_en_60_fps(self):
        uitkomst = []
        for fps in (30, 60):
            spel, sim = self.game()
            sim.toggle()
            self.play(spel, sim, 12.0, fps=fps)
            sim.target_height = 20.0
            self.play(spel, sim, 4.0, fps=fps)
            uitkomst.append(self.niveau(spel))
        self.assertAlmostEqual(uitkomst[0], uitkomst[1], delta=0.05)


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class PipeLayoutTest(unittest.TestCase):
    """Je spronghoogte verander je maar langzaam, dus het gat mag niet te ver
    verspringen tussen twee pijpen."""

    def gap_y(self, previous, max_step=130, gap=280):
        fake = types.SimpleNamespace(max_gap_step=max_step, gap_margin=50)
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

    def test_de_hele_dag_rond(self):
        """Van ochtend via de nacht weer naar ochtend: elke stand moet tekenen,
        en 's nachts is het echt donker."""
        import pygame
        from jump.theme import get_theme
        theme = get_theme("arcade")
        background = theme.make_background()
        canvas = pygame.Surface((flappy.WIDTH, flappy.HEIGHT))
        for t in range(0, 55, 5):
            theme.set_daytime(float(t))
            theme.draw_sky(canvas, background, 100.0)
            theme.draw_far(canvas, 100.0)
            theme.draw_obstacle(canvas, flappy.Pipe(400, 360, 280))
            theme.draw_ground(canvas, 100.0)
        theme.set_daytime(30.0)
        theme.draw_sky(canvas, background, 0.0)
        self.assertLess(sum(canvas.get_at((640, 20))[:3]), 150)
        self.assertIsNotNone(theme.bird_halo(), "'s nachts geen lichtrand om de raaf")
        theme.set_daytime(0.0)
        self.assertIsNone(theme.bird_halo())

    def test_onbekend_thema_valt_terug(self):
        from jump.theme import get_theme
        self.assertEqual(get_theme("bestaat-niet").name, get_theme("arcade").name)

    def test_vleugelstanden_verschillen(self):
        from jump.theme import get_theme
        import pygame
        frames = get_theme("arcade").make_bird_frames()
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
        spel.daytime = 31.0
        spel.draw()                      # 's nachts
        with mock.patch.object(flappy.time, "monotonic", lambda: spel.clock_now):
            spel.die()
            spel.draw()                  # de klap, met veren en schudden
        self.play(spel, sim, 1.0)
        with mock.patch.object(flappy.time, "monotonic", lambda: spel.clock_now):
            spel.draw()                  # game over


class FakeSounds:
    """Onthoudt wat er klinkt, in plaats van het af te spelen."""

    def __init__(self):
        self.played = []

    def play(self, name):
        self.played.append(name)

    def warmup_note(self, index):
        self.played.append("warmup%d" % index)

    def music_on(self):
        self.played.append("muziek aan")

    def music_off(self, fade_ms=250):
        self.played.append("muziek uit")

    def tick(self):
        pass


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class FeedbackTest(GameTestBase):
    """Wat je hoort en ziet terwijl je springt."""

    def game(self, **control):
        spel, sim = super().game(**control)
        spel.sounds = FakeSounds()
        return spel, sim

    def test_van_muntje_tot_go(self):
        """Opstappen: een muntje, bij elke gemeten sprong een toon hoger, dan
        een akkoordje en 3, 2, 1, GO!"""
        spel, sim = self.game()
        sim.target_height = 11.0
        self.play(spel, sim, 2.0)
        sim.toggle()
        self.play_until(spel, sim, lambda s, _: s.state == "playing", limit=15.0)
        self.play(spel, sim, 4.0)
        played = spel.sounds.played
        self.assertEqual(played[0], "coin")
        self.assertIn("muziek aan", played)
        noten = [p for p in played if p.startswith("warmup")]
        self.assertEqual(noten, ["warmup%d" % i for i in range(len(noten))])
        na_meten = played[played.index("ready"):]
        self.assertEqual([p for p in na_meten if p in ("count", "go")], ["count"] * 3 + ["go"])

    def test_elke_spronghoogte_klinkt_anders(self):
        spel, sim = self.warm()
        spel.sounds.played.clear()
        sim.target_height = spel.reference
        self.play(spel, sim, 2.0)
        self.assertIn("jump", spel.sounds.played)
        spel.sounds.played.clear()
        sim.target_height = spel.reference * 1.4
        self.play(spel, sim, 2.0)
        self.assertIn("jump_high", spel.sounds.played)
        spel.sounds.played.clear()
        sim.target_height = spel.reference * 0.6
        self.play(spel, sim, 2.0)
        self.assertIn("jump_low", spel.sounds.played)

    def test_juichen_al_bij_het_loskomen(self):
        """Bij een duidelijk hardere afzet komt het feestje (fluitje, sterretjes,
        juichkreet) als je de lucht in gaat, en bij het landen niet nog een keer."""
        spel, sim = self.warm()
        gehoord, afzetten = [], []
        spel.sounds.play = lambda name: gehoord.append((spel.clock_now, name))
        on_takeoff = spel.on_takeoff

        def bij_loskomen(takeoff):
            on_takeoff(takeoff)
            afzetten.append((spel.clock_now, spel._takeoff[2] if spel._takeoff else 0.0))
        spel.on_takeoff = bij_loskomen
        kreten = []
        sim.target_height = spel.reference * 2.5
        self.play(spel, sim, 4.0, watch=lambda s: kreten.extend(f[3] for f in s.floaters))
        met_voorschot = [t for t, early in afzetten if early > 0]
        self.assertTrue(met_voorschot, "geen enkel voorschot")
        for t in met_voorschot:
            # het feestje klonk bij het loskomen...
            self.assertIn((t, "jump_super"), gehoord)
            # ...en niet nog eens tot de volgende afzet
            volgende = min([u for u, _ in afzetten if u > t] or [spel.clock_now])
            dubbel = [n for u, n in gehoord if t < u < volgende and n in ("jump_super", "jump_high")]
            self.assertEqual(dubbel, [])
        # een juichkreet, maar niet bij elke sprong
        kreten = sorted(set(kreten))
        self.assertTrue(kreten)
        for a, b in zip(kreten, kreten[1:]):
            self.assertGreaterEqual(b - a, flappy.CHEER_EVERY_S - 1e-6)

    def test_geraakt_is_bonk_en_muziek_uit(self):
        spel, sim = self.warm()
        spel.best = 99
        spel.die()
        self.assertEqual(spel.sounds.played[-2:], ["muziek uit", "gameover"])
        self.assertFalse(spel.new_record)
        self.assertTrue(spel.particles, "geen veren")

    def test_nieuw_record_krijgt_een_fanfare(self):
        spel, sim = self.warm()
        spel.best, spel.score = 3, 4
        spel.die()
        self.assertEqual(spel.sounds.played[-1], "record")
        self.assertTrue(spel.new_record)

    def test_beste_van_vandaag(self):
        """Het record van ooit is voor de meesten onhaalbaar; de beste van
        vandaag niet. Die krijgt ook een fanfare."""
        spel, sim = self.warm()
        spel.best, spel.day, spel.best_today, spel.score = 20, flappy.today(), 2, 5
        spel.die()
        self.assertTrue(spel.new_today)
        self.assertFalse(spel.new_record)
        self.assertEqual(spel.sounds.played[-1], "record")
        self.assertEqual((spel.best, spel.best_today), (20, 5))
        self.assertEqual(self.saved[-1], (20, flappy.today(), 5))

    def test_elk_potje_in_het_logboek(self):
        spel, sim = self.warm()
        self.play(spel, sim, 3.0)
        spel.score = 4
        spel.die()
        self.assertEqual(len(self.logged), 1)
        entry = self.logged[0]
        self.assertEqual(entry["score"], 4)
        self.assertGreater(entry["jumps"], 3)
        self.assertGreater(entry["seconds"], 2.0)
        self.assertAlmostEqual(entry["normal_cm"], spel.reference, delta=0.1)
        self.assertEqual(entry["sensor"], "simulatie")
        import json
        json.dumps(entry)                  # moet als regel in het bestand passen

    def test_niet_beter_dan_vandaag(self):
        spel, sim = self.warm()
        spel.best, spel.day, spel.best_today, spel.score = 20, flappy.today(), 8, 5
        spel.die()
        self.assertFalse(spel.new_today or spel.new_record)
        self.assertEqual(spel.sounds.played[-1], "gameover")
        self.assertEqual(self.saved, [])

    def test_een_nieuwe_dag_begint_bij_nul(self):
        """Het spel draait dagen achter elkaar door op de Pi."""
        spel, sim = self.warm()
        spel.best, spel.day, spel.best_today, spel.score = 20, "2000-01-01", 9, 3
        spel.die()
        self.assertEqual(spel.day, flappy.today())
        self.assertTrue(spel.new_today)
        self.assertEqual(spel.best_today, 3)

    def test_op_het_nippertje(self):
        spel, sim = self.warm()
        pipe = flappy.Pipe(0, 360, 260)
        pipe.closest = 5
        spel.on_score(pipe)
        self.assertIn("phew", spel.sounds.played)
        self.assertEqual(spel.floaters[-1][0], "OEF!")

    def test_effecten_veranderen_het_spel_niet(self):
        """Veren en sterretjes hebben een eigen toeval: anders krijg je andere
        torens zodra er iets rondvliegt."""
        import random
        random.seed(5)
        verwacht = [random.random() for _ in range(3)]
        random.seed(5)
        spel, sim = self.warm()
        random.seed(5)
        spel.die()
        spel.on_score(flappy.Pipe(0, 360, 260))
        self.assertEqual([random.random() for _ in range(3)], verwacht)


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class HighscoreTest(unittest.TestCase):
    def test_bewaren_en_teruglezen(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "highscore.json")
            with mock.patch.object(flappy, "HIGHSCORE_FILE", path):
                self.assertEqual(flappy.load_highscore(), (0, None, 0))
                flappy.save_highscore(12, "2026-09-19", 4)
                self.assertEqual(flappy.load_highscore(), (12, "2026-09-19", 4))

    def test_oud_bestand_zonder_dag(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "highscore.json")
            with open(path, "w") as handle:
                handle.write('{"best": 7}')
            with mock.patch.object(flappy, "HIGHSCORE_FILE", path):
                self.assertEqual(flappy.load_highscore(), (7, None, 0))


@unittest.skipUnless(flappy, "pygame niet geinstalleerd")
class PixelFontTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        pygame.init()
        pygame.display.set_mode((32, 32))

    def test_alle_letters_zijn_even_hoog(self):
        from jump.pixelfont import GLYPHS, GLYPH_H
        for ch, rows in GLYPHS.items():
            self.assertEqual(len(rows), GLYPH_H, ch)
            self.assertEqual(len(set(len(r) for r in rows)), 1, "rij van %r niet even breed" % ch)

    def test_alles_wat_het_spel_zegt_is_te_tekenen(self):
        """Kleine letters en accenten worden gewone hoofdletters; niets valt terug
        op een vraagteken."""
        from jump import pixelfont
        for text in ("jouw normale sprong: 12 cm", "SPRING om opnieuw te spelen",
                     "hoger springen = stijgen", "fps: 60   sprongen/min: 94", "café 3/4 (±)"):
            cleaned = pixelfont._clean(text).replace("±", "")
            for ch in cleaned:
                self.assertIn(ch, pixelfont.GLYPHS, "%r in %r" % (ch, text))
        label = pixelfont.render("OEF!", 4, (255, 255, 255), shadow=(200, 0, 0))
        self.assertEqual(label.get_height(), (7 + 2 + 1) * 4)


class SoundTest(unittest.TestCase):
    """Zonder geluidskaart: alleen of alles gemaakt kan worden."""

    def test_alles_wat_het_spel_afspeelt_bestaat(self):
        import re
        from jump import sound
        with open(flappy.__file__ if flappy else "jump/flappy.py", encoding="utf-8") as handle:
            code = handle.read()
        names = set(re.findall(r'sounds\.play\("(\w+)"\)', code))
        names |= set(re.findall(r'"(record)" if', code)) | {"gameover"}
        made = sound.effects()
        self.assertFalse(names - set(made), "wordt afgespeeld maar bestaat niet")
        for index in range(len(sound.WARMUP_SCALE)):
            self.assertIn("warmup%d" % index, made)

    def test_geluiden_blijven_binnen_bereik(self):
        from jump import sound
        for name, samples in sound.effects().items():
            self.assertTrue(samples, name)
            self.assertLessEqual(max(abs(v) for v in samples), 1.0, name)

    def test_muziek_is_een_hele_loop(self):
        from jump import sound
        music = sound.build_music()
        eighth = int(sound.RATE * 60.0 / sound.BPM / 2.0)
        self.assertEqual(len(music), eighth * 8 * len(sound.PROGRESSION))
        self.assertEqual(sum(length for _, length in sound.MELODY), 8 * len(sound.PROGRESSION))
        self.assertLessEqual(max(abs(v) for v in music), 0.91)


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
