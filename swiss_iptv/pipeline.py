"""Shared generation and publication path for interactive and scheduled actions."""

import json
import re
import yaml

from .autonomy import candidate_rule, controller_proof, approve_playback
from .delivery import online, deliver
from .publish import export_playlists, report
from .settings import read_json
from .verify import verify


def publication_target(root):
    target = root / 'data/github.local.yaml'
    return (yaml.safe_load(target.read_text(encoding='utf-8')) or {}) if target.exists() else {}


def permitted(db, source, config):
    if not source or not source['active'] or source['protocol'] not in {'hls', 'dash'}:
        return False
    if source['channel_id'] in config['publication'].get('access_holds', {}):
        return False
    if re.search(r'/tok_|[?&](?:[^=]*session|token|auth|signature|sig|key|expires|z32)=', source['url'], re.I):
        return False
    review = db.execute('SELECT * FROM reviews WHERE source_id=?', (source['id'],)).fetchone()
    if review:
        return review['decision'] == 'approved' and bool(review['access_ch']) and not review['operator']
    proof, _ = candidate_rule(db, source, config, [])
    return bool(proof and proof['rule'] == 'official_page_reference')


def targets(db, config, root, params):
    if 'channel_id' in params or 'channel_ids' in params:
        channels = params['channel_ids'] if 'channel_ids' in params else [params['channel_id']]
        ids = []
        for cid in channels:
            candidates = db.execute(
                """SELECT * FROM sources WHERE channel_id=? AND active=1
                                    ORDER BY official DESC,priority,id""",
                (cid,),
            ).fetchall()
            chosen = [s['id'] for s in candidates if permitted(db, s, config)]
            if not chosen:
                print(cid, 'Aucun flux Internet autorisé ou réseau opérateur requis', flush=True)
            ids.extend(chosen)
    elif 'source_ids' in params:
        ids = params['source_ids']
    else:
        ids = [c['source_id'] for c in read_json(root / 'output/public/status.json', {}).get('channels', [])]
    sources = [db.execute('SELECT * FROM sources WHERE id=?', (sid,)).fetchone() for sid in dict.fromkeys(ids)]
    selected = [s for s in sources if permitted(db, s, config)]
    if not selected:
        raise ValueError(
            'Aucun flux Internet autorisé pour cette sélection. Vérifier les droits ou le réseau opérateur.'
        )
    return selected


def verify_selection(db, config, sources, country, isp):
    for index, source in enumerate(sources, 1):
        print(f'[{index}/{len(sources)}] {source["channel_id"]}', flush=True)
        verify(db, config['verification'], source_id=source['id'], limit=1, country=country, isp=isp)
        proof, _ = candidate_rule(db, source, config, [])
        if proof:
            try:
                approve_playback(db, source, controller_proof(db, proof, config, 'data/evidence/autonomy'), config)
            except (OSError, ValueError) as error:
                print('Provenance à réexaminer', str(error), flush=True)


def finish(root, db, config, action):
    from .jobs import dirty

    remote = publication_target(root)
    if action == 'publish' and not remote.get('enabled'):
        raise ValueError('Configurer la destination GitHub avant publication.')
    push = remote.get('enabled') and (
        action == 'publish' or (action == 'update' and config.get('application', {}).get('auto_publish', True))
    )
    baseline = read_json(root / 'data/online.json', {})
    if push:
        baseline = online(root, remote['repository'])
    report(db, root / 'output/audit')
    household = export_playlists(db, config, root / 'output/domestic', 'domestic')
    public = export_playlists(db, config, root / 'output/public', baseline=baseline or None)
    print('Playlists générées', json.dumps(public['playlists']), flush=True)
    dirty(root, False)
    receipt = (
        deliver(root, db, config, remote['repository'], baseline, public, action == 'update') if push else None
    )
    return household, public, receipt
