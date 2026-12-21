"""Application operations over the existing catalogue and local configuration."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from urllib.parse import urlparse
import uuid
import zipfile

import yaml

from . import __version__
from .catalog import connect, import_playlist, now
from .jobs import ACTIONS, dirty, event, state_db
from .lineup import lineup_key
from .locking import update_lock
from .publish import eligible, source_quality, channel_metadata
from .scheduling import next_occurrence, validate_schedule
from .settings import load_config, read_json, write_json
from .verify import ffmpeg_path
from .pipeline import permitted
from .quality import reliability
from .maintenance import snapshots


def age_hours(stamp):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).total_seconds() / 3600 if stamp else None


def http_url(value):
    parsed = urlparse(value)
    if (parsed.scheme not in {'https', 'http'} or not parsed.hostname or parsed.username or parsed.password or
            parsed.hostname in {'localhost', '127.0.0.1', '::1'}):
        raise ValueError('Une URL HTTP(S) publique, sans identifiant intégré, est requise.')
    return value


@contextmanager
def catalogue_db(root):
    db = connect(Path(root) / 'data/catalog.sqlite')
    try:
        with db:
            yield db
    finally:
        db.close()


class Workbench:
    def __init__(self, root):
        self.root = Path(root).resolve()
        with catalogue_db(self.root):
            pass
        with state_db(self.root) as db:
            if not db.execute("SELECT 1 FROM meta WHERE key='initialized'").fetchone():
                start = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
                spec = {'kind': 'daily', 'start_at': start.isoformat(timespec='minutes')}
                db.execute('INSERT INTO schedules(id,name,action,enabled,spec,next_run) VALUES (?,?,?,?,?,?)',
                    (uuid.uuid4().hex, 'Mise à jour quotidienne', 'update', 1, json.dumps(spec), next_occurrence(spec).isoformat()))
                db.execute("INSERT INTO meta VALUES ('initialized','true')")

    def config(self):
        return load_config(self.root / 'config.yaml')

    def catalogue(self):
        config = self.config()
        published = read_json(self.root / 'output/public/status.json', {})
        generated = {c['id']: c for c in published.get('channels', [])}
        with catalogue_db(self.root) as db:
            stats = reliability(db)
            preferences = {r['channel_id']: dict(r) for r in db.execute('SELECT * FROM channel_preferences')}
            checks = {r['source_id']: dict(r) for r in db.execute('SELECT * FROM checks WHERE id IN (SELECT MAX(id) FROM checks GROUP BY source_id)')}
            sources = {}
            for row in db.execute('SELECT * FROM sources WHERE active=1 ORDER BY official DESC,priority,id'):
                source = dict(row)
                check = checks.get(source['id'])
                details = json.loads(check['details']) if check else {}
                accepted, reason = eligible(db, row, config['publication'])
                source.update(check=check, decode=details.get('decode', {}), eligible=bool(accepted), reason=reason,
                              quality=source_quality(accepted, stats) if accepted else (0, 0, 0, 0, 0))
                sources.setdefault(source['channel_id'], []).append(source)
            rows = []
            for raw in db.execute('SELECT * FROM channels'):
                channel = channel_metadata(raw, config)
                pref = preferences.get(channel['id'], {})
                candidates = sources.get(channel['id'], [])
                candidates.sort(key=lambda s: (s['eligible'], s['quality'],
                    bool(s['check'] and s['check']['status'] == 'playable'), (s['check'] or {}).get('checked_at', '')), reverse=True)
                best = candidates[0] if candidates else {}
                check = best.get('check') or {}
                enabled = bool(pref.get('enabled', 1))
                if not enabled:
                    status = 'hidden'
                elif not candidates:
                    status = 'no_source'
                elif best.get('eligible'):
                    status = 'ready'
                elif check.get('status') == 'playable':
                    status = 'stale' if best.get('reason') in {'check_expired', 'review_expired'} else 'pending'
                elif check:
                    status = 'error'
                else:
                    status = 'untested'
                item = generated.get(channel['id'], {})
                channel.update(number=item.get('number'), guide_id=item.get('guide_id'),
                    stability=stats.get(best.get('id'), {}), audio_status=item.get('audio_status'),
                    testable=any(permitted(db, s, config) for s in candidates),
                    enabled=enabled, favorite=bool(pref.get('favorite')), sort_order=pref.get('sort_order'),
                    status=status, generated=channel['id'] in generated, source_count=len(candidates),
                    source_id=best.get('id'), protocol=best.get('protocol'), reason=best.get('reason', 'no_source'),
                    checked_at=check.get('checked_at'), check_status=check.get('status'),
                    width=best.get('decode', {}).get('width'), height=best.get('decode', {}).get('height'),
                    fps=best.get('decode', {}).get('fps'), preview=bool(best.get('eligible') and best.get('protocol') in {'hls','dash'}),
                    order_key=lineup_key(channel, config))
                rows.append(channel)
            rows.sort(key=lambda r: (r['sort_order'] is None, r['sort_order'] or 0, r['order_key']))
            return rows

    def channel_detail(self, channel_id):
        config = self.config()
        with catalogue_db(self.root) as db:
            channel = db.execute('SELECT * FROM channels WHERE id=?', (channel_id,)).fetchone()
            if not channel:
                raise ValueError('Chaîne introuvable.')
            chosen = next((r for r in read_json(self.root/'output/public/status.json', {}).get('channels', [])
                           if r['id']==channel_id), {})
            sources = []
            stats = reliability(db)
            for source in db.execute('SELECT * FROM sources WHERE channel_id=? ORDER BY official DESC,priority', (channel_id,)):
                accepted, reason = eligible(db, source, config['publication'])
                checks = [dict(r) for r in db.execute('SELECT * FROM checks WHERE source_id=? ORDER BY id DESC LIMIT 8', (source['id'],))]
                for check in checks:
                    check['details'] = json.loads(check['details'])
                review = db.execute('SELECT * FROM reviews WHERE source_id=?', (source['id'],)).fetchone()
                origins = [dict(r) for r in db.execute('SELECT * FROM origins WHERE source_id=? ORDER BY observed_at DESC LIMIT 5', (source['id'],))]
                sources.append({**dict(source), 'selected': chosen.get('source_id') == source['id'],
                    'guide_id': chosen.get('guide_id'), 'can_test': permitted(db,source,config),
                    'exception': config.get('source_language_overrides',{}).get(source['id'],{}).get('reason'),
                    'eligible': bool(accepted and source['active']), 'stability': stats.get(source['id'], {}),
                    'audio_status': accepted.get('audio_status') if accepted else None, 'reason': reason,
                    'checks': checks, 'review': dict(review) if review else None, 'origins': origins})
            return {'channel': channel_metadata(channel, config), 'sources': sources}

    def dashboard(self):
        # Avoid rebuilding the entire catalogue on each heartbeat.
        paths = [self.root/p for p in ('data/catalog.sqlite','data/catalog.sqlite-wal','config.yaml','output/public/status.json')]
        key = tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in paths)
        cache = getattr(self, '_stats', None)
        if cache and cache[0] == key and age_hours(cache[1]) < 1/60:
            rows = cache[2]
        else:
            rows = self.catalogue()
            self._stats = (key, now(), rows)
        published = read_json(self.root / 'output/public/status.json', {})
        with state_db(self.root) as db:
            cycle = db.execute("SELECT * FROM jobs WHERE action='update' ORDER BY created_at DESC LIMIT 1").fetchone()
            success = db.execute("SELECT * FROM jobs WHERE action='update' AND status='succeeded' ORDER BY finished_at DESC LIMIT 1").fetchone()
            jobs = [dict(r) for r in db.execute('SELECT * FROM jobs ORDER BY created_at DESC LIMIT 30')]
            schedules = self.schedules(db)
            events = [dict(r) for r in db.execute('SELECT * FROM events ORDER BY id DESC LIMIT 12')]
            changed = db.execute("SELECT value FROM meta WHERE key='dirty'").fetchone()
        remote_path = self.root / 'data/github.local.yaml'
        remote = yaml.safe_load(remote_path.read_text(encoding='utf-8')) if remote_path.exists() else {}
        repository = (remote or {}).get('repository', '')
        matched = re.fullmatch(r'https://github\.com/([^/]+)/([^/]+?)(?:\.git)?', repository)
        base = f'https://{matched[1].lower()}.github.io/{matched[2]}/' if matched else None
        try:
            ffmpeg = Path(ffmpeg_path(self.config()['verification']['ffmpeg'])).name
        except Exception:
            ffmpeg = None
        with catalogue_db(self.root) as db:
            latest_check = db.execute('SELECT MAX(checked_at) FROM checks').fetchone()[0]
            source_count = db.execute('SELECT COUNT(*) FROM sources WHERE active=1').fetchone()[0]
            guide_url = published.get('epg', {}).get('swiss-fr-internet', {}).get('url', '')
            guide = db.execute('SELECT checked_at,status FROM epg_checks WHERE url=? ORDER BY id DESC LIMIT 1', (guide_url,)).fetchone()
        cycle_report = read_json(self.root / 'data/history' / (success['id']+'.json'), {}) if success else {}
        return {'version': __version__, 'cycle': dict(cycle) if cycle else None,
            'last_success': success['finished_at'] if success else None, 'cycle_report': cycle_report, 'now': now(), 'local_timezone': datetime.now().astimezone().tzname(),
            'counts': {'catalogue': len(rows), 'no_source': sum(r['status']=='no_source' for r in rows),
                'hd': sum((c.get('height') or 0)>=720 for c in published.get('channels', [])), 'sources': source_count, 'ready': sum(r['status'] == 'ready' for r in rows),
                'generated': len(published.get('channels', [])), 'favorites': sum(r['favorite'] for r in rows),
                'pending': sum(r['status'] in {'pending', 'untested'} for r in rows),
                'errors': sum(r['status'] == 'error' for r in rows)},
            'jobs': jobs, 'schedules': schedules, 'events': events, 'dirty': bool(changed and json.loads(changed[0])),
            'generated_at': published.get('generated_at'), 'latest_check': latest_check,
            'playlists': published.get('playlists', {}), 'epg': published.get('epg', {}),
            'reference': {k: v for k, v in published.get('reference', {}).items() if k != 'channels'},
            'changes': published.get('changes', {}), 'site_url': base, 'kodi_url': base + 'swiss-fr-internet.m3u' if base else None,
            'repository': repository, 'publication_configured': bool((remote or {}).get('enabled')),
            'scheduler': read_json(self.root / 'data/scheduler-state.json', {}),
            'diagnostics': {'ffmpeg': ffmpeg, 'git': bool(shutil.which('git')), 'guide': dict(guide) if guide else None},
            'online': {k:v for k,v in read_json(self.root/'data/online.json', {}).items()
                       if k in ('verified_at','playlists','generated_at','changes')},
            'hold': read_json(self.root/'data/delivery-hold.json', {}),
            'last_run': read_json(self.root/'data/last-run.json', {}),
            'upgrade': read_json(self.root/'data/version-check.json', {}),
            'publication': read_json(self.root / 'data/publication-state.json', {}),
            'auto_publish': self.config().get('application', {}).get('auto_publish', True), 'actions': ACTIONS}

    def preferences(self, value):
        ids = value.get('ids', [])
        updates = value.get('changes', {})
        if not isinstance(ids, list) or not 1 <= len(ids) <= 2000 or set(updates) - {'enabled', 'favorite'} or not updates:
            raise ValueError('Choisir des chaînes et une modification valide.')
        if any(type(v) is not bool for v in updates.values()):
            raise ValueError('Une activation doit être vraie ou fausse.')
        with update_lock(self.root / 'data/update.lock'), catalogue_db(self.root) as db:
            for cid in ids:
                if not db.execute('SELECT 1 FROM channels WHERE id=?', (cid,)).fetchone():
                    raise ValueError('Chaîne inconnue : ' + str(cid))
            for cid in ids:
                db.execute('INSERT OR IGNORE INTO channel_preferences(channel_id) VALUES (?)', (cid,))
                for key, state in updates.items():
                    db.execute(f'UPDATE channel_preferences SET {key}=? WHERE channel_id=?', (int(state), cid))
        if 'enabled' in updates:
            dirty(self.root)
        event(self.root, 'selection', f'{len(ids)} chaîne(s) modifiée(s)', updates)
        return {'updated': len(ids)}

    def order(self, ids):
        if not isinstance(ids, list) or len(ids) > 2000 or len(set(ids)) != len(ids):
            raise ValueError('Ordre de chaînes invalide.')
        with update_lock(self.root / 'data/update.lock'), catalogue_db(self.root) as db:
            for cid in ids:
                if not db.execute('SELECT 1 FROM channels WHERE id=?', (cid,)).fetchone():
                    raise ValueError('Chaîne inconnue.')
            old = [r[0] for r in db.execute('SELECT channel_id FROM channel_preferences WHERE sort_order IS NOT NULL ORDER BY sort_order')]
            if ids:
                incoming = iter(ids)
                # Keep positions of temporarily absent or hidden channels.
                present = set(ids)
                ordered = [next(incoming) if cid in present else cid for cid in old]
                ids = ordered + list(incoming)
            db.execute('UPDATE channel_preferences SET sort_order=NULL')
            for index, cid in enumerate(ids, 1):
                db.execute('INSERT OR IGNORE INTO channel_preferences(channel_id) VALUES (?)', (cid,))
                db.execute('UPDATE channel_preferences SET sort_order=? WHERE channel_id=?', (index, cid))
        dirty(self.root)
        event(self.root, 'selection', 'Ordre de la playlist modifié' if ids else 'Ordre suisse rétabli')
        return {'updated': len(ids)}

    def settings(self):
        cfg = self.config()
        raw = read_json(self.root / 'data/app-settings.json', {})
        baseline = yaml.safe_load((self.root / 'config.yaml').read_text(encoding='utf-8'))
        sync = read_json(self.root / 'data/inputs/sync-report.json', [])
        selected = {c['source_id'] for c in read_json(self.root/'output/public/status.json', {}).get('channels', [])}
        with catalogue_db(self.root) as db:
            for item in sync:
                rows = db.execute('''SELECT MAX(o.observed_at), s.channel_id, s.id FROM origins o
                    JOIN sources s ON s.id=o.source_id WHERE o.url=? AND s.active=1 GROUP BY s.id''', (item['url'],)).fetchall()
                item.update(observed=item.get('observed') or max((r[0] for r in rows), default=None),
                            channels=len({r[1] for r in rows}), selected=sum(r[2] in selected for r in rows))
        return {'verification': cfg['verification'],
                'discovery': {k: cfg['discovery'].get(k) for k in ('exploration_minutes', 'official_pages_per_run', 'retry_hours', 'refresh_hours')},
                'application': {'auto_publish': True, 'notifications': True, 'cleanup': False, 'retention_days': 90, **cfg.get('application', {})},
                'snapshots': snapshots(self.root),
                'maintenance': read_json(self.root/'data/maintenance.json', {}),
                'inputs': raw.get('inputs', [{**item, 'enabled': True} for item in baseline['discovery']['inputs']]),
                'sync': sync}

    def save_settings(self, value):
        allowed = {'verification': {'attempts': (2, 5), 'sample_seconds': (2, 15), 'http_timeout': (3, 60),
                    'process_timeout': (10, 120), 'request_delay': (0.2, 30), 'source_timeout': (30, 300)},
                   'discovery': {'exploration_minutes': (1, 45), 'official_pages_per_run': (1, 100),
                    'retry_hours': (1, 720), 'refresh_hours': (1, 168)}}
        if set(value) - {*allowed, 'application', 'inputs'}:
            raise ValueError('Paramètre inconnu.')
        existing = read_json(self.root / 'data/app-settings.json', {})
        for section, limits in allowed.items():
            supplied = value.get(section, {})
            if not isinstance(supplied, dict) or set(supplied) - set(limits):
                raise ValueError('Paramètre avancé inconnu.')
            for key, number in supplied.items():
                low, high = limits[key]
                if type(number) not in {int, float} or not low <= number <= high or (key != 'request_delay' and int(number) != number):
                    raise ValueError(f'{key} doit être compris entre {low} et {high}.')
            existing.setdefault(section, {}).update(supplied)
        if 'application' in value:
            application = value['application']
            if (not isinstance(application, dict) or set(application) - {'auto_publish','cleanup','notifications','retention_days'}
                    or any(type(v) is not bool for k,v in application.items() if k!='retention_days')
                    or type(application.get('retention_days',90)) is not int
                    or not 30 <= application.get('retention_days',90) <= 3650):
                raise ValueError('Paramètre de publication invalide.')
            existing.setdefault('application', {}).update(application)
        if 'inputs' in value:
            inputs = value['inputs']
            if not isinstance(inputs, list) or not 1 <= len(inputs) <= 40:
                raise ValueError('Configurer entre 1 et 40 collections.')
            seen = set()
            for item in inputs:
                if set(item) != {'url', 'file', 'enabled'} or type(item['enabled']) is not bool:
                    raise ValueError('Collection invalide.')
                http_url(item['url'])
                name = item['file']
                if not isinstance(name, str) or not re.fullmatch(r'(?:api/)?[A-Za-z0-9_.-]+\.(?:json|m3u8?)', name) or '..' in name or name in seen:
                    raise ValueError('Nom de fichier de collection invalide ou dupliqué.')
                seen.add(name)
            required = {'api/channels.json', 'api/feeds.json', 'api/logos.json'}
            original = {item['file']: item for item in self.settings()['inputs']}
            for item in inputs:
                if item['file'] in required and (not item['enabled'] or item['url'] != original[item['file']]['url']):
                    raise ValueError('Les trois référentiels d’identité iptv-org doivent rester actifs et inchangés.')
            if not required.issubset(seen):
                raise ValueError('Conserver les trois référentiels d’identité iptv-org.')
            existing['inputs'] = inputs
        with update_lock(self.root / 'data/update.lock'):
            write_json(self.root / 'data/app-settings.json', existing)
        event(self.root, 'settings', 'Paramètres enregistrés')
        return self.settings()

    def schedules(self, db=None):
        if db is None:
            with state_db(self.root) as own:
                return self.schedules(own)
        result = [dict(r) for r in db.execute('SELECT * FROM schedules ORDER BY next_run')]
        for item in result:
            job = db.execute('SELECT status,finished_at FROM jobs WHERE id=?',(item['last_job'],)).fetchone()
            item['last_status'] = job['status'] if job else None
            item['collision'] = any(r['id'] != item['id'] and r['enabled'] and r['next_run']==item['next_run'] for r in result)
            item['spec'] = json.loads(item['spec'])
            item['enabled'] = bool(item['enabled'])
        return result

    def save_schedule(self, value):
        normalized = validate_schedule(value)
        sid = value.get('id') or uuid.uuid4().hex
        if not re.fullmatch('[a-f0-9]{32}', sid):
            raise ValueError('Identifiant de planification invalide.')
        with state_db(self.root) as db:
            db.execute('BEGIN IMMEDIATE')
            if value.get('id') and not db.execute('SELECT 1 FROM schedules WHERE id=?', (sid,)).fetchone():
                raise ValueError('Planification introuvable.')
            if not value.get('id') and db.execute('SELECT COUNT(*) FROM schedules').fetchone()[0] >= 30:
                raise ValueError('Trente planifications maximum.')
            db.execute('''INSERT INTO schedules(id,name,action,enabled,spec,next_run) VALUES (?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name,action=excluded.action,enabled=excluded.enabled,spec=excluded.spec,next_run=excluded.next_run''',
                (sid, normalized['name'], normalized['action'], int(normalized['enabled']), json.dumps(normalized['spec']), normalized['next_run']))
        event(self.root, 'schedule', 'Planification enregistrée : ' + normalized['name'])
        return {'id': sid}

    def remove_schedule(self, sid):
        with state_db(self.root) as db:
            if not db.execute('SELECT 1 FROM schedules WHERE id=?', (sid,)).fetchone():
                raise ValueError('Planification introuvable.')
            db.execute('DELETE FROM schedules WHERE id=?', (sid,))
        event(self.root, 'schedule', 'Planification supprimée')
        return {'removed': True}

    def import_m3u(self, value):
        text = value.get('text', '')
        origin = http_url(value.get('origin', ''))
        if not isinstance(text, str) or not text.lstrip('\ufeff').startswith('#EXTM3U') or len(text.encode()) > 2_000_000:
            raise ValueError('Une playlist M3U valide de moins de 2 Mo est requise.')
        with update_lock(self.root / 'data/update.lock'), catalogue_db(self.root) as db:
            before = db.execute('SELECT COUNT(*) FROM sources').fetchone()[0]
            path = self.root / 'data/ui-imports' / (hashlib.sha256(text.encode()).hexdigest() + '.m3u')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
            import_playlist(db, path, origin, language='fra')
            added = db.execute('SELECT COUNT(*) FROM sources').fetchone()[0] - before
        event(self.root, 'import', f'{added} nouveaux flux importés ; validation encore requise')
        return {'added': added}

    def csv(self):
        stream = io.StringIO(newline='')
        keys = ['id', 'name', 'country', 'languages', 'category', 'status', 'enabled', 'favorite', 'height', 'checked_at', 'source_count']
        writer = csv.DictWriter(stream, keys, delimiter=';', extrasaction='ignore')
        writer.writeheader()
        for row in self.catalogue():
            # Avoid spreadsheet formula interpretation when importing untrusted station names.
            writer.writerow({key: ("'" + value if isinstance(value, str) and value.startswith(('=', '+', '-', '@', '\t', '\r')) else value)
                             for key, value in row.items() if key in keys})
        return ('\ufeff' + stream.getvalue()).encode('utf-8')

    def backup(self):
        output = io.BytesIO()
        with tempfile.TemporaryDirectory(dir=self.root / 'data') as temporary, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in ('catalog.sqlite', 'ui.sqlite'):
                source = self.root / 'data' / name
                if source.exists():
                    copy = Path(temporary) / name
                    with closing(sqlite3.connect(source)) as original, closing(sqlite3.connect(copy)) as target:
                        original.backup(target)
                    archive.write(copy, 'data/' + name)
            for name in ('config.yaml', 'data/app-settings.json', 'data/local-profile.yaml'):
                path = self.root / name
                if path.exists():
                    archive.write(path, name)
            archive.writestr('LISEZ_MOI.txt', 'Sauvegarde locale Swiss IPTV FR. Catalogue, préférences, historiques et paramètres.\n'
                'Aucun identifiant GitHub ni document vidéo inclus.\n'
                'Pour restaurer : fermer l’interface et arrêter les tâches, sauvegarder les fichiers actuels, puis replacer ces fichiers dans le même projet.\n')
        return output.getvalue()
