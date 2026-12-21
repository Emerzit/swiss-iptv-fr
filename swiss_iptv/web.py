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

from . import __version__
from .jobs import cancel_job, enqueue, state_db, tail_log
from .publish import eligible
from .scheduling import install
from .settings import write_json, read_json
from .locking import update_lock
from .maintenance import retention, snapshot, restore, check_version
from .verify import ffmpeg_path, manifest
from .workbench import Workbench, catalogue_db


STATIC = {'/views.js':'views.js', '/client.js':'client.js', '/dialogs.js':'dialogs.js', '/': 'index.html', '/app.js': 'app.js', '/style.css': 'style.css'}
DOWNLOADS = {'swiss-fr.m3u', 'swiss-fr-internet.m3u', 'swiss-fr-multicast.m3u',
             'swiss-fr-regional.m3u', 'swiss-fr-news.m3u', 'status.json'}


def history(db, query, checks):
    offset = max(0, int(query.get('offset', 0)))
    term = '%' + query.get('q', '').strip() + '%'
    if checks:
        sql = """SELECT k.id,k.checked_at,k.status,k.country,k.network,k.attempt,k.details,c.name
                 FROM checks k JOIN sources s ON s.id=k.source_id JOIN channels c ON c.id=s.channel_id
                 WHERE (c.name LIKE ? OR k.status LIKE ?)"""
        stamp, order = 'k.checked_at', 'k.id'
    else:
        sql = 'SELECT * FROM jobs WHERE (action LIKE ? OR message LIKE ?)'
        stamp = order = 'created_at'
    params = [term,term]
    if query.get('date'):
        sql += f" AND date({stamp},'localtime')=?"
        params.append(query['date'])
    rows = [dict(r) for r in db.execute(sql+f' ORDER BY {order} DESC LIMIT 51 OFFSET ?', (*params, offset))]
    for r in rows:
        if checks:
            r['decode'] = json.loads(r.pop('details')).get('decode', {})
    return {'items': rows[:50], 'more': len(rows)>50}


