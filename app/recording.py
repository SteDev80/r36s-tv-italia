"""Record the current mpv stream and finalize MP3/MP4 files asynchronously."""
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
import uuid


def mpv_command(socket_path, command, timeout=0.7):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(timeout)
        conn.connect(str(socket_path))
        conn.sendall((json.dumps({'command': command, 'request_id': 1}) + '\n').encode())
        data = b''
        while len(data) < 1024 * 1024:
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
            while b'\n' in data:
                line, data = data.split(b'\n', 1)
                reply = json.loads(line)
                if reply.get('request_id') == 1:
                    if reply.get('error') != 'success':
                        raise RuntimeError(reply.get('error', 'Errore player'))
                    return reply.get('data')
    raise RuntimeError('Il player non risponde')


class Recorder:
    def __init__(self, socket_path, directory):
        self.socket_path = socket_path
        self.directory = Path(directory)
        self.active = None
        self.job = None

    def start(self, name, format_name):
        if self.active or self.job:
            raise RuntimeError('Termina prima la registrazione o il salvataggio.')
        self.directory.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(str(self.directory)).free < 200 * 1024 * 1024:
            raise RuntimeError('Spazio insufficiente per registrare.')
        slug = re.sub(r'[^\w-]+', '_', name, flags=re.UNICODE).strip('_')[:48] or 'Registrazione'
        stem = slug + '_' + time.strftime('%Y%m%d-%H%M%S') + '_' + uuid.uuid4().hex[:6]
        output = self.directory / (stem + '.' + format_name)
        if format_name not in ('mp3', 'mp4'):
            raise ValueError('Formato non supportato')
        try:
            container = mpv_command(self.socket_path, ['get_property', 'file-format']) or ''
        except (OSError, RuntimeError):
            raise RuntimeError('Il programma sta caricando: riprova tra poco.')
        suffixes = {'mpegts': ['ts'], 'mov,mp4,m4a,3gp,3g2,mj2': ['mp4'],
                    'mp3': ['mp3'], 'aac': ['aac'], 'ogg': ['ogg'],
                    'matroska,webm': ['mkv'], 'wav': ['wav'], 'flac': ['flac']}.get(container, ['ts', 'mkv', 'mp4'])
        error = None
        for suffix in suffixes:
            raw = self.directory / ('.' + stem + '.' + suffix)
            try:
                mpv_command(self.socket_path, ['set_property', 'record-file', str(raw)])
                error = None
                break
            except RuntimeError as exc:
                error = exc
                if raw.exists() and raw.stat().st_size == 0:
                    raw.unlink()
        if error:
            raise RuntimeError('Questo flusso non permette la registrazione con il player attuale.')
        self.active = {'raw': raw, 'output': output, 'format': format_name, 'start': time.monotonic()}
        return 'Registrazione ' + format_name.upper() + ' avviata'

    def stop(self, player_running=True):
        if not self.active:
            return 'Nessuna registrazione attiva'
        if player_running:
            mpv_command(self.socket_path, ['set_property', 'record-file', ''])
        item = self.active
        self.active = None
        if not item['raw'].exists() or item['raw'].stat().st_size < 1024:
            raise RuntimeError('Nessun dato registrato. Attendi il segnale prima di registrare.')
        status = item['output'].with_suffix('.status.json')
        log = item['output'].with_suffix('.conversion.log')
        try:
            with log.open('w') as handle:
                process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()),
                    str(item['raw']), str(item['output']), item['format'], str(status)],
                    stdout=handle, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError:
            self.active = item
            raise
        self.job = {'process': process, 'output': item['output'], 'status': status}
        return 'Salvataggio ' + item['format'].upper() + ' in corso...'

    def poll(self):
        if self.active:
            raw = self.active['raw']
            if ((raw.exists() and raw.stat().st_size > 3 * 1024**3)
                    or shutil.disk_usage(str(self.directory)).free < 60 * 1024**2):
                return self.stop() + ' (limite spazio)'
        if self.job and self.job['process'].poll() is not None:
            item = self.job
            self.job = None
            if item['status'].exists():
                data = json.loads(item['status'].read_text())
                return ('Salvato: ' + item['output'].name) if data.get('ok') else data.get('error', 'Salvataggio fallito')
            return 'Salvataggio fallito: dati temporanei conservati.'
        return None

    def label(self):
        if self.active:
            seconds = int(time.monotonic() - self.active['start'])
            return 'REC {}  {:02d}:{:02d}'.format(self.active['format'].upper(), seconds // 60, seconds % 60)
        return 'Salvataggio in corso...' if self.job else ''


def convert(raw, output, format_name, status):
    raw, output, status = Path(raw), Path(output), Path(status)
    temporary = output.with_name('.' + output.stem + '.saving.' + format_name)
    result = {'ok': False, 'error': 'Salvataggio fallito: sorgente conservata.'}
    try:
        command = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'warning', '-i', str(raw)]
        if format_name == 'mp3':
            command += ['-map', '0:a:0', '-vn', '-c:a', 'libmp3lame', '-b:a', '192k', '-threads', '1']
        elif format_name == 'mp4':
            command += ['-map', '0:v:0', '-map', '0:a:0?', '-c:v', 'copy', '-c:a', 'aac',
                        '-b:a', '160k', '-threads', '1', '-movflags', '+faststart']
        else:
            raise ValueError('Formato non supportato')
        command += ['-n', str(temporary)]
        code = subprocess.call(command)
        if code == 0 and temporary.exists() and temporary.stat().st_size > 0:
            temporary.replace(output)
            raw.unlink()
            result = {'ok': True, 'file': output.name}
    except Exception as exc:
        result['error'] = 'Salvataggio fallito: ' + str(exc)
    finally:
        temp_status = status.with_suffix('.tmp')
        temp_status.write_text(json.dumps(result))
        temp_status.replace(status)
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(convert(*sys.argv[1:]))
