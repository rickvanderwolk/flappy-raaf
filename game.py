#!/usr/bin/env python3
"""Start Flappy Raaf.

  python3 game.py                    spelen met de instellingen uit config.json
  python3 game.py --backend sim      gesimuleerde springer (spatie en pijltjes)
  python3 game.py --windowed --debug in een venster, met de meter zichtbaar
"""

import argparse
import platform
import sys

from jump.bounce import make_tracker
from jump.config import Config
from jump.sensors import create_sensor


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Flappy Raaf")
    parser.add_argument("--config", default=None, help="pad naar config.json")
    parser.add_argument("--backend", choices=["ultrasonic", "sim"],
                        help="overschrijft input.backend uit de config")
    parser.add_argument("--windowed", action="store_true", help="niet fullscreen")
    parser.add_argument("--fullscreen", action="store_true", help="forceer fullscreen")
    parser.add_argument("--theme", choices=["ravenstein-dag", "ravenstein", "klassiek"],
                        help="uiterlijk; overschrijft display.theme uit de config")
    parser.add_argument("--debug", action="store_true", help="start met de debug overlay aan")
    parser.add_argument("--no-sound", action="store_true", help="geluid uit")
    parser.add_argument("--sound", choices=["trampoline", "piep"],
                        help="welke geluidjes; overschrijft sound.style")
    parser.add_argument("--fps", type=int, default=None, help="framerate (standaard 60)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    config = Config.load(args.config)

    # Eenmalige vlaggen: persist=False, zodat ze nooit per ongeluk in
    # config.json belanden als die later wordt opgeslagen.
    if args.windowed:
        config.set("display.fullscreen", False, persist=False)
    if args.fullscreen:
        config.set("display.fullscreen", True, persist=False)
    if args.theme:
        config.set("display.theme", args.theme, persist=False)
    if args.debug:
        config.set("display.show_debug", True, persist=False)
    if args.no_sound:
        config.set("sound.enabled", False, persist=False)
    if args.sound:
        config.set("sound.style", args.sound, persist=False)
    if args.fps:
        config.set("display.fps", args.fps, persist=False)

    # Fullscreen is bedoeld voor de Pi aan een beeldscherm. Op een werkplek
    # (Mac/Windows) is een venster handiger, anders verdwijnt het spel achter
    # of naast je terminal.
    on_pi = platform.system() == "Linux"
    forced_window = False
    if config.get("display.fullscreen") and not on_pi and not args.fullscreen:
        config.set("display.fullscreen", False, persist=False)
        forced_window = True

    print("Flappy Raaf")
    sensor, notes = create_sensor(config, backend=args.backend, keyboard_source="pygame")
    tracker = make_tracker(config)
    for note in notes:
        print("  ! %s" % note)
    print("  invoer     : %s" % sensor.describe())
    print("  landing    : doek %.1f cm dieper dan in rust (contact vanaf %.1f cm)"
          % (tracker.min_bounce_cm, tracker.contact_cm))
    if config.get("control.mode", "flap") == "level":
        besturing = "level, %s" % ("op het diepste punt voorspellen" if config.get("control.predict", True)
                                   else "op de gemeten sprong")
    else:
        besturing = "flap: elke sprong een wipje, harder is stijgen, zachter is zakken"
    print("  besturing  : %s" % besturing)
    print("  thema      : %s" % config.get("display.theme"))
    print("  toetsen    : D = meter, F = volledig scherm, Esc = stoppen")
    if forced_window:
        print("  venster    : geen Linux/Pi, dus in een venster gestart (F of --fullscreen)")

    try:
        from jump.flappy import FlappyGame
    except ImportError as error:
        print("\npygame ontbreekt (%s). Draai eerst: bash setup.sh" % error, file=sys.stderr)
        return 1

    try:
        FlappyGame(config, sensor, tracker).run()
    except KeyboardInterrupt:
        pass
    finally:
        sensor.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
