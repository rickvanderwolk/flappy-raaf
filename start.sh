#!/bin/bash
# Start Flappy Raaf.
#
#   ./start.sh                    spelen met de instellingen uit config.json
#   ./start.sh --backend gpio     eenmalig de piezo module gebruiken
#   ./start.sh --windowed --debug in een venster, met de sensorbalk erbij
#   ./start.sh --monitor          sensor live uitlezen, zonder spel
#   ./start.sh --calibrate        drempel automatisch bepalen
#   ./start.sh --tempo 1.2        spel afstemmen op 1.2s per trampolinesprong

set -e

cd "$(dirname "$0")"

if [ ! -d venv ]; then
    echo "Geen venv gevonden. Draai eerst: bash setup.sh"
    exit 1
fi

# shellcheck disable=SC1091
source venv/bin/activate

SCRIPT=game.py
ARGS=()
for arg in "$@"; do
    case "$arg" in
        --monitor)
            SCRIPT=monitor.py
            ;;
        --calibrate)
            SCRIPT=monitor.py
            ARGS+=("--calibrate")
            ;;
        --tempo)
            SCRIPT=monitor.py
            ARGS+=("--tempo")
            ;;
        *)
            ARGS+=("$arg")
            ;;
    esac
done

# Op een Linux-console zonder desktop (de Pi dus) laat SDL rechtstreeks naar
# het scherm tekenen in plaats van een X-server te zoeken. Alleen daar: op
# macOS bestaat kmsdrm niet, en dan start er niets meer op.
if [ "$SCRIPT" = "game.py" ] \
   && [ "$(uname -s)" = "Linux" ] \
   && [ -d /dev/dri ] \
   && [ -z "$DISPLAY" ] && [ -z "$WAYLAND_DISPLAY" ]; then
    export SDL_VIDEODRIVER="${SDL_VIDEODRIVER:-kmsdrm}"
    # De kmsdrm-backend krijgt pixels alleen via een SDL_Renderer naar een
    # GBM-buffer. Valt SDL daarbij terug op de *software* renderer, dan komt er
    # nooit iets op het scherm: geen foutmelding, juiste resolutie, gewoon
    # zwart. Dus expliciet GLES vragen; op een Pi is dat er altijd (V3D/Mesa).
    #
    # Het zijn er twee, want SDL heeft twee routes en elk luistert naar zijn
    # eigen variabele. Het spel opent met pygame.SCALED en vraagt daarmee zelf
    # een renderer aan -> SDL_RENDER_DRIVER. Zonder SCALED maakt SDL er intern
    # stiekem een aan -> SDL_FRAMEBUFFER_ACCELERATION. Ze allebei zetten scheelt
    # een half uur zoeken als er ooit iets aan setup_display verandert.
    export SDL_RENDER_DRIVER="${SDL_RENDER_DRIVER:-opengles2}"
    export SDL_FRAMEBUFFER_ACCELERATION="${SDL_FRAMEBUFFER_ACCELERATION:-opengles2}"
fi

exec python "$SCRIPT" "${ARGS[@]}"
