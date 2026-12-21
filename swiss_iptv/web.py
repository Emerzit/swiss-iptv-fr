"""Loopback-only control centre. No cloud server, CDN dependency or public admin API."""
from functools import partial
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import threading
import time
import traceback
from urllib.parse import parse_qs, urlparse
import urllib.request
import webbrowser

from .jobs import cancel_job, enqueue, state_db, tail_log
from .publish import eligible
from .scheduling import install
from .settings import write_json
from .verify import ffmpeg_path, manifest
from .workbench import Workbench, catalogue_db


STATIC = {'/': 'index.html', '/app.js': 'app.js', '/style.css': 'style.css'}
DOWNLOADS = {'swiss-fr.m3u', 'swiss-fr-internet.m3u', 'swiss-fr-multicast.m3u',
             'swiss-fr-regional.m3u', 'swiss-fr-news.m3u', 'status.json'}


class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, root, port=8765):
        self.app = Workbench(root)
        self.csrf = secrets.token_urlsafe(32)
        self.project_id = hashlib.sha256(str(self.app.root).encode()).hexdigest()[:16]
        self.preview_slot = threading.BoundedSemaphore(1)
        super().__init__(('127.0.0.1', port), Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = 'SwissIPTV/0.3'

    def log_message(self, *args):
        pass

    def allowed(self, mutation=False):
        port = self.server.server_port
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        if self.headers.get('Host') not in hosts:
            raise PermissionError('Hôte non autorisé.')
        origin = self.headers.get('Origin')
        if origin and origin not in {'http://' + host for host in hosts}:
            raise PermissionError('Origine non autorisée.')
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            raise PermissionError('Accès limité à l’interface locale.')
        if mutation and not secrets.compare_digest(self.headers.get('X-Swiss-IPTV-CSRF', ''), self.server.csrf):
            raise PermissionError('Session expirée. Recharger l’interface.')

    def send(self, data, content_type='application/json; charset=utf-8', status=200, filename=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.security_headers()
        if filename:
            self.send_header('Content-Disposition', 'attachment; filename="' + filename + '"')
        self.end_headers()
        self.wfile.write(data)

    def security_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")

    def error(self, error, code):
        self.send({'error': str(error)}, status=code)

    def dispatch(self, method):
        try:
            self.allowed(method != 'GET')
            parsed = urlparse(self.path)
            query = {key: values[-1] for key, values in parse_qs(parsed.query).items()}
            if method == 'GET':
                return self.get(parsed.path, query)
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                raise ValueError('Un document JSON est requis.')
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 2_500_000:
                raise ValueError('Requête vide ou trop volumineuse.')
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError('Un objet JSON est requis.')
            return self.post(parsed.path, value)
        except PermissionError as error:
            self.error(error, 403)
        except (ValueError, KeyError, TypeError) as error:
            self.error(error, 409 if 'Another update' in str(error) else 400)
        except ConnectionError:
            pass
        except Exception:
            path = self.server.app.root / 'data/logs/interface.log'
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('a', encoding='utf-8') as log:
                traceback.print_exc(file=log)
            self.error('Erreur interne. Consulter le journal de l’interface dans data/logs.', 500)

    def do_GET(self):
        self.dispatch('GET')

    def do_POST(self):
        self.dispatch('POST')

    def get(self, path, query):
        app = self.server.app
        if path in STATIC:
            target = Path(__file__).parent / 'ui' / STATIC[path]
            mime = {'.html': 'text/html', '.js': 'application/javascript', '.css': 'text/css'}[target.suffix]
            return self.send(target.read_bytes(), mime + '; charset=utf-8')
        if path == '/favicon.ico':
            return self.send(b'', 'image/x-icon', 204)
        if path == '/api/health':
            return self.send({'application': 'Swiss IPTV FR', 'version': '0.3.0', 'project_id': self.server.project_id})
        if path == '/api/bootstrap':
            return self.send({'csrf': self.server.csrf, 'dashboard': app.dashboard()})
        if path == '/api/dashboard':
            return self.send(app.dashboard())
        if path == '/api/channels':
            rows = app.catalogue()
            countries = sorted({r['country'] for r in rows if r['country']})
            categories = sorted({v for r in rows for v in (r['category'] or '').split(',') if v})
            term = query.get('q', '').casefold().strip()
            if term:
                rows = [r for r in rows if term in (r['name'] + ' ' + r['id'] + ' ' + (r['category'] or '')).casefold()]
            for key in ('status', 'country'):
                if query.get(key):
                    rows = [r for r in rows if r[key] == query[key]]
            if query.get('category'):
                rows = [r for r in rows if query['category'] in (r['category'] or '').split(',')]
            if query.get('favorite') == '1':
                rows = [r for r in rows if r['favorite']]
            if query.get('generated') == '1':
                rows = [r for r in rows if r['generated']]
            if query.get('selection') == '1':
                rows = [r for r in rows if r['generated'] or r['status'] == 'ready']
            offset = max(0, int(query.get('offset', 0)))
            limit = min(2000, max(1, int(query.get('limit', 50))))
            return self.send({'items': rows[offset:offset + limit], 'total': len(rows), 'countries': countries, 'categories': categories})
        if path == '/api/channel':
            return self.send(app.channel_detail(query['id']))
        if path == '/api/settings':
            return self.send(app.settings())
        if path == '/api/checks':
            with catalogue_db(app.root) as db:
                rows = [dict(r) for r in db.execute('''SELECT k.id,k.checked_at,k.status,k.country,k.network,k.attempt,k.details,c.name
                    FROM checks k JOIN sources s ON s.id=k.source_id JOIN channels c ON c.id=s.channel_id ORDER BY k.id DESC LIMIT 100''')]
                for row in rows:
                    row['decode'] = json.loads(row.pop('details')).get('decode', {})
                return self.send({'items': rows})
        if path == '/api/exploration':
            from .settings import read_json
            return self.send(read_json(app.root / 'data/evidence/autonomy/exploration.json', {}))
        if path == '/api/jobs':
            with state_db(app.root) as db:
                if query.get('id'):
                    row = db.execute('SELECT * FROM jobs WHERE id=?', (query['id'],)).fetchone()
                    if not row:
                        raise ValueError('Tâche introuvable.')
                    return self.send({'job': dict(row), 'log': tail_log(app.root, row['id'])})
                return self.send({'items': [dict(r) for r in db.execute('SELECT * FROM jobs ORDER BY created_at DESC LIMIT 200')]})
        if path == '/api/download':
            name = query.get('name')
            if name == 'catalogue.csv':
                return self.send(app.csv(), 'text/csv; charset=utf-8', filename=name)
            if name == 'sauvegarde.zip':
                return self.send(app.backup(), 'application/zip', filename=name)
            if name == 'chaine.m3u':
                source = self.preview_source(query['id'])
                text = '#EXTM3U\n#EXTINF:-1,' + source['channel_id'].replace('\n', '') + '\n' + source['url'] + '\n'
                return self.send(text.encode(), 'audio/x-mpegurl', filename=name)
            if name not in DOWNLOADS:
                raise ValueError('Téléchargement non autorisé.')
            file = app.root / 'output/public' / name
            if not file.exists():
                raise ValueError('Aucune playlist générée. Lancer une mise à jour.')
            return self.send(file.read_bytes(), 'application/json' if name.endswith('.json') else 'audio/x-mpegurl', filename=name)
        if path == '/api/preview':
            return self.preview(query['id'])
        self.error('Ressource introuvable.', 404)

    def post(self, path, value):
        app = self.server.app
        if path == '/api/jobs':
            return self.send({'id': enqueue(app.root, value['action'], value.get('parameters'))}, status=202)
        if path == '/api/jobs/cancel':
            cancel_job(app.root, value['id'])
            return self.send({'requested': True})
        if path == '/api/preferences':
            return self.send(app.preferences(value))
        if path == '/api/order':
            return self.send(app.order(value['ids']))
        if path == '/api/settings':
            return self.send(app.save_settings(value))
        if path == '/api/schedules':
            return self.send(app.save_schedule(value))
        if path == '/api/schedules/remove':
            return self.send(app.remove_schedule(value['id']))
        if path == '/api/scheduler/install':
            return self.send(install(app.root))
        if path == '/api/import':
            return self.send(app.import_m3u(value))
        if path == '/api/shutdown':
            self.send({'stopping': True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        self.error('Action introuvable.', 404)

    def preview_source(self, sid):
        if not re.fullmatch('[a-f0-9]{24}', sid):
            raise ValueError('Flux invalide.')
        with catalogue_db(self.server.app.root) as db:
            source = db.execute('SELECT * FROM sources WHERE id=? AND active=1', (sid,)).fetchone()
            if not source:
                raise ValueError('Flux introuvable.')
            accepted, reason = eligible(db, source, self.server.app.config()['publication'])
            if not accepted or source['protocol'] not in {'hls', 'dash'} or accepted['operator']:
                raise ValueError('Aperçu indisponible : le flux doit être validé récemment sur Internet (' + reason + ').')
            return dict(source)

    def preview(self, sid):
        source = self.preview_source(sid)
        if not self.server.preview_slot.acquire(blocking=False):
            raise ValueError('Un aperçu est déjà actif. Fermer le lecteur précédent puis réessayer.')
        process = timer = None
        try:
            cfg = self.server.app.config()['verification']
            cfg = {**cfg, '_deadline': time.monotonic() + 25, 'http_timeout': min(cfg['http_timeout'], 10)}
            selected, proofs = manifest(source['url'], source['protocol'], cfg)
            audio = next((p['audio_url'] for p in proofs if p.get('audio_url')), None)
            options = ['-protocol_whitelist', 'http,https,tcp,tls', '-rw_timeout', '10000000', '-user_agent', 'Swiss-IPTV-FR/0.3']
            command = [ffmpeg_path(cfg['ffmpeg']), '-nostdin', '-hide_banner', '-loglevel', 'error'] + options + ['-i', selected]
            if audio:
                command += options + ['-i', audio]
            command += ['-map', '0:v:' + str(proofs[0].get('dash_video_index', 0)),
                '-map', '1:a:0?' if audio else '0:a:' + str(proofs[0].get('dash_audio_index', 0)) + '?',
                '-t', '180', '-vf', 'scale=960:540:force_original_aspect_ratio=decrease,fps=20',
                '-c:v', 'libvpx', '-threads', '2', '-deadline', 'realtime', '-cpu-used', '8', '-b:v', '1000k',
                '-c:a', 'libopus', '-b:a', '64k', '-ac', '2', '-f', 'webm', '-cluster_time_limit', '1000', 'pipe:1']
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            timer = threading.Timer(210, process.kill)
            timer.daemon = True
            timer.start()
            first = process.stdout.read(4096)
            if not first:
                raise ValueError('Le diffuseur n’a pas fourni de vidéo lisible à cet instant. Relancer une vérification.')
            self.send_response(200)
            self.send_header('Content-Type', 'video/webm')
            self.send_header('Connection', 'close')
            self.security_headers()
            self.end_headers()
            self.close_connection = True
            self.wfile.write(first)
            while chunk := process.stdout.read(16_384):
                self.wfile.write(chunk)
                self.wfile.flush()
        except ConnectionError:
            pass
        finally:
            if timer:
                timer.cancel()
            if process:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
                process.stdout.close()
            self.server.preview_slot.release()


def serve(root, port=8765, open_browser=True):
    root = Path(root).resolve()
    url = f'http://127.0.0.1:{port}'
    project = hashlib.sha256(str(root).encode()).hexdigest()[:16]
    try:
        with urllib.request.urlopen(url + '/api/health', timeout=1) as response:
            existing = json.load(response)
        if existing.get('project_id') == project:
            if open_browser:
                webbrowser.open(url)
            return
    except (OSError, ValueError):
        pass
    server = AppServer(root, port)
    url = f'http://127.0.0.1:{server.server_port}'
    write_json(root / 'data/ui-server.json', {'url': url, 'pid': os.getpid(), 'project_id': project})
    if open_browser:
        threading.Timer(0.4, partial(webbrowser.open, url)).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
