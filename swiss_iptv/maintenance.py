"""Private maintenance. Restore only locally created snapshots, with automation paused."""

from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
import time
import urllib.request
import zipfile

from . import __version__
from .catalog import now
from .locking import update_lock
from .settings import write_json


def retention(root, db, days, apply=False):
    if type(days) is not int or not 30 <= days <= 3650:
        raise ValueError('Choisir une durée de 30 à 3650 jours.')
    base = root / 'data/evidence/autonomy'
    keep = {r[0] for r in db.execute('SELECT sha256 FROM origins UNION SELECT evidence_sha256 FROM reviews')}
    for table, column in [('reviews', 'notes'), ('exploration', 'details')]:
        if db.execute('SELECT 1 FROM sqlite_master WHERE name=?', (table,)).fetchone():
            for row in db.execute(f'SELECT {column} FROM {table}'):
                keep.update(re.findall('[a-f0-9]{64}', row[0]))
    cutoff = time.time() - days * 86400
    total = reclaim = count = 0
    examples = []
    for path in base.rglob('*'):
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(base.resolve()):
            continue
        info = path.stat()
        total += info.st_size
        if (
            info.st_mtime >= cutoff
            or path.stem in keep
            or not re.fullmatch(r'[a-f0-9]{64}\.(?:js|json|html)', path.name)
        ):
            continue
        if len(examples) < 5:
            examples.append(str(path.relative_to(base)))
        count += 1
        reclaim += info.st_size
        if apply:
            path.unlink()
    result = dict(total=total, reclaim=reclaim, count=count, days=days, examples=examples, applied=apply, at=now())
    write_json(root / 'data/maintenance.json', result)
    return result


def snapshot(app):
    directory = app.root / 'data/app-backups'
    directory.mkdir(exist_ok=True)
    path = directory / datetime.now().strftime('local-%Y%m%d-%H%M%S-%f.zip')
    body = app.backup()
    with path.open('xb') as stream:
        stream.write(body)
    path.with_suffix('.sha256').write_text(hashlib.sha256(body).hexdigest(), encoding='ascii')
    return path.name


def snapshots(root):
    return [
        p.name
        for p in sorted((root / 'data/app-backups').glob('local-*.zip'), reverse=True)
        if p.with_suffix('.sha256').is_file()
    ][:30]


def restore(app, name):
    from .jobs import state_db, dirty, event

    data = app.root / 'data'
    if (
        not isinstance(name, str)
        or not re.fullmatch(r'local-\d{8}-\d{6}-\d{6}\.zip', name)
        or name not in snapshots(app.root)
    ):
        raise ValueError('Sauvegarde locale inconnue.')
    path = data / 'app-backups' / name
    if hashlib.sha256(path.read_bytes()).hexdigest() != path.with_suffix('.sha256').read_text(encoding='ascii'):
        raise ValueError('Empreinte de sauvegarde incorrecte.')
    with (
        update_lock(data / 'scheduler-tick.lock'),
        update_lock(data / 'ui-worker.lock'),
        update_lock(data / 'update.lock'),
    ):
        with state_db(app.root) as db:
            if db.execute("SELECT 1 FROM jobs WHERE status IN ('running','queued')").fetchone():
                raise ValueError('Attendre la fin de la file de tâches.')
        with tempfile.TemporaryDirectory(dir=data) as tmp, zipfile.ZipFile(path) as archive:
            for filename in ('catalog.sqlite', 'ui.sqlite'):
                target = Path(tmp) / filename
                target.write_bytes(archive.read('data/' + filename))
                with closing(sqlite3.connect(target)) as source:
                    if (
                        source.execute('PRAGMA quick_check').fetchone()[0] != 'ok'
                        or source.execute('PRAGMA foreign_key_check').fetchone()
                    ):
                        raise ValueError('Sauvegarde SQLite endommagée.')
                    if filename == 'ui.sqlite':
                        source.execute('UPDATE schedules SET enabled=0')
                        source.execute(
                            "UPDATE jobs SET status='interrupted',finished_at=? WHERE status IN ('running','queued')",
                            (now(),),
                        )
                        source.commit()
            settings = (
                json.loads(archive.read('data/app-settings.json'))
                if 'data/app-settings.json' in archive.namelist()
                else {}
            )
            settings['application'] = {**settings.get('application', {}), 'auto_publish': False}
            safety = snapshot(app)
            # sqlite backup also handles WAL. Do not replace YAML, credentials or the machine profile.
            for filename in ('ui.sqlite', 'catalog.sqlite'):
                with (
                    closing(sqlite3.connect(Path(tmp) / filename)) as source,
                    closing(sqlite3.connect(data / filename)) as dest,
                ):
                    if filename == 'catalog.sqlite':
                        # Preserve current editorial refusals and require fresh playback after recovery.
                        holds = dest.execute(
                            "SELECT * FROM reviews WHERE decision!='approved' OR access_ch=0 OR scope!='public_links'"
                        ).fetchall()
                        for row in holds:
                            if source.execute('SELECT 1 FROM sources WHERE id=?', (row[0],)).fetchone():
                                source.execute('INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,?,?,?,?,?,?)', row)
                        source.execute(
                            "DELETE FROM reviews WHERE decision='approved' AND scope='public_links' AND access_ch=1"
                        )
                        # Keep history, but prevent a restored success from passing as a new sample.
                        source.execute(
                            """INSERT INTO checks(source_id,run_id,checked_at,country,network,attempt,status,details)
                            SELECT DISTINCT source_id,'restore',?,country,network,1,'restored','{}' FROM checks""",
                            (now(),),
                        )
                        source.commit()
                    source.backup(dest)
            write_json(data / 'app-settings.json', settings)
            write_json(data / 'delivery-hold.json', {})
            dirty(app.root)
            event(app.root, 'restore', 'Sauvegarde restaurée. Horaires et publication en pause.')
            return {'safety': safety}


def check_version(root):
    url = 'https://raw.githubusercontent.com/Emerzit/swiss-iptv-fr/main/swiss_iptv/__init__.py'
    result = {'checked_at': now(), 'installed': __version__}
    try:
        with urllib.request.urlopen(url, timeout=8) as response:
            match = re.search(r"__version__ = '([0-9]+\.[0-9]+\.[0-9]+)'", response.read(4096).decode())
        if match:
            result['latest'] = match[1]
            result['available'] = tuple(map(int, match[1].split('.'))) > tuple(map(int, __version__.split('.')))
    except (OSError, ValueError):
        result['error'] = 'Vérification impossible'
    write_json(root / 'data/version-check.json', result)
    return result


def notify(root, text):
    # No untrusted text is interpolated into PowerShell.
    if os.name != 'nt':
        return
    script = """Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Warning
$n.Visible = $true
$n.ShowBalloonTip(8000,'Swiss IPTV FR',$env:SWISS_IPTV_ALERT,[System.Windows.Forms.ToolTipIcon]::Warning)
Start-Sleep -Seconds 9
$n.Dispose()"""
    subprocess.Popen(
        ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
        creationflags=subprocess.CREATE_NO_WINDOW,
        env={**os.environ, 'SWISS_IPTV_ALERT': text[:220]},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
