#!/bin/bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
target=/roms/ports/tv-italia
test -d /roms/ports || { echo 'Cartella Ports non trovata: eseguire sulla R36S.'; exit 1; }
sudo apt-get install -y w-scan dvb-tools ffmpeg
mkdir -p "$target" /roms/playlists /roms/recordings
if [ -f "$target/main.py" ]; then cp -p "$target/main.py" "$target/main.py.previous"; fi
install -m 644 "$root/app/main.py" "$target/main.py"
if [ -f "$target/recording.py" ]; then cp -p "$target/recording.py" "$target/recording.py.previous"; fi
install -m 644 "$root/app/recording.py" "$target/recording.py"
install -m 644 "$root/app/sfondo.jpg" "$target/sfondo.jpg"
install -m 755 "$root/app/TV Italia.sh" '/roms/ports/TV Italia.sh'
python3 -m py_compile "$target/main.py" "$target/recording.py"
python3 - <<'PY'
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET
p = Path('/roms/ports/gamelist.xml')
root = ET.fromstring(p.read_bytes()) if p.exists() else ET.Element('gameList')
if not any(g.findtext('path') == './TV Italia.sh' for g in root.findall('game')):
    if p.exists():
        shutil.copy2(p, p.with_suffix('.xml.before-tv-italia'))
    g = ET.SubElement(root, 'game')
    ET.SubElement(g, 'path').text = './TV Italia.sh'
    ET.SubElement(g, 'name').text = 'TV Italia - Ricerca canali'
    temp = p.with_suffix('.xml.installing')
    temp.write_bytes(ET.tostring(root, encoding='utf-8', xml_declaration=True))
    temp.replace(p)
PY
echo 'Installazione completata. Riavviare EmulationStation per aggiornare Ports.'
