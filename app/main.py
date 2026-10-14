#!/usr/bin/env python3
"""R36S DVB-T scanner, Italy. Controls match the GO-Super gamepad."""
import os
import signal
import subprocess
import time
import sys
import array
import fcntl
import json
import socket
import re
import struct
from urllib.parse import urlparse
from pathlib import Path
os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'
import pygame
from recording import Recorder, mpv_command


class ConsoleDisplay:
    def __init__(self):
        import ctypes as C
        self.C = C
        self.sdl = C.CDLL('libSDL2-2.0.so.0')
        api = self.sdl
        for name, args, result in [
            ('SDL_Init', [C.c_uint], C.c_int),
            ('SDL_CreateWindow', [C.c_char_p, C.c_int, C.c_int, C.c_int, C.c_int, C.c_uint], C.c_void_p),
            ('SDL_CreateRenderer', [C.c_void_p, C.c_int, C.c_uint], C.c_void_p),
            ('SDL_CreateTexture', [C.c_void_p, C.c_uint, C.c_int, C.c_int, C.c_int], C.c_void_p),
            ('SDL_UpdateTexture', [C.c_void_p, C.c_void_p, C.c_void_p, C.c_int], C.c_int),
            ('SDL_RenderCopy', [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p], C.c_int),
            ('SDL_RenderPresent', [C.c_void_p], None),
            ('SDL_GetError', [], C.c_char_p),
            ('SDL_DestroyTexture', [C.c_void_p], None),
            ('SDL_DestroyRenderer', [C.c_void_p], None),
            ('SDL_DestroyWindow', [C.c_void_p], None),
            ('SDL_Quit', [], None)]:
            fn = getattr(api, name)
            fn.argtypes, fn.restype = args, result
        api.SDL_QuitSubSystem.argtypes = [C.c_uint]
        api.SDL_QuitSubSystem.restype = None
        os.environ.pop('SDL_VIDEODRIVER', None)
        if api.SDL_Init(32) != 0:
            raise RuntimeError(api.SDL_GetError().decode())
        self.window = api.SDL_CreateWindow(b'TV Italia', 0, 0, 640, 480, 1)
        self.renderer = api.SDL_CreateRenderer(self.window, -1, 0) if self.window else None
        self.texture = api.SDL_CreateTexture(self.renderer, 376840196, 1, 640, 480) if self.renderer else None
        if not self.texture:
            raise RuntimeError(api.SDL_GetError().decode())

    def show(self, surface):
        pixels = pygame.image.tostring(surface, 'RGBA')
        self.sdl.SDL_UpdateTexture(self.texture, None, self.C.c_char_p(pixels), 640 * 4)
        self.sdl.SDL_RenderCopy(self.renderer, self.texture, None, None)
        self.sdl.SDL_RenderPresent(self.renderer)

    def close(self):
        self.sdl.SDL_DestroyTexture(self.texture)
        self.sdl.SDL_DestroyRenderer(self.renderer)
        self.sdl.SDL_DestroyWindow(self.window)
        self.sdl.SDL_QuitSubSystem(32)

ROOT = Path(__file__).resolve().parent
CHANNELS = ROOT / 'channels.conf'
LOG = ROOT / 'scansione.log'
PLAYER_SOCKET = ROOT / 'player.sock'
PLAYLIST_DIR = Path('/roms/playlists')


def playlist_files():
    result = set()
    for folder in (PLAYLIST_DIR, ROOT / 'playlists'):
        if folder.is_dir():
            result.update(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in ('.m3u', '.m3u8'))
    return sorted(result, key=lambda p: (p.name.casefold(), str(p)))


