#!/usr/bin/env python3
"""Sensor uitlezen en instellen, zonder het spel te starten.

  python3 monitor.py                 live meter: zie of elke sprong wordt gezien
  python3 monitor.py --calibrate     meet ruis en sprongen, schrijft de drempel
                                     naar config.json
  python3 monitor.py --backend gpio  backend forceren

Stoppen met q of Ctrl-C.
"""

import argparse
import sys
import time

from jump.config import Config
from jump.sensors import create_sensor, make_detector
from jump.tempo import (cooldown_advice, diagnose, player_cycle,
                        settings_for_player, tempo_settings)

CLEAR = "\033[2K\r"


def bar(value, scale, width=42, marker=None):
    scale = max(scale, 1e-6)
    filled = int(round(width * min(1.0, value / scale)))
    cells = ["#" if i < filled else "-" for i in range(width)]
    if marker is not None:
        pos = int(round(width * min(1.0, marker / scale)))
        pos = max(0, min(width - 1, pos))
        cells[pos] = "|"
    return "[" + "".join(cells) + "]"


def suggest_tempo(config, intervals):
    """Stel het speltempo voor op basis van gemeten sprongritme."""
    if len(list(intervals)) < 4:
        return
    median = player_cycle(intervals)
    if median is None:
        return
    settings = settings_for_player(median, config.get("game.arc_height", 97.0),
                                   config.get("game.tempo_bias", 1.15))
    print("\n  Jouw sprongritme is ongeveer %.2fs per sprong." % median)
    print("  Daar hoort bij:")
    for key, value in settings.items():
        print("    %-22s %5d   (nu: %d)" % (key, value, config.get(key)))
    if input("  speltempo hierop afstemmen? [J/n] ").strip().lower() in ("", "j", "ja", "y"):
        for key, value in settings.items():
            config.set(key, value)
        print("  opgeslagen in %s" % config.save())


def apply_tempo(config, cycle_seconds):
    settings = tempo_settings(cycle_seconds, config.get("game.arc_height", 97.0))
    for key, value in settings.items():
        config.set(key, value)
    path = config.save()
    print("Speltempo afgestemd op %.2fs per sprong:" % float(cycle_seconds))
    for key, value in settings.items():
        print("  %-22s %5d" % (key, value))
    print("Opgeslagen in %s" % path)


def make_sensor(config, backend, verbose=True):
    sensor, notes = create_sensor(config, backend=backend, keyboard_source="stdin")
    if verbose:
        for note in notes:
            print("  ! %s" % note)
        print("  invoer: %s" % sensor.describe())
    return sensor


def wants_quit(sensor):
    return getattr(sensor, "last_key", None) in ("q", "\x03")


def live(config, backend):
    print("Live meter - spring maar. Stoppen met q of Ctrl-C.\n")
    sensor = make_sensor(config, backend)
    detector = make_detector(config, sensor)
    print()

    count = 0
    previous = None
    last_draw = 0.0
    intervals = []
    try:
        while not wants_quit(sensor):
            now = time.monotonic()
            for hit in detector.feed(sensor.drain()):
                count += 1
                if previous is not None:
                    intervals.append(hit.t - previous)
                interval = "" if previous is None else "  interval %.2fs" % intervals[-1]
                previous = hit.t
                sys.stdout.write(CLEAR + "  SPRONG %-4d kracht %.2f  niveau %.3f%s\n"
                                 % (count, hit.strength, hit.level, interval))
                sys.stdout.flush()

            detector.decay_peak(now - last_draw if last_draw else 0.0)
            if now - last_draw >= 0.05:
                last_draw = now
                since = now - detector.last_hit_t
                if detector.impulse_mode:
                    meter = "[TIK]" if since < 0.25 else "[   ]"
                    line = "%s  sprongen %-4d  per minuut %.0f" % (meter, count, detector.hits_per_minute())
                    raw = getattr(sensor, "read_raw", lambda: None)()
                    if raw is not None:
                        # ruwe pinstand erbij: zo zie je of de bedrading klopt,
                        # ook als er nog geen enkele tik doorkomt
                        line += "   pin %s" % ("HOOG" if raw else "laag")
                else:
                    scale = max(0.05, detector.threshold * 2.5, detector.peak * 1.1)
                    line = "%s %.3f  drempel %.3f  piek %.3f  sprongen %d" % (
                        bar(detector.level, scale, marker=detector.threshold),
                        detector.level, detector.threshold, detector.peak, count)
                sys.stdout.write(CLEAR + line)
                sys.stdout.flush()
            time.sleep(0.005)
    except KeyboardInterrupt:
        pass
    finally:
        sensor.stop()
        print("\n\nKlaar. %d sprongen gezien." % count)
        if sensor.name != "toetsenbord":
            suggest_tempo(config, intervals)


