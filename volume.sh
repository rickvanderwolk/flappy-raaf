#!/bin/bash
# Zet alle afspeelregelaars open en bewaar de stand.
#
# Op een Lite-installatie is dit kaal ALSA. Welke regelaar er is verschilt per
# uitgang: bij de koptelefoonaansluiting heet hij vaak "PCM" of "Master", en bij
# HDMI is er soms helemaal geen regelaar omdat het volume dan in je scherm zit.
# Daarom niet een vaste naam maar gewoon alles wat er is.
#
#   bash volume.sh          alle kaarten
#   bash volume.sh 1        alleen kaart 1

set -u

kaarten=${1:-$(aplay -l 2>/dev/null | sed -n 's/^card \([0-9]\+\).*/\1/p' | sort -u)}
if [ -z "$kaarten" ]; then
    echo "Geen geluidskaart gevonden (aplay -l geeft niets)."
    exit 1
fi

gevonden=0
for kaart in $kaarten; do
    regelaars=$(amixer -c "$kaart" scontrols 2>/dev/null |
                sed -n "s/.*'\(.*\)',0/\1/p")
    naam=$(amixer -c "$kaart" info 2>/dev/null | sed -n "s/^Card name *: *//p")
    if [ -z "$regelaars" ]; then
        echo "kaart $kaart ($naam): geen regelaar - volume zit in het apparaat zelf"
        continue
    fi
    for regelaar in $regelaars; do
        if amixer -c "$kaart" -q sset "$regelaar" 100% unmute 2>/dev/null; then
            echo "kaart $kaart ($naam): $regelaar op 100%"
            gevonden=1
        fi
    done
done

if [ "$gevonden" = "1" ]; then
    # Zonder dit staat alles na de volgende reboot weer op de standaardstand.
    sudo alsactl store 2>/dev/null && echo "standen bewaard in /var/lib/alsa/asound.state"
fi