def read_playlist(path):
    data = path.read_bytes()
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = data.decode('cp1252', errors='replace')
    if any(line.strip().startswith('#EXT-X-') for line in text.splitlines()):
        return [{'name': path.stem, 'kind': 'tv', 'url': str(path.resolve())}]
    result, name, metadata = [], '', ''
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.upper().startswith('#EXTINF:'):
            match = re.match(r'^#EXTINF:(?:[^,"\r\n]|"[^"]*")*,(.*)$', line, re.I)
            name = match.group(1).strip() if match else ''
            metadata = line
        elif not line.startswith('#'):
            url = line if urlparse(line).scheme else str((path.parent / line).resolve())
            audio = bool(re.search(r'radio\s*=\s*"(?:true|1)"|group-title\s*=\s*"radio"', metadata, re.I))
            audio = audio or Path(urlparse(url).path).suffix.lower() in ('.mp3', '.aac', '.ogg', '.wav', '.flac')
            result.append({'name': name or 'Canale {}'.format(len(result) + 1),
                           'kind': 'radio' if audio else 'tv', 'url': url})
            name, metadata = '', ''
    return result


class LinuxButtons:
    """Read physical joystick buttons independently of the video window focus."""
    def __init__(self):
        self.fd = None
        self.buttons = {}
        self.retry_at = 0

    def poll(self):
        if self.fd is None:
            if time.monotonic() < self.retry_at:
                return []
            try:
                self.fd = os.open('/dev/input/js0', os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                self.retry_at = time.monotonic() + 1
                return []
        result = []
        try:
            while True:
                try:
                    packet = os.read(self.fd, 8)
                except BlockingIOError:
                    break
                if len(packet) != 8:
                    raise OSError('Joystick disconnected')
                _, value, kind, number = struct.unpack('<IhBB', packet)
                if kind & 0x7f == 1:
                    self.buttons[number] = bool(value)
                    if value and not kind & 0x80:
                        result.append(number)
        except OSError:
            self.close()
            self.retry_at = time.monotonic() + 1
        return result

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
        self.fd = None
        self.buttons.clear()


def held_direction(pads, direct=None):
    up = down = False
    keys = pygame.key.get_pressed()
    up, down = bool(keys[pygame.K_UP]), bool(keys[pygame.K_DOWN])
    if direct and direct.fd is not None:
        up = up or direct.buttons.get(8, False)
        down = down or direct.buttons.get(9, False)
        return 'up' if up and not down else 'down' if down and not up else None
    for pad in pads:
        try:
            if pad.get_numbuttons() > 9:
                up = up or bool(pad.get_button(8))
                down = down or bool(pad.get_button(9))
            for index in range(pad.get_numhats()):
                vertical = pad.get_hat(index)[1]
                up = up or vertical > 0
                down = down or vertical < 0
        except pygame.error:
            pass
    return 'up' if up and not down else 'down' if down and not up else None


def signal_info():
    path = '/dev/dvb/adapter0/frontend0'
    if not Path(path).exists():
        return None, 'Tuner assente'
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            status = array.array('I', [0])
            fcntl.ioctl(fd, 0x80046F45, status, True)
            label = 'Agganciato' if status[0] & 0x10 else 'Segnale presente, senza aggancio' if status[0] & 1 else 'Non agganciato'
            strength = array.array('H', [0])
            try:
                fcntl.ioctl(fd, 0x80026F47, strength, True)
                return int(round(strength[0] * 100.0 / 65535)), label
            except OSError:
                return None, label + ' (livello N/D)'
        finally:
            os.close(fd)
    except OSError:
        return None, 'Lettura segnale non disponibile'


def signal_text(level, label):
    return ('Segnale relativo: {}% | '.format(level) if level is not None else 'Segnale: N/D | ') + label


def player_signal(text):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(0.1)
            conn.connect(str(PLAYER_SOCKET))
            conn.sendall((json.dumps({'command': ['show-text', text, 1500]}) + '\n').encode())
    except OSError:
        pass


def channel_entries(path=CHANNELS):
    if not path.exists():
        return []
    result = []
    for line in path.read_text(errors='replace').splitlines():
        fields = line.split(':')
        if line.startswith('#') or len(fields) < 13:
            continue
        try:
            video = int(fields[10].split(',')[0])
            audio = int(fields[11].split(',')[0])
        except ValueError:
            continue
        kind = 'radio' if video == 0 and audio > 0 else 'tv' if video > 0 else 'other'
        result.append({'name': fields[0], 'kind': kind})
    return result


def channel_names(path=CHANNELS, kind=None):
    return [entry['name'] for entry in channel_entries(path)
            if kind is None or entry['kind'] == kind]


def stop_scan(process):
    if process and process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def name_scan_file():
    sections = []
    seen = set()
    for line in CHANNELS.read_text(errors='replace').splitlines():
        fields = line.split(':')
        if len(fields) < 13 or fields[1] in seen:
            continue
        seen.add(fields[1])
        sections.append('[Multiplex {}]\nDELIVERY_SYSTEM = DVBT\nFREQUENCY = {}\nBANDWIDTH_HZ = 8000000\n'.format(fields[1], fields[1]))
    target = ROOT / 'frequenze-trovate.conf'
    target.write_text('\n'.join(sections))
    return target


def main():
    pygame.init()
    pygame.joystick.init()
    direct_buttons = LinuxButtons()
    pads = []
    for i in range(pygame.joystick.get_count()):
        pad = pygame.joystick.Joystick(i)
        pad.init()
        pads.append(pad)
    display = pygame.display.set_mode((640, 480), pygame.FULLSCREEN)
    screen = pygame.Surface((640, 480), depth=32)
    background = None
    if (ROOT / 'sfondo.jpg').exists():
        image = pygame.image.load(str(ROOT / 'sfondo.jpg'))
        ratio = max(640.0 / image.get_width(), 480.0 / image.get_height())
        image = pygame.transform.smoothscale(image, (int(image.get_width() * ratio), int(image.get_height() * ratio)))
        background = pygame.Surface((640, 480), depth=32)
        background.blit(image, ((640 - image.get_width()) // 2, (480 - image.get_height()) // 2))
        shade = pygame.Surface((640, 480), pygame.SRCALPHA, 32)
        shade.fill((8, 10, 16, 90))
        background.blit(shade, (0, 0))
        pygame.draw.rect(shade, (8, 10, 16, 130), (12, 10, 616, 460))
        background.blit(shade, (0, 0))
    console = None if '--smoke' in sys.argv else ConsoleDisplay()
    pygame.mouse.set_visible(False)
    title = pygame.font.Font(None, 42)
    font = pygame.font.Font(None, 28)
    small = pygame.font.Font(None, 22)
    clock = pygame.time.Clock()
    menu = ['Cerca canali in Italia', 'Canali TV', 'Canali radio', 'Playlist M3U', 'Rileggi nomi dei canali', 'Esci']
    list_kind = 'tv'
    playlist_items = []
    source_playlist = False
    playlist_selected = 0
    playback_radio = False
    playback_stopped = False
    playing_name = ''
    selected = 0
    mode = 'menu'
    message = ''
    process = None
    player = None
    player_log = None
    handles = []
    partial = ROOT / 'channels.scanning'
    started = 0
    running = True
    app_started = time.monotonic()
    offset = 0
    level, signal_label = None, 'In attesa'
    last_signal = 0
    recorder = Recorder(PLAYER_SOCKET, '/roms/recordings')
    osd_open = False
    osd_selected = 0
    osd_message = ''
    last_osd = 0
    last_osd_toggle = 0
    repeat_direction = None
    repeat_at = 0
    try:
        while running:
            try:
                notice = recorder.poll()
                if notice:
                    osd_message = message = notice
            except (OSError, RuntimeError) as exc:
                osd_message = str(exc)
            if time.monotonic() - last_signal >= 1:
                level, signal_label = signal_info()
                last_signal = time.monotonic()
                if player and not source_playlist and not osd_open and not recorder.label():
                    player_signal(signal_text(level, signal_label))
            osd_choices = ['Registra audio MP3', 'Registra video MP4', 'Ferma e salva', 'Chiudi menu']
            if player and mode == 'play' and time.monotonic() - last_osd > 0.25:
                if osd_open:
                    text = 'REGISTRAZIONE\n' + '\n'.join(('> ' if i == osd_selected else '  ') + s for i, s in enumerate(osd_choices))
                    text += '\nSu/Giu: scegli  A: conferma  B: chiudi\n' + recorder.label() + '\n' + osd_message[:52]
                    player_signal(text)
                elif recorder.label():
                    player_signal(recorder.label() + ' | Start: menu')
                last_osd = time.monotonic()
            if player and player.poll() is not None:
                if recorder.active:
                    try:
                        osd_message = recorder.stop(player_running=False)
                    except (OSError, RuntimeError) as exc:
                        osd_message = str(exc)
                osd_open = False
                code = player.returncode
                player_log.close()
                player_log = None
                player = None
                if console is None:
                    console = ConsoleDisplay()
                mode = 'list'
                message = 'Riproduzione interrotta.' if playback_stopped else 'Riproduzione terminata.' if code == 0 else 'Errore player: controlla riproduzione.log.'
            if process and process.poll() is not None:
                code = process.returncode
                for h in handles:
                    h.close()
                handles = []
                names = channel_names(partial)
                if names and code == 0:
                    if CHANNELS.exists():
                        CHANNELS.replace(ROOT / 'channels.previous.conf')
                    partial.replace(CHANNELS)
                    message = 'Ricerca completata: {} canali.'.format(len(names))
                else:
                    message = 'Nessun risultato salvato. Controlla antenna e log.'
                process = None
                mode = 'menu'
            events = pygame.event.get()
            raw_buttons = direct_buttons.poll()
            if direct_buttons.fd is not None:
                events = [e for e in events if e.type not in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP, pygame.JOYHATMOTION)]
                events.extend(pygame.event.Event(pygame.JOYBUTTONDOWN, button=b) for b in raw_buttons)
            held = held_direction(pads, direct_buttons) if mode in ('menu', 'list', 'playlists') or osd_open else None
            now = time.monotonic()
            if held != repeat_direction:
                repeat_direction = held
                repeat_at = now + 0.35
            elif held and now >= repeat_at:
                events.append(pygame.event.Event(pygame.USEREVENT, action=held))
                repeat_at = now + 0.08
            for event in events:
                action = None
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    action = {pygame.K_UP: 'up', pygame.K_DOWN: 'down',
                              pygame.K_RETURN: 'ok', pygame.K_ESCAPE: 'back'}.get(event.key)
                    if event.key == pygame.K_TAB:
                        action = 'osd'
                elif event.type == pygame.JOYBUTTONDOWN:
                    action = {8: 'up', 9: 'down', 1: 'ok', 13: 'ok', 0: 'back',
                              4: 'page_down', 5: 'page_down'}.get(event.button)
                    if event.button in (6, 7):
                        action = 'osd'
                    if event.button == 13:
                        action = 'osd'
                elif event.type == pygame.JOYHATMOTION:
                    action = 'up' if event.value[1] > 0 else 'down' if event.value[1] < 0 else None
                elif event.type == pygame.USEREVENT:
                    action = getattr(event, 'action', None)
                if action == 'osd':
                    if time.monotonic() - last_osd_toggle < 0.25:
                        continue
                    last_osd_toggle = time.monotonic()
                    osd_open = not osd_open
                    osd_selected = 0
                    osd_message = '' if player else 'Avvia un canale con A prima di registrare.'
                    if not osd_open:
                        player_signal('')
                    continue
                if osd_open:
                    if action == 'up':
                        osd_selected = (osd_selected - 1) % len(osd_choices)
                    elif action == 'down':
                        osd_selected = (osd_selected + 1) % len(osd_choices)
                    elif action == 'back':
                        osd_open = False
                        player_signal('')
                    elif action == 'ok':
                        try:
                            if osd_selected == 3:
                                osd_open = False
                                player_signal('')
                            elif not player or player.poll() is not None:
                                osd_message = 'Avvia un canale con A prima di registrare.'
                            elif osd_selected == 0:
                                osd_message = recorder.start(playing_name, 'mp3')
                            elif osd_selected == 1:
                                if playback_radio:
                                    osd_message = 'Canale radio: scegli audio MP3.'
                                else:
                                    osd_message = recorder.start(playing_name, 'mp4')
                            elif osd_selected == 2:
                                osd_message = recorder.stop()
                        except (OSError, RuntimeError) as exc:
                            osd_message = str(exc)
                    continue
                if mode in ('play', 'radio'):
                    if action == 'back':
                        if recorder.active:
                            try:
                                message = recorder.stop()
                            except (OSError, RuntimeError) as exc:
                                message = str(exc)
                                continue
                        playback_stopped = True
                        stop_scan(player)
                elif mode == 'playlists':
                    files = playlist_files()
                    if action == 'back':
                        mode = 'menu'
                    elif action == 'down':
                        playlist_selected = min(max(0, len(files) - 1), playlist_selected + 1)
                    elif action == 'up':
                        playlist_selected = max(0, playlist_selected - 1)
                    elif action == 'page_down':
                        playlist_selected = min(max(0, len(files) - 1), playlist_selected + 7)
                    elif action == 'ok' and files:
                        playlist_selected = min(playlist_selected, len(files) - 1)
                        try:
                            playlist_items = read_playlist(files[playlist_selected])
                            source_playlist = True
                            mode, offset = 'list', 0
                            message = '{} elementi nella playlist'.format(len(playlist_items))
                        except OSError:
                            message = 'Impossibile leggere la playlist.'
                elif mode == 'scan':
                    if action == 'back':
                        stop_scan(process)
                        process = None
                        for h in handles:
                            h.close()
                        handles = []
                        mode = 'menu'
                        message = 'Ricerca annullata. Elenco precedente conservato.'
                elif mode == 'list':
                    items = playlist_items if source_playlist else [e for e in channel_entries() if e['kind'] == list_kind]
                    if action == 'back':
                        mode = 'playlists' if source_playlist else 'menu'
                    elif action == 'down':
                        offset = min(max(0, len(items) - 1), offset + 1)
                    elif action == 'up':
                        offset = max(0, offset - 1)
                    elif action == 'page_down':
                        offset = min(max(0, len(items) - 1), offset + 8)
                    elif action == 'ok' and items:
                        if not source_playlist and not Path('/dev/dvb/adapter0/frontend0').exists():
                            message = 'Tuner assente: collega la chiavetta DVB-T.'
                        else:
                            item = items[min(offset, len(items) - 1)]
                            name = item['name']
                            playback_radio = item['kind'] == 'radio'
                            url = item['url'] if source_playlist else 'dvb://' + name
                            playing_name = name
                            osd_open = False
                            osd_message = ''
                            playback_stopped = False
                            if not playback_radio:
                                console.close()
                                console = None
                            player_log = (ROOT / 'riproduzione.log').open('w')
                            try:
                                options = ['--vid=no', '--force-window=no'] if playback_radio else ['--fullscreen']
                                options += ['--network-timeout=15'] if source_playlist else ['--dvbin-file=' + str(CHANNELS), '--dvbin-timeout=15']
                                player = subprocess.Popen(['/usr/bin/mpv', '--no-config', '--no-terminal',
                                    '--vo=sdl', '--ao=alsa', '--hwdec=no',
                                    '--input-ipc-server=' + str(PLAYER_SOCKET), '--osd-align-y=top', '--osd-font-size=32',
                                    ] + options + ['--', url], stdout=player_log,
                                    stderr=subprocess.STDOUT, start_new_session=True)
                                mode = 'radio' if playback_radio else 'play'
                            except OSError as exc:
                                player_log.close()
                                player_log = None
                                if console is None:
                                    console = ConsoleDisplay()
                                message = str(exc)
                elif action == 'up':
                    selected = (selected - 1) % len(menu)
                elif action == 'down':
                    selected = (selected + 1) % len(menu)
                elif action == 'back':
                    running = False
                elif action == 'ok':
                    if selected == 5:
                        running = False
                    elif selected in (1, 2):
                        source_playlist = False
                        message = ''
                        list_kind = 'tv' if selected == 1 else 'radio'
                        mode, offset = 'list', 0
                    elif selected == 3:
                        mode, playlist_selected = 'playlists', 0
                        message = ''
                    elif not Path('/dev/dvb/adapter0/frontend0').exists():
                        message = 'Tuner assente: collega la chiavetta DVB-T.'
                    elif selected == 4:
                        if not channel_names():
                            message = 'Prima esegui una ricerca canali.'
                        else:
                            err = LOG.open('w')
                            handles = [err]
                            try:
                                process = subprocess.Popen(['/usr/bin/dvbv5-scan', '-a', '0', '-F',
                                    '-T', '5', '-C', 'IT', '-O', 'ZAP', '-o', str(partial),
                                    str(name_scan_file())], stdout=err, stderr=err, start_new_session=True)
                                started = time.monotonic()
                                mode = 'scan'
                            except OSError as exc:
                                err.close()
                                handles = []
                                message = str(exc)
                    else:
                        out = partial.open('w')
                        err = LOG.open('w')
                        handles = [out, err]
                        try:
                            process = subprocess.Popen(['/usr/bin/w_scan', '-f', 't', '-c', 'IT',
                                                        '-a', '0', '-X'], stdout=out, stderr=err,
                                                       start_new_session=True)
                            started = time.monotonic()
                            mode = 'scan'
                        except OSError as exc:
                            for h in handles:
                                h.close()
                            handles = []
                            message = 'Impossibile avviare w_scan: ' + str(exc)
            if mode == 'play':
                clock.tick(20)
                continue
            if background:
                screen.blit(background, (0, 0))
            else:
                screen.fill((15, 23, 35))
            screen.blit(title.render('TV Italia - DVB-T', True, (235, 244, 255)), (24, 22))
            status = 'Tuner collegato' if Path('/dev/dvb/adapter0/frontend0').exists() else 'Tuner non rilevato'
            screen.blit(small.render(status + ' | Solo DVB-T, non DVB-T2', True, (170, 191, 212)), (24, 72))
            entries = channel_entries()
            totals = '{} trovati | {} TV | {} radio'.format(len(entries), sum(e['kind'] == 'tv' for e in entries), sum(e['kind'] == 'radio' for e in entries))
            screen.blit(small.render(totals, True, (242, 205, 141)), (24, 96))
            if mode == 'menu':
                for i, label in enumerate(menu):
                    color = (91, 209, 168) if i == selected else (220, 228, 238)
                    screen.blit(font.render(('> ' if i == selected else '  ') + label, True, color), (32, 134 + i * 38))
                screen.blit(small.render(message[:68], True, (248, 206, 130)), (24, 376))
                help_text = 'Su/Giu: scegli   A: conferma   Start: OSD   B: esci'
            elif mode == 'list':
                names = [e['name'] for e in playlist_items] if source_playlist else channel_names(kind=list_kind)
                if not names:
                    names = ['Playlist vuota.' if source_playlist else 'Nessuna radio trovata.' if list_kind == 'radio' else 'Nessun canale TV trovato.']
                start = (offset // 8) * 8
                for i, name in enumerate(names[start:start + 8]):
                    active = start + i == offset
                    label = ('> ' if active else '  ') + name
                    color = (91, 209, 168) if active else (220, 228, 238)
                    screen.blit(font.render(label[:48], True, color), (24, 126 + i * 32))
                screen.blit(small.render(message[:65], True, (248, 206, 130)), (24, 404))
                help_text = 'Su/Giu: scegli   L1/R1: pagina giu   A: avvia   B: torna'
            elif mode == 'playlists':
                files = playlist_files()
                screen.blit(small.render('Copia file .m3u/.m3u8 in /roms/playlists', True, (242, 205, 141)), (24, 126))
                start = (playlist_selected // 7) * 7
                for i, path in enumerate(files[start:start + 7]):
                    active = start + i == playlist_selected
                    color = (91, 209, 168) if active else (220, 228, 238)
                    screen.blit(font.render(('> ' if active else '  ') + path.name[:42], True, color), (24, 168 + i * 30))
                if not files:
                    screen.blit(font.render('Nessuna playlist presente.', True, (220, 228, 238)), (24, 184))
                screen.blit(small.render(message[:65], True, (248, 206, 130)), (24, 404))
                help_text = 'L1/R1: pagina giu   Su/Giu: scegli   A: apri   B: torna'
            elif mode == 'radio':
                screen.blit(font.render('Radio in ascolto', True, (91, 209, 168)), (24, 154))
                screen.blit(title.render(playing_name[:34], True, (242, 205, 141)), (24, 212))
                screen.blit(small.render(recorder.label(), True, (248, 100, 80)), (24, 276))
                help_text = 'Start: menu registrazione   B: torna alle radio'
            else:
                elapsed = int(time.monotonic() - started)
                screen.blit(font.render('Ricerca Italia in corso: {} min {} s'.format(elapsed // 60, elapsed % 60), True, (91, 209, 168)), (24, 130))
                screen.blit(small.render('La scansione completa puo richiedere diversi minuti.', True, (220, 228, 238)), (24, 160))
                if LOG.exists():
                    lines = LOG.read_text(errors='replace').splitlines()[-7:]
                    for i, line in enumerate(lines):
                        screen.blit(small.render(line[-76:], True, (170, 191, 212)), (24, 210 + i * 25))
                help_text = 'B: annulla, conserva i canali precedenti'
            if osd_open:
                panel = pygame.Surface((592, 284), pygame.SRCALPHA, 32)
                panel.fill((8, 10, 16, 235))
                screen.blit(panel, (24, 120))
                screen.blit(font.render('REGISTRAZIONE', True, (242, 205, 141)), (40, 132))
                for i, label in enumerate(osd_choices):
                    color = (91, 209, 168) if i == osd_selected else (220, 228, 238)
                    screen.blit(font.render(('> ' if i == osd_selected else '  ') + label, True, color), (40, 180 + i * 38))
                screen.blit(small.render(recorder.label(), True, (248, 100, 80)), (40, 344))
                screen.blit(small.render(osd_message[:66], True, (242, 205, 141)), (40, 374))
                help_text = 'Su/Giu: scegli  A: conferma  B/Start: chiudi menu'
            bar_color = (91, 209, 168) if 'Agganciato' in signal_label else (248, 206, 130)
            pygame.draw.rect(screen, (48, 62, 78), (24, 424, 100, 10))
            if level is not None and not (source_playlist and mode in ('list', 'radio')):
                pygame.draw.rect(screen, bar_color, (24, 424, level, 10))
            signal_label_text = 'Playlist: streaming via rete o file locale' if source_playlist and mode in ('list', 'radio') else signal_text(level, signal_label)
            screen.blit(small.render(signal_label_text[:65], True, bar_color), (134, 418))
            screen.blit(small.render(help_text, True, (170, 191, 212)), (24, 452))
            display.blit(screen, (0, 0))
            pygame.display.flip()
            if console:
                console.show(screen)
            if '--smoke' in sys.argv:
                pygame.image.save(screen, str(ROOT / 'anteprima.png'))
                running = False
            clock.tick(20)
            if '--display-test' in sys.argv and time.monotonic() - app_started > 4:
                running = False
    finally:
        stop_scan(process)
        if recorder.active:
            try:
                recorder.stop(player_running=bool(player and player.poll() is None))
            except (OSError, RuntimeError):
                pass
        stop_scan(player)
        if player_log:
            player_log.close()
        for h in handles:
            h.close()
        pygame.quit()
        direct_buttons.close()
        if console:
            console.close()


if __name__ == '__main__':
    main()
