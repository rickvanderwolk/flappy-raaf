#!/bin/bash
# Installatie voor Flappy Raaf.
# Werkt op de Raspberry Pi en op een Mac/Linux werkplek (daar wordt het
# Pi-specifieke deel overgeslagen).

set -e

cd "$(dirname "$0")"

echo "Flappy Raaf - installatie"
echo "========================="

IS_PI=0
if [ -f /proc/device-tree/model ] && grep -qi raspberry /proc/device-tree/model 2>/dev/null; then
    IS_PI=1
fi

VENV_ARGS=""

if [ "$IS_PI" = "1" ]; then
    echo ""
    echo "Raspberry Pi gedetecteerd: $(tr -d '\0' < /proc/device-tree/model)"
    echo ""
    echo "Systeem packages installeren..."
    sudo apt-get update
    # python3-pygame komt hier bewust uit apt en niet uit pip. De pip-wheel
    # levert zijn eigen SDL mee, gebouwd voor X11 en Wayland, zonder de
    # kmsdrm-backend. Op een Pi zonder desktop faalt die met
    # "kmsdrm not available" en blijft je scherm zwart. De apt-versie linkt
    # tegen de SDL van het systeem, en die heeft kmsdrm wel.
    # De Mesa EGL/GBM stack staat NIET op een Lite-installatie; die komt daar
    # normaal met de desktop mee. Zonder libgl1-mesa-dri is er geen v3d-driver
    # en faalt SDL met "EGL not initialized", ook al is kmsdrm gewoon aanwezig.
    sudo apt-get install -y \
        python3-dev python3-venv python3-pip \
        python3-pygame \
        libgl1-mesa-dri libegl1 libgles2 libgbm1 \
        python3-gpiozero python3-lgpio python3-spidev
    # De venv mag bij de apt-versies van pygame/gpiozero/lgpio/spidev kunnen
    VENV_ARGS="--system-site-packages"
else
    echo ""
    echo "Geen Raspberry Pi: alleen pygame wordt geinstalleerd (toetsenbord-modus)."
fi

echo ""
echo "Virtual environment maken..."
python3 -m venv $VENV_ARGS venv
# shellcheck disable=SC1091
source venv/bin/activate

echo ""
echo "Python packages installeren..."
pip install --upgrade pip >/dev/null

# pygame en pygame-ce delen dezelfde "pygame" map. Staan ze allebei
# geinstalleerd, dan krijg je een half-om-half installatie die op rare
# manieren stukgaat. Dus eerst allebei weg, daarna schoon opnieuw.
pip uninstall -y pygame pygame-ce >/dev/null 2>&1 || true

if [ "$IS_PI" = "1" ]; then
    # Alles uit requirements.txt behalve pygame; die staat er al via apt.
    # Zou pip hem hier alsnog in de venv zetten, dan schaduwt hij de
    # apt-versie en ben je je kmsdrm weer kwijt.
    REST=$(grep -v -E '^[[:space:]]*(#|$)' requirements.txt | grep -v -i '^pygame' || true)
    if [ -n "$REST" ]; then
        echo "$REST" | pip install -r /dev/stdin
    else
        echo "  pygame komt uit apt, verder heeft pip hier niets te doen."
    fi
else
    pip install -r requirements.txt
fi

# Draait pygame hier echt? Alleen "import pygame" is niet genoeg: op sommige
# nieuwe Python-versies (o.a. 3.14) ontbreekt de font-module. Daarom een echte
# proef: venster openen en tekst renderen.
check_pygame() {
    PYGAME_HIDE_SUPPORT_PROMPT=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
        python - >/dev/null 2>&1 <<'PYCHECK'
import pygame
pygame.init()
pygame.display.set_mode((32, 32))
pygame.font.Font(None, 20).render("x", True, (0, 0, 0))
PYCHECK
}

# Waar komt pygame vandaan en tegen welke SDL is hij gelinkt? Dat verschil
# bepaalt op de Pi of je straks beeld hebt.
pygame_info() {
    PYGAME_HIDE_SUPPORT_PROMPT=1 python - 2>/dev/null <<'PYINFO'
import pygame
print(pygame.__file__)
print("%d.%d.%d" % pygame.get_sdl_version())
PYINFO
}

# De echte proef voor een Pi zonder desktop: kan SDL rechtstreeks naar het
# scherm tekenen? De dummy-check hierboven slaagt namelijk altijd, ook als
# kmsdrm helemaal niet in de SDL-build zit.
probe_kmsdrm() {
    PYGAME_HIDE_SUPPORT_PROMPT=1 SDL_VIDEODRIVER=kmsdrm SDL_AUDIODRIVER=dummy \
        SDL_RENDER_DRIVER=opengles2 SDL_FRAMEBUFFER_ACCELERATION=opengles2 \
        python - 2>&1 <<'PYKMS'
import pygame
from jump.layout import WIDTH, HEIGHT
try:
    pygame.init()
    # Zelfde vlaggen als setup_display in jump/flappy.py, anders keur je een
    # route goed die het spel niet neemt.
    pygame.display.set_mode((WIDTH, HEIGHT), pygame.SCALED | pygame.FULLSCREEN)
except Exception as exc:
    print("FAIL %s" % exc)
else:
    print("OK %s" % pygame.display.get_driver())
PYKMS
}

