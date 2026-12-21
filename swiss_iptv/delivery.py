"""Guard the public edition and record only editions actually read back from Pages."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import time
from urllib.request import urlopen

from .catalog import now, parse_m3u
from .remote import publish_site, repository_url, SITE_FILES
from .settings import read_json, write_json


def base_url(repository):
    owner, name = repository_url(repository).removesuffix('.git').split('/')[-2:]
    return f'https://{owner.lower()}.github.io/{name}/'


def download(repository, name):
    url = base_url(repository) + name + '?check=' + str(time.time_ns())
    with urlopen(url, timeout=10) as response:
        body = response.read(8_000_001)
    if len(body) > 8_000_000:
        raise ValueError('Fichier distant trop volumineux')
    return body


def online(root, repository):
    data = root / 'data'
    try:
        status = json.loads(download(repository, 'status.json'))
        playlist = download(repository, 'swiss-fr-internet.m3u')
        entries = list(parse_m3u(playlist.decode('utf-8-sig')))
        if (
            status.get('audience') != 'public'
            or len(entries) != status['playlists']['swiss-fr-internet']
            or [e['url'] for e in entries] != [c['url'] for c in status['channels']]
        ):
            raise ValueError('Version distante incohérente')
        write_json(data / 'online.json', dict(status, repository=repository, verified_at=now()))
        return status
    except (OSError, KeyError, TypeError, ValueError) as exc:
        cached = read_json(data / 'online.json', {})
        previous = read_json(data / 'publication-state.json', {})
        if cached.get('repository') == repository:
            return cached
        if previous.get('repository') == repository:
            raise ValueError('Impossible de contrôler la référence Pages. Réessayer plus tard.') from exc
        if getattr(exc, 'code', None) == 404:
            return {}
        raise


def guard(db, cfg, previous, summary, state, current):
    old = {c['id']: c for c in previous.get('channels', [])}
    removed = set(old) - {c['id'] for c in summary['channels']}
    hidden = {r[0] for r in db.execute('SELECT channel_id FROM channel_preferences WHERE enabled=0')}
    revoked = set(cfg.get('access_holds', {}))
    for cid in removed:
        review = db.execute('SELECT * FROM reviews WHERE source_id=?', (old[cid]['source_id'],)).fetchone()
        if review and (
            review['decision'] != 'approved'
            or not review['access_ch']
            or review['scope'] != 'public_links'
            or current - datetime.fromisoformat(review['reviewed_at']) > timedelta(days=cfg['review_max_days'])
        ):
            revoked.add(cid)
    unexplained = removed - hidden - revoked
    empty = not summary['channels']
    # Rights and explicit withdrawals take precedence. Never restore an old link.
    if not unexplained and (not empty or old):
        return None, empty
    if removed & revoked:
        # A rights withdrawal cannot wait for recovery of an unrelated outage.
        # A user preference alone must never bypass the outage threshold.
        return None, empty
    if empty or len(unexplained) >= max(1, len(old) * 0.2):
        since = datetime.fromisoformat(state['since']) if state.get('since') else current
        if not empty and current - since >= timedelta(hours=24):
            return None, False
        return {
            'since': since.isoformat(),
            'removed': sorted(unexplained),
            'reason': 'Liste vide' if empty else 'Chute d’au moins 20 %',
            'retry_at': (current + timedelta(minutes=30)).isoformat(),
        }, False
    return None, False


def confirm(root, receipt, tries=1):
    for attempt in range(tries):
        if attempt:
            time.sleep(6)
        try:
            for name in (
                'status.json',
                'swiss-fr-internet.m3u',
                *[n for n in SITE_FILES if n not in ('status.json', 'swiss-fr-internet.m3u')],
            ):
                body = download(receipt['repository'], name)
                if hashlib.sha256(body).hexdigest() != receipt['hashes'][name]:
                    break
                if name == 'status.json':
                    status = json.loads(body)
            else:
                receipt.update(verified_at=now(), count=len(status['channels']))
                write_json(
                    root / 'data/online.json',
                    dict(status, repository=receipt['repository'], verified_at=receipt['verified_at']),
                )
                write_json(root / 'data/publication-state.json', receipt)
                return True
        except (OSError, ValueError):
            continue
    return False


def deliver(root, db, config, repository, previous, summary, automatic):
    data = root / 'data'
    public = root / 'output/public'
    incident = data / 'delivery-hold.json'
    blocked, intentional = guard(
        db, config['publication'], previous, summary, read_json(incident, {}), datetime.now(timezone.utc)
    )
    if blocked:
        prior = read_json(incident, {})
        blocked['automatic'] = automatic
        if prior.get('automatic') and prior.get('retry_at') is None:
            blocked['retry_at'] = None
        write_json(incident, blocked)
        raise ValueError('Envoi suspendu. ' + blocked['reason'] + '. Vérification des pertes nécessaire.')
    receipt = publish_site(public, repository, data / 'pages.git', intentional_empty=intentional)
    receipt.update(
        published_at=now(),
        generated_at=summary['generated_at'],
        hashes={n: hashlib.sha256((public / n).read_bytes()).hexdigest() for n in SITE_FILES},
    )
    write_json(data / 'publication-state.json', receipt)
    write_json(incident, {})
    if not confirm(root, receipt, tries=11):
        print('Envoi Git réussi. Confirmation de Pages en attente.', flush=True)
    return receipt