def collect(sensor, seconds, label):
    """Verzamel ruwe metingen gedurende N seconden met een aftelling."""
    samples = []
    end = time.monotonic() + seconds
    while True:
        remaining = end - time.monotonic()
        if remaining <= 0:
            break
        samples.extend(sensor.drain())
        sys.stdout.write(CLEAR + "  %s  nog %.0fs" % (label, remaining + 0.5))
        sys.stdout.flush()
        time.sleep(0.02)
    samples.extend(sensor.drain())
    sys.stdout.write(CLEAR)
    sys.stdout.flush()
    return samples


def calibrate_impulse(sensor, config, seconds):
    print("\nDeze module heeft een digitale uitgang: de drempel zit in het")
    print("potmetertje op het printje zelf, niet in de software.\n")
    print("Draai bij twijfel liever te GEVOELIG dan te ongevoelig.")
    print("Een gemiste landing is definitief weg en kost je een vleugelslag op")
    print("precies het verkeerde moment. Een dubbele tik gooit de cooldown weg.")
    print("Te ver is: tikken terwijl je in de lucht hangt. Die komen langs de")
    print("cooldown heen en zetten de klok opnieuw, waarna je echte landing")
    print("alsnog sneuvelt. Stil op het doek staan hoort niets te geven.\n")

    detector = make_detector(config, sensor)
    counts = []
    previous = None
    end = time.monotonic() + seconds
    print("  spring rustig door gedurende %ds...\n" % seconds)
    while time.monotonic() < end and not wants_quit(sensor):
        for hit in detector.feed(sensor.drain()):
            interval = None if previous is None else hit.t - previous
            previous = hit.t
            counts.append(interval)
            note = "" if interval is None else "  interval %.2fs" % interval
            if interval is not None and interval < 0.35:
                note += "   <- kort (spook of snelle sprong, zie de uitslag)"
            sys.stdout.write(CLEAR + "  tik %-3d%s\n" % (len(counts), note))
            sys.stdout.flush()
        time.sleep(0.01)

    intervals = [i for i in counts if i is not None]
    print("\n  %d tikken gezien." % len(counts))
    if not intervals:
        return

    uitslag = diagnose(intervals)
    ritme = uitslag["ritme"]
    if not ritme:
        print("  Te weinig bruikbare sprongen om iets te zeggen. Nog eens proberen.")
        return

    spoken, snel = uitslag["spoken"], uitslag["snel"]
    print("  ritme %.2fs   kortste interval %.2fs   gemiddeld %.2fs"
          % (ritme, min(intervals), sum(intervals) / len(intervals)))
    print()
    print("  %-28s %d" % ("echte landingen op de maat", uitslag["normaal"]))
    print("  %-28s %d   %s" % ("snelle sprongen", len(snel),
                               "(klein en snel, bijv. na een pauze - echt)" if snel else ""))
    print("  %-28s %d   %s" % ("spooktikken", len(spoken),
                               "(tik binnen een tel - TE GEVOELIG)" if spoken else ""))
    print("  %-28s %d   %s" % ("gaten in het ritme", uitslag["gemist"],
                               "(gemiste landing, of je stond even stil)" if uitslag["gemist"] else ""))
    print("  %-28s %d" % ("pauzes", uitslag["pauzes"]))
    print()

    deel_spoken = len(spoken) / max(1, len(intervals))
    if deel_spoken >= 0.10:
        print("  OORDEEL: te gevoelig. Potmetertje een klein stukje terug.")
    elif uitslag["gemist"] >= max(3, 0.20 * len(intervals)) and not spoken:
        print("  OORDEEL: mogelijk te ongevoelig - tenzij die gaten je eigen")
        print("  pauzes waren. Bounce dan nog eens 20s onafgebroken door; blijven")
        print("  de gaten, draai het potmetertje dan gevoeliger.")
    else:
        print("  OORDEEL: goed afgesteld. Niet aan draaien.")

    ratio, uitleg = cooldown_advice(uitslag)
    print("  %s" % uitleg)
    if ratio is not None:
        print("\n  -> detection.cooldown_ratio op %.2f" % ratio)
        if input("  opslaan in config.json? [j/N] ").strip().lower().startswith("j"):
            config.set("detection.cooldown_ratio", ratio)
            print("  opgeslagen in %s" % config.save())

    suggest_tempo(config, intervals)