echo ""
echo "pygame controleren..."
if check_pygame; then
    echo "  pygame werkt."
elif [ "$IS_PI" = "1" ]; then
    echo "  pygame uit apt werkt niet. Probeer:"
    echo "    sudo apt install --reinstall python3-pygame"
    echo "  (op de Pi bewust geen pip-versie installeren: die kan geen kmsdrm)"
    exit 1
else
    echo "  pygame werkt niet op deze Python, overstappen op pygame-ce..."
    echo "  (dezelfde library, je blijft gewoon 'import pygame' gebruiken)"
    pip uninstall -y pygame pygame-ce >/dev/null 2>&1 || true
    pip install pygame-ce
    if check_pygame; then
        echo "  pygame-ce werkt."
    else
        echo "  Lukt nog steeds niet. Probeer een oudere Python (3.11 of 3.12)."
        exit 1
    fi
fi

if [ "$IS_PI" = "1" ]; then
    echo ""
    echo "Beeld controleren (tekenen zonder desktop)..."
    PYGAME_PATH=$(pygame_info | head -1)
    SDL_VERSION=$(pygame_info | tail -1)
    echo "  pygame: $PYGAME_PATH"
    echo "  SDL:    $SDL_VERSION"

    case "$PYGAME_PATH" in
        /usr/lib/python3*)
            ;;
        *)
            echo ""
            echo "  LET OP: dit is niet de pygame uit apt maar die uit pip."
            echo "  Die levert zijn eigen SDL mee zonder kmsdrm; je scherm blijft zwart."
            echo "  Oplossen met:"
            echo "    sudo apt install -y python3-pygame"
            echo "    source venv/bin/activate && pip uninstall -y pygame pygame-ce"
            ;;
    esac

    KMSDRM=$(probe_kmsdrm | tail -1)
    case "$KMSDRM" in
        OK*)
            echo "  kmsdrm werkt: het spel tekent rechtstreeks naar het scherm."
            ;;
        *"not available"*)
            echo "  kmsdrm ONTBREEKT in deze SDL-build. Zie de tip hierboven."
            ;;
        *)
            echo "  kmsdrm kon nu niet openen:"
            echo "    ${KMSDRM#FAIL }"
            echo "  Hangt er geen scherm aan, dan is dit normaal en klopt alles."
            echo "  Zo niet, dan zit je user waarschijnlijk niet in de juiste groepen:"
            echo "    sudo usermod -aG video,render,input $(whoami)"
            echo "  (daarna uitloggen en opnieuw inloggen)"
            ;;
    esac
fi

echo ""
echo "Tests draaien..."
python tests.py 2>&1 | tail -3

if [ "$IS_PI" = "1" ]; then
    echo ""
    echo "SPI controleren (alleen nodig voor de analoge ADC-variant)..."
    if [ -e /dev/spidev0.0 ]; then
        echo "  SPI staat aan."
    else
        echo "  SPI staat uit. Alleen nodig bij een MCP3008:"
        echo "    sudo raspi-config nonint do_spi 0 && sudo reboot"
    fi

    echo ""
    read -r -p "Autostart bij opstarten instellen (systemd service)? [j/N] " ANSWER
    if [[ "$ANSWER" =~ ^[jJyY] ]]; then
        CURRENT_USER=$(whoami)
        INSTALL_DIR=$(pwd)
        HOME_DIR=$(eval echo "~$CURRENT_USER")
        sed -e "s|{{USER}}|$CURRENT_USER|g" \
            -e "s|{{INSTALL_DIR}}|$INSTALL_DIR|g" \
            -e "s|{{HOME_DIR}}|$HOME_DIR|g" \
            trampoline-game.service.template > trampoline-game.service
        sudo cp trampoline-game.service /etc/systemd/system/
        sudo systemctl daemon-reload
        sudo systemctl enable trampoline-game.service
        echo "  Service staat aan. Starten: sudo systemctl start trampoline-game"
        echo "  Logs: journalctl -u trampoline-game -f"
    else
        echo "  Overgeslagen. Later alsnog: bash setup.sh"
    fi
fi

echo ""
echo "Klaar."
echo ""
echo "------------------------------------------------------------"
echo "Spelen (toetsenbord):     ./start.sh"
echo "Spelen in een venster:    ./start.sh --windowed --debug"
echo "Sensor testen:            ./start.sh --monitor"
echo "Sensor kalibreren:        ./start.sh --calibrate"
echo ""
echo "Wisselen naar de sensor: zet in config.json"
echo '  "input": { "backend": "gpio" }        piezo module met DO pin'
echo '  "input": { "backend": "adc" }         analoge piezo via MCP3008'
echo "Of eenmalig:              ./start.sh --backend gpio"
echo "------------------------------------------------------------"
