"""Local wall-clock schedules, executed by a short native tick rather than a server."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import shlex
import subprocess

from .jobs import ACTIONS, event, insert_job, python_binary, spawn_worker, state_db
from .locking import update_lock
from .settings import write_json, read_json


def local_to_utc(value):
    # astimezone uses the OS timezone rules for the target date, including Windows DST.
    return value.astimezone(timezone.utc)


def next_occurrence(spec, after=None):
    after = after or datetime.now(timezone.utc)
    start = datetime.fromisoformat(spec['start_at'])
    if start.tzinfo:
        raise ValueError('Utiliser une heure locale sans décalage UTC.')
    kind = spec['kind']
    first = local_to_utc(start)
    if kind == 'once':
        return first if first > after else None
    if kind == 'interval':
        minutes = int(spec['interval_minutes'])
        elapsed = max(0, int((after - first).total_seconds() // (minutes * 60)) + 1)
        return first + timedelta(minutes=minutes * elapsed) if first <= after else first
    date = max(start.date(), after.astimezone().date())
    for days in range(370):
        candidate = datetime.combine(date + timedelta(days=days), start.time())
        if kind == 'weekly' and candidate.weekday() not in spec['weekdays']:
            continue
        utc = local_to_utc(candidate)
        # A spring DST gap is skipped; a fall-back wall-clock time runs once.
        if utc > after and utc.astimezone().replace(tzinfo=None) == candidate:
            return utc
    raise ValueError('Prochaine échéance introuvable.')


def validate_schedule(value):
    action = value.get('action')
    name = str(value.get('name', '')).strip()
    spec = value.get('spec', {})
    if action not in ACTIONS or not 1 <= len(name) <= 100:
        raise ValueError('Nom et type de tâche requis.')
    if spec.get('kind') not in {'once', 'daily', 'weekly', 'interval'}:
        raise ValueError('Périodicité invalide.')
    try:
        start = datetime.fromisoformat(spec['start_at'])
    except (ValueError, KeyError, TypeError):
        raise ValueError('Date et heure de départ invalides.') from None
    if start.tzinfo is not None or not 2020 <= start.year <= 2100:
        raise ValueError('Choisir une date locale entre 2020 et 2100.')
    if local_to_utc(start).astimezone().replace(tzinfo=None) != start:
        raise ValueError('Heure locale inexistante lors du changement d’heure. Choisissez une autre heure.')
    normalized = {'kind': spec['kind'], 'start_at': start.isoformat(timespec='minutes')}
    if spec['kind'] == 'interval':
        interval = spec.get('interval_minutes')
        if type(interval) is not int or not 15 <= interval <= 43_200:
            raise ValueError('L’intervalle doit être compris entre 15 minutes et 30 jours.')
        normalized['interval_minutes'] = interval
    if spec['kind'] == 'weekly':
        days = spec.get('weekdays', [])
        if not isinstance(days, list) or not days or any(type(d) is not int or not 0 <= d <= 6 for d in days):
            raise ValueError('Choisir au moins un jour de la semaine.')
        normalized['weekdays'] = sorted(set(days))
    enabled = value.get('enabled', True)
    if type(enabled) is not bool:
        raise ValueError('État d’activation invalide.')
    next_run = next_occurrence(normalized)
    if not next_run and enabled:
        raise ValueError('L’heure de cette tâche ponctuelle est déjà passée.')
    return {'name': name, 'action': action, 'enabled': enabled, 'spec': normalized,
            'next_run': (next_run or local_to_utc(start)).isoformat()}


def tick(root, launch=True, current=None):
    root = Path(root).resolve()
    current = current or datetime.now(timezone.utc)
    launched = []
    try:
        with update_lock(root / 'data/scheduler-tick.lock'), state_db(root) as db:
            db.execute('BEGIN IMMEDIATE')
            capacity = 5 - db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
            for row in db.execute('SELECT * FROM schedules WHERE enabled=1 ORDER BY next_run').fetchall():
                if capacity <= 0:
                    break
                if datetime.fromisoformat(row['next_run']) > current:
                    continue
                # Skip missed repeats: after a sleeping PC, enqueue exactly one catch-up per schedule.
                previous = db.execute("SELECT status FROM jobs WHERE id=?", (row['last_job'],)).fetchone()
                if previous and previous['status'] in {'queued', 'running'}:
                    continue
                job_id = insert_job(db, row['action'], origin='schedule:' + row['id'])
                following = next_occurrence(json.loads(row['spec']), current)
                db.execute('UPDATE schedules SET next_run=?,last_run=?,last_job=?,enabled=? WHERE id=?',
                           ((following or current).isoformat(), current.isoformat(), job_id, int(following is not None), row['id']))
                launched.append(job_id)
                capacity -= 1
            hold = read_json(root / 'data/delivery-hold.json', {})
            if (capacity and hold.get('automatic') and hold.get('retry_at') and
                    datetime.fromisoformat(hold['retry_at']) <= current and
                    db.execute("SELECT 1 FROM schedules WHERE enabled=1 AND action='update'").fetchone() and
                    not db.execute("SELECT 1 FROM jobs WHERE action='update' AND status IN ('running','queued')").fetchone()):
                launched.append(insert_job(db, 'update', origin='incident'))
                hold['retry_at'] = None
                write_json(root / 'data/delivery-hold.json', hold)
            write_json(root / 'data/scheduler-state.json', {'last_tick': current.isoformat(), 'platform': os.name})
    except ValueError as error:
        if 'Another update' in str(error):
            return []
        raise
    if launch and (launched or queued(root)):
        spawn_worker(root, native=True)
    return launched


def queued(root):
    with state_db(root) as db:
        # A killed worker cannot repair its own heartbeat. The new worker must
        # still acquire both OS locks before reclaiming a running job.
        return bool(db.execute("""SELECT 1 FROM jobs WHERE status='queued' OR
            (status='running' AND (heartbeat IS NULL OR julianday(heartbeat)<julianday('now','-3 minutes'))) LIMIT 1""").fetchone())


def install(root):
    root = Path(root).resolve()
    if os.name == 'nt':
        result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
            str(root / 'tools/install_app_scheduler.ps1'), '-PythonExe', python_binary(True)],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=45,
            creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            raise ValueError('Installation du planificateur Windows impossible : ' + result.stderr[-1200:])
    else:
        if not shutil.which('crontab'):
            raise ValueError('crontab est nécessaire : installer cron, puis réessayer l’activation.')
        previous = subprocess.run(['crontab', '-l'], capture_output=True, text=True, timeout=10,
                                  env={**os.environ, 'LC_ALL': 'C'})
        missing = previous.returncode == 1 and not previous.stdout and 'no crontab for' in previous.stderr.lower()
        if previous.returncode and not missing:
            raise ValueError('Impossible de lire la crontab de cet utilisateur.')
        marker = '# Swiss IPTV FR: ' + str(root)
        lines = previous.stdout.splitlines()
        clean = []
        index = 0
        while index < len(lines):
            if lines[index] == marker:
                entry = lines[index+1] if index+1 < len(lines) else ''
                parts = shlex.split(entry)
                if (not entry.startswith('* * * * * ') or len(parts) < 7 or
                        parts[6] != str(root / 'tools/scheduler_tick.py')):
                    raise ValueError('Entrée cron existante modifiée. Vérifier la crontab avant de réinstaller.')
                index += 2
            else:
                clean.append(lines[index])
                index += 1
        command = shlex.join([python_binary(), str(root / 'tools/scheduler_tick.py')])
        if '%' in command or '\n' in command:
            raise ValueError('Le chemin du projet contient un caractère incompatible avec cron.')
        clean += [marker, '* * * * * ' + command + ' >/dev/null 2>&1']
        result = subprocess.run(['crontab', '-'], input='\n'.join(clean) + '\n', capture_output=True, text=True, timeout=10)
        if result.returncode:
            raise ValueError('Installation cron impossible : ' + result.stderr[-1000:])
    event(root, 'schedule', 'Planificateur natif activé')
    tick(root)
    return {'installed': True, 'platform': os.name}