def calibrate_continuous(sensor, config, jumps):
    print("\nStap 1 van 2: even helemaal stil, ik meet de ruis.")
    time.sleep(1.0)
    sensor.drain()
    quiet = collect(sensor, 5.0, "meten (niet aanraken)")
    if len(quiet) < 20:
        print("  Geen metingen binnengekregen. Check de bedrading van de ADC.")
        return

    values = [s.value for s in quiet]
    baseline = sum(values) / len(values)
    noise = sorted(abs(v - baseline) for v in values)
    noise_max = noise[-1]
    noise_p99 = noise[int(len(noise) * 0.99) - 1]
    print("  nullijn %.3f   ruis max %.3f (p99 %.3f)" % (baseline, noise_max, noise_p99))

    print("\nStap 2 van 2: spring nu %d keer, rustig achter elkaar." % jumps)
    time.sleep(1.0)
    sensor.drain()
    active = collect(sensor, 15.0, "springen maar")

    provisional = max(noise_max * 1.8, 0.01)
    peaks = []
    intervals = []
    peak = 0.0
    peak_until = 0.0
    last = -1e9
    for sample in active:
        level = abs(sample.value - baseline)
        if sample.t < peak_until:
            peak = max(peak, level)
            continue
        if peak:
            peaks.append(peak)
            peak = 0.0
        if level >= provisional and (sample.t - last) > 0.25:
            if last > -1e8:
                intervals.append(sample.t - last)
            last = sample.t
            peak = level
            peak_until = sample.t + 0.08
    if peak:
        peaks.append(peak)

    if not peaks:
        print("\n  Geen sprongen gezien. Zit de piezo goed vast op de trampoline?")
        return

    peaks.sort()
    smallest = peaks[0]
    print("\n  %d sprongen gezien, zwakste piek %.3f, sterkste %.3f"
          % (len(peaks), smallest, peaks[-1]))

    threshold = max(noise_max * 2.5, smallest * 0.4)
    threshold = max(0.005, min(0.9, threshold))
    if threshold > smallest * 0.8:
        print("  Let op: de ruis ligt dicht bij het signaal. Plak de sensor dichter")
        print("  bij het springvlak of gebruik een hogere versterking.")
    release = round(threshold * 0.4, 4)
    strength_max = round(min(1.0, peaks[-1] * 1.1), 4)
    threshold = round(threshold, 4)

    print("\n  voorstel: threshold %.4f   release %.4f   strength_max %.4f"
          % (threshold, release, strength_max))
    if input("  opslaan in config.json? [J/n] ").strip().lower() in ("", "j", "ja", "y"):
        config.set("detection.threshold", threshold)
        config.set("detection.release", release)
        config.set("detection.strength_max", strength_max)
        print("  opgeslagen in %s" % config.save())
    else:
        print("  niet opgeslagen.")
    suggest_tempo(config, intervals)


def calibrate(config, backend, jumps):
    print("Kalibratie\n")
    sensor = make_sensor(config, backend)
    try:
        if sensor.continuous:
            calibrate_continuous(sensor, config, jumps)
        else:
            calibrate_impulse(sensor, config, 20)
    except KeyboardInterrupt:
        print("\nAfgebroken.")
    finally:
        sensor.stop()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sensor meter en kalibratie")
    parser.add_argument("--config", default=None)
    parser.add_argument("--backend", choices=["keyboard", "gpio", "adc", "auto"])
    parser.add_argument("--calibrate", action="store_true", help="drempel automatisch bepalen")
    parser.add_argument("--jumps", type=int, default=5, help="aantal sprongen tijdens kalibratie")
    parser.add_argument("--tempo", type=float, metavar="SECONDEN",
                        help="stem het spel af op dit sprongritme, bijv. --tempo 1.2")
    args = parser.parse_args(argv)

    config = Config.load(args.config)
    if args.tempo:
        apply_tempo(config, args.tempo)
    elif args.calibrate:
        calibrate(config, args.backend, args.jumps)
    else:
        live(config, args.backend)
    return 0


if __name__ == "__main__":
    sys.exit(main())
