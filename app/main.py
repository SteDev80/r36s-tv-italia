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
from pathlib import Path
os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'
import pygame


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
        self.sdl.SDL_Quit()

ROOT = Path(__file__).resolve().parent
CHANNELS = ROOT / 'channels.conf'
LOG = ROOT / 'scansione.log'
PLAYER_SOCKET = ROOT / 'player.sock'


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
    menu = ['Cerca canali in Italia', 'Canali TV', 'Canali radio', 'Rileggi nomi dei canali', 'Esci']
    list_kind = 'tv'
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
    try:
        while running:
            if time.monotonic() - last_signal >= 1:
                level, signal_label = signal_info()
                last_signal = time.monotonic()
                if player:
                    player_signal(signal_text(level, signal_label))
            if player and player.poll() is not None:
                code = player.returncode
                player_log.close()
                player_log = None
                player = None
                if console is None:
                    console = ConsoleDisplay()
                mode = 'list'
                message = 'Riproduzione terminata.' if code == 0 else 'Errore TV: controlla riproduzione.log.'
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
            for event in pygame.event.get():
                action = None
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    action = {pygame.K_UP: 'up', pygame.K_DOWN: 'down',
                              pygame.K_RETURN: 'ok', pygame.K_ESCAPE: 'back'}.get(event.key)
                elif event.type == pygame.JOYBUTTONDOWN:
                    action = {8: 'up', 9: 'down', 1: 'ok', 13: 'ok', 0: 'back'}.get(event.button)
                elif event.type == pygame.JOYHATMOTION:
                    action = 'up' if event.value[1] > 0 else 'down' if event.value[1] < 0 else None
                if mode in ('play', 'radio'):
                    if action == 'back':
                        stop_scan(player)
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
                    if action == 'back':
                        mode = 'menu'
                    elif action == 'down':
                        offset = min(max(0, len(channel_names(kind=list_kind)) - 1), offset + 1)
                    elif action == 'up':
                        offset = max(0, offset - 1)
                    elif action == 'ok' and channel_names(kind=list_kind):
                        if not Path('/dev/dvb/adapter0/frontend0').exists():
                            message = 'Tuner assente: collega la chiavetta DVB-T.'
                        else:
                            name = channel_names(kind=list_kind)[offset]
                            playing_name = name
                            if list_kind == 'tv':
                                console.close()
                                console = None
                            player_log = (ROOT / 'riproduzione.log').open('w')
                            try:
                                options = ['--vid=no', '--force-window=no'] if list_kind == 'radio' else ['--fullscreen']
                                player = subprocess.Popen(['/usr/bin/mpv', '--no-config', '--no-terminal',
                                    '--vo=sdl', '--ao=alsa', '--hwdec=no', '--dvbin-file=' + str(CHANNELS),
                                    '--input-ipc-server=' + str(PLAYER_SOCKET), '--osd-align-y=top', '--osd-font-size=18',
                                    '--dvbin-timeout=15'] + options + ['dvb://' + name], stdout=player_log,
                                    stderr=subprocess.STDOUT, start_new_session=True)
                                mode = 'radio' if list_kind == 'radio' else 'play'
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
                    if selected == 4:
                        running = False
                    elif selected in (1, 2):
                        list_kind = 'tv' if selected == 1 else 'radio'
                        mode, offset = 'list', 0
                    elif not Path('/dev/dvb/adapter0/frontend0').exists():
                        message = 'Tuner assente: collega la chiavetta DVB-T.'
                    elif selected == 3:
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
                    screen.blit(font.render(('> ' if i == selected else '  ') + label, True, color), (32, 140 + i * 44))
                screen.blit(small.render(message[:68], True, (248, 206, 130)), (24, 376))
                help_text = 'Su/Giu: scegli   A/Start: conferma   B: esci'
            elif mode == 'list':
                names = channel_names(kind=list_kind)
                if not names:
                    names = ['Nessuna radio trovata.' if list_kind == 'radio' else 'Nessun canale TV trovato.']
                start = (offset // 8) * 8
                for i, name in enumerate(names[start:start + 8]):
                    active = start + i == offset
                    label = ('> ' if active else '  ') + name
                    color = (91, 209, 168) if active else (220, 228, 238)
                    screen.blit(font.render(label[:48], True, color), (24, 126 + i * 32))
                screen.blit(small.render(message[:65], True, (248, 206, 130)), (24, 404))
                help_text = 'Su/Giu: scegli   A: ascolta   B: torna' if list_kind == 'radio' else 'Su/Giu: scegli   A: guarda TV   B: torna'
            elif mode == 'radio':
                screen.blit(font.render('Radio in ascolto', True, (91, 209, 168)), (24, 154))
                screen.blit(title.render(playing_name[:34], True, (242, 205, 141)), (24, 212))
                help_text = 'B: interrompi e torna alle radio'
            else:
                elapsed = int(time.monotonic() - started)
                screen.blit(font.render('Ricerca Italia in corso: {} min {} s'.format(elapsed // 60, elapsed % 60), True, (91, 209, 168)), (24, 130))
                screen.blit(small.render('La scansione completa puo richiedere diversi minuti.', True, (220, 228, 238)), (24, 160))
                if LOG.exists():
                    lines = LOG.read_text(errors='replace').splitlines()[-7:]
                    for i, line in enumerate(lines):
                        screen.blit(small.render(line[-76:], True, (170, 191, 212)), (24, 210 + i * 25))
                help_text = 'B: annulla, conserva i canali precedenti'
            bar_color = (91, 209, 168) if 'Agganciato' in signal_label else (248, 206, 130)
            pygame.draw.rect(screen, (48, 62, 78), (24, 424, 100, 10))
            if level is not None:
                pygame.draw.rect(screen, bar_color, (24, 424, level, 10))
            screen.blit(small.render(signal_text(level, signal_label)[:65], True, bar_color), (134, 418))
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
        stop_scan(player)
        if player_log:
            player_log.close()
        for h in handles:
            h.close()
        pygame.quit()
        if console:
            console.close()


if __name__ == '__main__':
    main()
