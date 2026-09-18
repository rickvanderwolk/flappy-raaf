#!/usr/bin/env python3
"""De sensor live uitlezen, zonder het spel te starten.

  python3 monitor.py                 het doek, en per sprong hoe hoog
  python3 monitor.py --backend sim   met de gesimuleerde springer (spatie, + en -)

Stoppen met Ctrl-C. Draait het spel als service, stop dat dan eerst: de
sensor kan maar door een programma tegelijk gebruikt worden.
"""

import argparse
import sys
import time

from jump.bounce import Flight, make_tracker
from jump.config import Config
from jump.height import JumpModel, median
from jump.sensors import create_sensor

CLEAR = "\033[2K\r"


def bar(value, scale, width=30, marker=None):
    scale = max(scale, 1e-6)
    filled = int(round(width * max(0.0, min(1.0, value / scale))))
    cells = ["#" if i < filled else "-" for i in range(width)]
    if marker is not None:
        pos = int(round(width * min(1.0, marker / scale)))
        cells[max(0, min(width - 1, pos))] = "|"
    return "[" + "".join(cells) + "]"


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
    print("Live meter - spring maar. Stoppen met Ctrl-C.\n")
    sensor = make_sensor(config, backend)
    tracker = make_tracker(config)
    model = JumpModel(height_range=config.get("control.height_range", 2.0))
    print("  per sprong: hoe hoog (uit de vluchttijd). Daarop stuurt de raaf.")
    print("  'voorspeld' is wat hij op het diepste punt van de afzet al dacht; dat")
    print("  gebruikt alleen control.mode level met predict aan.\n")

    flights = []
    errors = []            # voorspeld uit de diepte, min gemeten
    speed_errors = []      # voorspeld uit de afzetsnelheid, min gemeten
    prediction = None
    last_draw = 0.0
    try:
        while not wants_quit(sensor):
            for event in tracker.feed(sensor.drain()):
                if not isinstance(event, Flight):
                    prediction = model.predict(event.depth)
                    continue
                flights.append(event)
                line = "  sprong %-3d %4.0f cm hoog   vlucht %.2fs   afzet %4.1f cm diep" % (
                    len(flights), event.height, event.duration, event.depth)
                if prediction is not None:
                    errors.append(prediction - event.height)
                    line += "   voorspeld %3.0f cm" % prediction
                if event.speed:
                    line += "   afzet %3.0f cm/s" % event.speed
                    fit = speed_fit(flights[:-1])
                    if fit is not None:
                        guess = fit * event.speed ** 2
                        speed_errors.append(guess - event.height)
                        line += " -> %3.0f cm" % guess
                sys.stdout.write(CLEAR + line + "\n")
                model.learn(event)
                prediction = None

            now = time.monotonic()
            if now - last_draw >= 0.05 and sensor.problem:
                last_draw = now
                sys.stdout.write(CLEAR + "  ! " + sensor.problem)
                sys.stdout.flush()
            elif now - last_draw >= 0.05:
                last_draw = now
                afstand = "  -  " if sensor.distance is None else "%5.1f" % sensor.distance
                line = "%s diepte %5.1f cm  doek %s cm  %s  mislukt %d/%d" % (
                    bar(tracker.depth, 40.0, marker=tracker.min_bounce_cm), tracker.depth,
                    afstand, "OP DOEK" if tracker.on_mat else "vrij   ",
                    sensor.misses, sensor.pings)
                sys.stdout.write(CLEAR + line)
                sys.stdout.flush()
            time.sleep(0.005)
    except KeyboardInterrupt:
        pass
    finally:
        sensor.stop()
        summary(flights, errors, speed_errors, model, sensor, tracker)


def speed_fit(flights):
    """Van afzetsnelheid naar spronghoogte: h = a * v^2, a geleerd uit je sprongen.

    Voor een vrije worp is a = 1/2g. Het doek laat je net wat anders los dan
    het midden van het doek beweegt, dus we leren a liever dan hem aan te nemen.
    """
    ratios = [f.height / f.speed ** 2 for f in flights if f.speed and f.height >= 3.0]
    return median(ratios) if len(ratios) >= 2 else None


def summary(flights, errors, speed_errors, model, sensor, tracker):
    print("\n\nKlaar. %d sprongen gezien." % len(flights))
    if sensor.pings:
        share = 100.0 * sensor.misses / sensor.pings
        print("  mislukte metingen: %d van %d (%.0f%%)" % (sensor.misses, sensor.pings, share))
        if share > 10:
            print("  Dat is veel. Ligt de sensor recht onder het doek, en is ECHO goed")
            print("  aangesloten via de spanningsdeler?")
    if tracker.spikes or tracker.rejected:
        print("  weggegooid: %d uitschieters, %d sprongen die niet konden kloppen"
              % (tracker.spikes, tracker.rejected))
    heights = [f.height for f in flights]
    if len(heights) < 3:
        return
    print("  spronghoogte: meestal %.0f cm, van %.0f tot %.0f cm"
          % (median(heights), min(heights), max(heights)))
    if model.spring is not None:
        print("  veer van het doek voor jou: c = %.3f per cm" % model.spring)
    if len(errors) >= 3:
        # De eerste paar voorspellingen zijn nog op weinig geleerd
        rest = [abs(e) for e in errors[2:]] or [abs(e) for e in errors]
        miss = median(rest)
        print("  voorspelling op het diepste punt: meestal %.0f cm ernaast (%.0f%%)"
              % (miss, 100.0 * miss / max(1.0, median(heights))))
        if miss > 0.25 * median(heights):
            print("  Dat is te grof om op te sturen. Voor control.mode level: zet")
            print("  control.predict op false. Flap stuurt altijd op de echte hoogte.")
    if len(speed_errors) >= 3:
        rest = [abs(e) for e in speed_errors[2:]] or [abs(e) for e in speed_errors]
        miss = median(rest)
        print("  voorspelling uit de afzetsnelheid: meestal %.0f cm ernaast (%.0f%%)"
              % (miss, 100.0 * miss / max(1.0, median(heights))))
        if miss <= 0.15 * median(heights):
            print("  Dat is nauwkeurig genoeg om de raaf al bij het loskomen te laten")
            print("  reageren, in plaats van pas als je langer in de lucht hangt dan normaal.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sensor live uitlezen")
    parser.add_argument("--config", default=None)
    parser.add_argument("--backend", choices=["ultrasonic", "sim"])
    args = parser.parse_args(argv)
    live(Config.load(args.config), args.backend)
    return 0


if __name__ == "__main__":
    sys.exit(main())
