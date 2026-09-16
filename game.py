#!/usr/bin/env python3
"""Start Flappy Raaf.

  python3 game.py                    spelen met de instellingen uit config.json
  python3 game.py --backend keyboard spatiebalk in plaats van de sensor
  python3 game.py --backend gpio     piezo module op een GPIO pin
  python3 game.py --windowed --debug in een venster, met de sensorbalk zichtbaar
"""

import argparse
import platform
import sys

from jump.config import Config
from jump.sensors import create_sensor, make_detector


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Flappy Raaf")
    parser.add_argument("--config", default=None, help="pad naar config.json")
    parser.add_argument("--backend", choices=["keyboard", "gpio", "adc", "auto"],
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

    # Eenmalige vlaggen: persist=False, zodat ze niet in config.json belanden
    # als je later in het spel op S drukt om de drempel te bewaren.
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
    detector = make_detector(config, sensor)
    for note in notes:
        print("  ! %s" % note)
    print("  invoer     : %s" % sensor.describe())
    if detector.impulse_mode and sensor.name == "gpio":
        print("  gevoeligheid: via het potmetertje op de module")
    elif not detector.impulse_mode:
        print("  drempel    : %.3f (pijltjes in het spel om bij te stellen, S om te bewaren)" % detector.threshold)
    print("  cooldown   : %d ms" % int(detector.cooldown * 1000))
    print("  thema      : %s" % config.get("display.theme"))
    print("  toetsen    : spatie = springen, D = meter, F = volledig scherm, Esc = stoppen")
    if forced_window:
        print("  venster    : geen Linux/Pi, dus in een venster gestart (F of --fullscreen)")

    try:
        from jump.flappy import FlappyGame
    except ImportError as error:
        print("\npygame ontbreekt (%s). Draai eerst: bash setup.sh" % error, file=sys.stderr)
        return 1

    try:
        FlappyGame(config, sensor, detector).run()
    except KeyboardInterrupt:
        pass
    finally:
        sensor.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
