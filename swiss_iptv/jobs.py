"""Persistent local jobs, with one worker shared by the UI and the native scheduler."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
from contextlib import closing
import signal
import sqlite3
import subprocess
import sys
import time
import traceback
import uuid

import yaml

from .catalog import connect, now
from .locking import update_lock
from .settings import load_config, read_json, write_json


ACTIONS = {
    'update': 'Mise à jour complète', 'scan': 'Recherche de nouvelles chaînes',
    'verify': 'Vérification de lecture', 'epg': 'Actualisation des guides TV',
    'generate': 'Génération des playlists', 'publish': 'Publication sur GitHub',
}
TERMINAL = {'succeeded', 'failed', 'cancelled', 'interrupted'}


@contextmanager
def state_db(root):
    path = Path(root) / 'data/ui.sqlite'
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''
      CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY, action TEXT NOT NULL, parameters TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'queued', created_at TEXT NOT NULL,
        started_at TEXT, finished_at TEXT, heartbeat TEXT, pid INTEGER,
        progress INTEGER, message TEXT NOT NULL DEFAULT '', cancel INTEGER NOT NULL DEFAULT 0,
        origin TEXT NOT NULL DEFAULT 'manual', exit_code INTEGER);
      CREATE TABLE IF NOT EXISTS schedules (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, action TEXT NOT NULL, enabled INTEGER NOT NULL,
        spec TEXT NOT NULL, next_run TEXT NOT NULL, last_run TEXT, last_job TEXT);
      CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, kind TEXT NOT NULL,
        message TEXT NOT NULL, details TEXT NOT NULL DEFAULT '{}');
      CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    ''')
    try:
        yield db
        db.commit()
    finally:
        db.close()


def event(root, kind, message, details=None):
    with state_db(root) as db:
        db.execute('INSERT INTO events(created_at,kind,message,details) VALUES (?,?,?,?)',
                   (now(), kind, message, json.dumps(details or {}, ensure_ascii=False)))


def dirty(root, value=True):
    with state_db(root) as db:
        db.execute("INSERT OR REPLACE INTO meta VALUES ('dirty',?)", (json.dumps(value),))


def python_binary(windowless=False):
    path = Path(sys.executable)
    target = path.with_name('pythonw.exe' if windowless else 'python.exe') if os.name == 'nt' else path
    return str(target if target.exists() else path)


def spawn_worker(root, native=False):
    root = Path(root).resolve()
    if native and os.name == 'nt':
        # A separate task avoids inheriting the short scheduler tick's Windows process job.
        result = subprocess.run(['schtasks.exe', '/Run', '/TN', 'Swiss IPTV FR - Traitement'],
            capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            raise ValueError('Le traitement Windows ne peut pas démarrer. Réactiver le planificateur dans l’interface.')
        return
    log = root / 'data/logs/worker.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('ab') as output:
        subprocess.Popen([python_binary(True), str(root / 'tools/app_worker.py')], cwd=root,
                         stdout=output, stderr=output, stdin=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                         start_new_session=os.name != 'nt')


def insert_job(db, action, parameters=None, origin='manual'):
    if action not in ACTIONS:
        raise ValueError('Type de tâche inconnu.')
    parameters = parameters or {}
    if not isinstance(parameters, dict) or len(parameters) > 1 or (parameters and action != 'verify'):
        raise ValueError('Une seule cible de vérification est possible.')
    if 'channel_ids' in parameters:
        channels = parameters['channel_ids']
        if not isinstance(channels, list) or not 1 <= len(channels) <= 100 or any(
                not isinstance(c, str) or not 1 <= len(c) <= 200 for c in channels):
            raise ValueError('Choisir 1 à 100 chaînes.')
    if set(parameters) - {'source_ids', 'channel_id', 'channel_ids'}:
        raise ValueError('Paramètres de tâche inconnus.')
    ids = parameters.get('source_ids', [])
    if not isinstance(ids, list) or len(ids) > 100 or any(not isinstance(value, str) or not re.fullmatch('[a-f0-9]{24}', value) for value in ids):
        raise ValueError('Sélectionner au maximum 100 flux du catalogue.')
    if 'channel_id' in parameters and (not isinstance(parameters['channel_id'], str) or len(parameters['channel_id']) > 200):
        raise ValueError('Identifiant de chaîne invalide.')
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    if db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0] >= 5:
        raise ValueError('Cinq tâches sont déjà en attente ou en cours.')
    job_id = uuid.uuid4().hex
    db.execute('INSERT INTO jobs(id,action,parameters,created_at,origin,message) VALUES (?,?,?,?,?,?)',
               (job_id, action, json.dumps(parameters), now(), origin, 'En attente'))
    return job_id


def enqueue(root, action, parameters=None, origin='manual', launch=True):
    with update_lock(Path(root) / 'data/restore.lock'), state_db(root) as db:
        job_id = insert_job(db, action, parameters, origin)
    event(root, 'job', ACTIONS[action] + ' demandée', {'job_id': job_id})
    if launch:
        spawn_worker(root)
    return job_id


def cancel_job(root, job_id):
    with state_db(root) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
        if not row:
            raise ValueError('Tâche introuvable.')
        if row['status'] == 'queued':
            db.execute("UPDATE jobs SET status='cancelled',cancel=1,finished_at=?,message='Annulée avant démarrage' WHERE id=?", (now(), job_id))
        elif row['status'] == 'running':
            db.execute("UPDATE jobs SET cancel=1,message='Arrêt demandé…' WHERE id=?", (job_id,))
    event(root, 'job', 'Annulation demandée', {'job_id': job_id})


def scrub(text):
    text = re.sub(r'/tok_[^/\s"\\]+/', '/SESSION_MASQUEE/', text)
    return re.sub(r'([?&](?:[\w-]*session[\w-]*|token|auth|signature|sig|expires|key|z32)=)[^&\s"\\]*',
                  r'\1MASQUE', text, flags=re.I)


def tail_log(root, job_id, limit=48_000):
    if not re.fullmatch('[a-f0-9]{32}', job_id):
        raise ValueError('Identifiant de tâche invalide.')
    path = Path(root) / 'data/logs' / (job_id + '.log')
    if not path.exists():
        return ''
    with path.open('rb') as stream:
        stream.seek(max(0, path.stat().st_size - limit))
        return scrub(stream.read(limit).decode('utf-8', errors='replace'))


def terminate_tree(process):
    if process.poll() is not None:
        return
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True,
                       timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=5)
        except ProcessLookupError:
            pass
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


def worker(root):
    root = Path(root).resolve()
    owns_lock = False
    try:
        with update_lock(root / 'data/ui-worker.lock'):
            # The worker may have died while its child still owns the update lock.
            with update_lock(root / 'data/update.lock'), state_db(root) as db:
                db.execute('BEGIN IMMEDIATE')
                for lost in db.execute("SELECT * FROM jobs WHERE status='running'").fetchall():
                    db.execute("UPDATE jobs SET status='interrupted',finished_at=?,message='Traitement interrompu' WHERE id=?",
                               (now(), lost['id']))
                    if lost['cancel'] or not lost['origin'].startswith('schedule:'):
                        continue
                    schedule = db.execute('SELECT * FROM schedules WHERE last_job=?', (lost['id'],)).fetchone()
                    if schedule and (schedule['enabled'] or json.loads(schedule['spec'])['kind'] == 'once'):
                        retry = insert_job(db, schedule['action'], origin='recovery:' + schedule['id'])
                        db.execute('UPDATE schedules SET last_job=? WHERE id=?', (retry, schedule['id']))
            owns_lock = True
            while True:
                with state_db(root) as db:
                    db.execute('BEGIN IMMEDIATE')
                    row = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
                    if not row:
                        return
                    job = dict(row)
                    db.execute("UPDATE jobs SET status='running',started_at=?,heartbeat=?,message='Démarrage' WHERE id=?", (now(), now(), job['id']))
                path = root / 'data/logs' / (job['id'] + '.log')
                path.parent.mkdir(parents=True, exist_ok=True)
                process = None
                try:
                    with path.open('wb') as output:
                        process = subprocess.Popen([python_binary(), '-u', str(root / 'tools/app_job.py'), job['id']],
                            cwd=root, stdout=output, stderr=output, stdin=subprocess.DEVNULL,
                            env={**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUNBUFFERED': '1'},
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), start_new_session=os.name != 'nt')
                        started = time.monotonic()
                        cancelled = timed_out = False
                        while process.poll() is None:
                            with state_db(root) as db:
                                cancelled = bool(db.execute('SELECT cancel FROM jobs WHERE id=?', (job['id'],)).fetchone()[0])
                                lines = tail_log(root, job['id'], 8_000).splitlines()
                                message = next((line.strip()[:240] for line in reversed(lines) if line.strip()), 'Traitement en cours')
                                db.execute('UPDATE jobs SET heartbeat=?,pid=?,message=? WHERE id=?', (now(), process.pid, message, job['id']))
                            if cancelled or time.monotonic() - started > 7200:
                                timed_out = not cancelled
                                terminate_tree(process)
                                break
                            time.sleep(0.5)
                        code = process.wait()
                    state = 'cancelled' if cancelled else ('succeeded' if code == 0 else 'failed')
                    message = 'Annulée' if cancelled else ('Terminée' if code == 0 else 'Échec : consulter le journal')
                    if code and not cancelled:
                        detail = tail_log(root, job['id'], 8000).strip().splitlines()
                        if detail and detail[-1].startswith('ValueError: '):
                            message = re.sub(r'https?://[^ ]+', '[adresse]', detail[-1][12:])[:220]
                    if timed_out:
                        state, message = 'failed', 'Limite de deux heures atteinte'
                except Exception:
                    if process:
                        terminate_tree(process)
                    with path.open('a', encoding='utf-8') as output:
                        traceback.print_exc(file=output)
                    state, code, message = 'failed', 1, 'Erreur de lancement : consulter le journal'
                with state_db(root) as db:
                    db.execute('UPDATE jobs SET status=?,finished_at=?,heartbeat=?,exit_code=?,message=? WHERE id=?',
                               (state, now(), now(), code, message, job['id']))
                event(root, 'job', ACTIONS[job['action']] + ' · ' + message, {'job_id': job['id']})
                if (state == 'failed' and job['origin'] != 'manual' and
                        read_json(root/'data/app-settings.json', {}).get('application', {}).get('notifications', True)):
                    from .maintenance import notify
                    try:
                        notify(root, 'Échec de la tâche planifiée. Consultez l’historique de Swiss IPTV FR.')
                    except OSError:
                        pass
    except ValueError as error:
        if 'Another update' not in str(error):
            raise
    finally:
        # Close the enqueue/worker-exit race: a job arriving just before unlock still gets a worker.
        if owns_lock:
            with state_db(root) as db:
                pending = db.execute("SELECT 1 FROM jobs WHERE status='queued' LIMIT 1").fetchone()
            if pending:
                spawn_worker(root)


def connection_context(root):
    result = subprocess.run([python_binary(), str(Path(root) / 'tools/context.py')], capture_output=True,
                            text=True, encoding='utf-8', timeout=30, check=True,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    country = json.loads(result.stdout)['country']
    if country != 'CH':
        raise ValueError('La connexion de test n’est pas identifiée en Suisse ; aucune validation CH n’est inventée.')
    return country, (yaml.safe_load((Path(root) / 'data/local-profile.yaml').read_text(encoding='utf-8')) or {}).get('isp', 'unknown') if (Path(root) / 'data/local-profile.yaml').exists() else 'unknown'


def perform(root, job_id):
    root = Path(root).resolve()
    os.chdir(root)
    with state_db(root) as state:
        job = dict(state.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone())
    parameters = json.loads(job['parameters'])
    action = job['action']
    print(ACTIONS[action], '—', now(), flush=True)
    if action == 'update':
        from .update import update
        update(root)
        return
    from .autonomy import explore
    from .epg import verify_guides
    from .intake import sync_inputs
    from .pipeline import finish, targets, verify_selection
    config = load_config(root / 'config.yaml')
    with update_lock(root / 'data/update.lock'), closing(connect(root / 'data/catalog.sqlite')) as db:
        if action in {'scan', 'verify'}:
            if action == 'verify':
                sources = targets(db, config, root, parameters)
            country, isp = connection_context(root)
            if action == 'scan':
                print('Import des sources publiques', flush=True)
                sync_inputs(db, config)
                anchor_ids = set()
                for filename in config['publication'].get('review_files', []):
                    path = root / filename
                    if path.exists():
                        anchor_ids.update(r['source_id'] for r in (yaml.safe_load(path.read_text(encoding='utf-8')) or {}).get('reviews', [])
                                          if r['decision'] == 'approved' and r['scope'] == 'public_links' and r['access_ch'])
                anchors = [dict(s) for s in db.execute('SELECT * FROM sources') if s['id'] in anchor_ids]
                print(json.dumps(explore(db, config, anchors, country, isp), ensure_ascii=False), flush=True)
            else:
                verify_selection(db, config, sources, country, isp)
        if action == 'epg':
            verify_guides(db, config)
        finish(root, db, config, action)

def execute(root, job_id):
    from .maintenance import notify, check_version, retention
    root = Path(root).resolve()
    with state_db(root) as db:
        action = db.execute('SELECT action FROM jobs WHERE id=?',(job_id,)).fetchone()[0]
    started = now()
    perform(root, job_id)
    status = read_json(root/'output/public/status.json', {})
    cfg = load_config(root/'config.yaml').get('application', {})
    changes = status.get('changes', {})
    with closing(connect(root/'data/catalog.sqlite')) as db:
        checks = [dict(row) for row in db.execute('''SELECT c.name,s.channel_id,k.status FROM checks k
            JOIN sources s ON s.id=k.source_id JOIN channels c ON c.id=s.channel_id WHERE k.id IN
            (SELECT max(id) FROM checks WHERE checked_at>=? GROUP BY source_id)''', (started,))]
        favorites = {r[0] for r in db.execute('SELECT channel_id FROM channel_preferences WHERE favorite=1')}
        alerts = sorted(favorites & (set(changes.get('removed', [])) | set(changes.get('lower', []))))
        if action == 'update':
            try:
                days = cfg.get('retention_days', 90)
                retention(root, db, days, apply=cfg.get('cleanup', False))
                check_version(root)
            except (OSError, ValueError) as error:
                print('Entretien différé', error)
    receipt = read_json(root / 'data/publication-state.json', {})
    issues = []
    if receipt.get('generated_at') == status.get('generated_at') and not receipt.get('verified_at'):
        issues.append('Envoi Git effectué, confirmation Pages en attente.')
    if action in ('epg', 'update'):
        for guide in read_json(root/'output/audit/epg.json', []):
            if guide['status'] != 'available':
                issues.append('Guide ' + guide['url'] + ' · ' + guide['status'])
    if action in ('scan','update'):
        for feed in read_json(root/'data/inputs/sync-report.json', []):
            if feed['status'] in ('error','cache_corrupted'):
                issues.append('Collection à vérifier · ' + feed['file'])
    result = dict(at=now(), action=action, checks=checks, changes=changes, issues=issues, favorites=alerts,
                  count=len(status.get('channels', [])), online=receipt.get('generated_at') == status.get('generated_at')
                  and bool(receipt.get('verified_at')))
    write_json(root/'data/history'/ (job_id + '.json'), result)
    write_json(root/'data/last-run.json', result)
    if alerts and cfg.get('notifications', True) and result['online']:
        try:
            notify(root, 'Qualité ou disponibilité en baisse pour vos favoris · ' + ', '.join(alerts))
        except OSError:
            pass