class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, root, port=8765):
        self.app = Workbench(root)
        self.csrf = secrets.token_urlsafe(32)
        self.project_id = hashlib.sha256(str(self.app.root).encode()).hexdigest()[:16]
        self.preview_lock = threading.Lock()
        self.preview_session = None
        self.preview_process = None
        super().__init__(('127.0.0.1', port), Handler)


    def stop_preview(self, session=None):
        with self.preview_lock:
            if session is None or self.preview_session == session:
                self.preview_session = None
                if self.preview_process and self.preview_process.poll() is None:
                    self.preview_process.kill()
                self.preview_process = None

    def server_close(self):
        self.stop_preview()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    server_version = 'SwissIPTV/1.0'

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
            return self.send({'application': 'Swiss IPTV FR', 'version': __version__, 'project_id': self.server.project_id})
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
            if query.get('selection') == '1' and query.get('status') != 'hidden':
                rows = [r for r in rows if r['generated'] or r['status'] == 'ready']
            if query.get('no_guide') == '1':
                rows = [r for r in rows if r['generated'] and not r['guide_id']]
            offset = max(0, int(query.get('offset', 0)))
            limit = min(2000, max(1, int(query.get('limit', 50))))
            return self.send({'items': rows[offset:offset + limit], 'total': len(rows), 'countries': countries, 'categories': categories})
        if path == '/api/channel':
            return self.send(app.channel_detail(query['id']))
        if path == '/api/settings':
            return self.send(app.settings())
        if path == '/api/checks':
            with catalogue_db(app.root) as db:
                return self.send(history(db, query, True))
        if path == '/api/exploration':
            return self.send(read_json(app.root / 'data/evidence/autonomy/exploration.json', {}))
        if path == '/api/jobs':
            with state_db(app.root) as db:
                if query.get('id'):
                    row = db.execute('SELECT * FROM jobs WHERE id=?', (query['id'],)).fetchone()
                    if not row:
                        raise ValueError('Tâche introuvable.')
                    return self.send({'job': dict(row), 'log': tail_log(app.root, row['id']),
                        'result': read_json(app.root/'data/history'/(row['id']+'.json'), {})})
                return self.send(history(db, query, False))
        if path == '/api/download':
            name = query.get('name')
            if name == 'catalogue.csv':
                return self.send(app.csv(), 'text/csv; charset=utf-8', filename=name)
            if name == 'sauvegarde.zip':
                return self.send(app.backup(), 'application/zip', filename=name)
            if name == 'chaine.m3u':
                source, _ = self.preview_source(query['id'])
                text = '#EXTM3U\n#EXTINF:-1,' + source['channel_id'].replace('\n', '') + '\n' + source['url'] + '\n'
                return self.send(text.encode(), 'audio/x-mpegurl', filename=name)
            if name not in DOWNLOADS:
                raise ValueError('Téléchargement non autorisé.')
            file = app.root / 'output/public' / name
            if not file.exists():
                raise ValueError('Aucune playlist générée. Lancer une mise à jour.')
            return self.send(file.read_bytes(), 'application/json' if name.endswith('.json') else 'audio/x-mpegurl', filename=name)
        if path == '/api/preview':
            return self.preview(query['id'], query.get('session', secrets.token_hex(16)))
        self.error('Ressource introuvable.', 404)

    def post(self, path, value):
        app = self.server.app
        if path == '/api/preview/stop':
            if not isinstance(value.get('session'), str):
                raise ValueError('Session invalide.')
            self.server.stop_preview(value['session'])
            return self.send({'stopped': True})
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
        if path == '/api/maintenance':
            with update_lock(app.root/'data/update.lock'), catalogue_db(app.root) as db:
                return self.send(retention(app.root, db, value.get('days',90), value.get('apply') is True))
        if path == '/api/snapshot':
            with update_lock(app.root/'data/update.lock'):
                return self.send({'name': snapshot(app)})
        if path == '/api/restore':
            with update_lock(app.root/'data/restore.lock'):
                return self.send(restore(app, value['name']))
        if path == '/api/version':
            return self.send(check_version(app.root))
        if path == '/api/confirm':
            from .delivery import confirm
            with update_lock(app.root/'data/update.lock'):
                receipt = read_json(app.root/'data/publication-state.json', {})
                if not receipt.get('hashes') or not confirm(app.root, receipt):
                    raise ValueError('La dernière édition envoyée n’est pas encore confirmée sur Pages.')
                return self.send({'verified': True})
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
            details = json.loads(accepted['verification']['details'])
            return dict(source), details.get('quality', {}).get('variant_rank', 0)

    def preview(self, sid, session):
        if not re.fullmatch('[a-f0-9-]{32,36}', session):
            raise ValueError('Session invalide.')
        source, rank = self.preview_source(sid)
        with self.server.preview_lock:
            if self.server.preview_session:
                raise ValueError('Un aperçu est déjà actif. Fermer le lecteur précédent puis réessayer.')
            self.server.preview_session = session
        process = timer = None
        try:
            cfg = self.server.app.config()['verification']
            cfg = {**cfg, '_variant_rank': rank, '_deadline': time.monotonic() + 25, 'http_timeout': min(cfg['http_timeout'], 10)}
            selected, proofs = manifest(source['url'], source['protocol'], cfg)
            audio = next((p['audio_url'] for p in proofs if p.get('audio_url')), None)
            options = ['-protocol_whitelist', 'http,https,tcp,tls', '-rw_timeout', '10000000', '-user_agent', 'Swiss-IPTV-FR/1.0']
            command = [ffmpeg_path(cfg['ffmpeg']), '-nostdin', '-hide_banner', '-loglevel', 'error'] + options + ['-i', selected]
            if audio:
                command += options + ['-i', audio]
            command += ['-map', '0:v:' + str(proofs[0].get('dash_video_index', 0)),
                '-map', '1:a:0?' if audio else '0:a:' + str(proofs[0].get('dash_audio_index', 0)) + '?',
                '-t', '180', '-vf', 'scale=960:540:force_original_aspect_ratio=decrease,fps=20',
                '-c:v', 'libvpx', '-threads', '2', '-deadline', 'realtime', '-cpu-used', '8', '-b:v', '1000k',
                '-c:a', 'libopus', '-b:a', '64k', '-ac', '2', '-f', 'webm', '-cluster_time_limit', '1000', 'pipe:1']
            with self.server.preview_lock:
                if self.server.preview_session != session:
                    return
                process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                self.server.preview_process = process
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
            self.server.stop_preview(session)
            if process:
                process.wait(timeout=5)
                process.stdout.close()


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
