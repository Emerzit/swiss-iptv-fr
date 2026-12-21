"""Playback history counts one outcome per run, not each failed retry."""

import json


def reliability(db):
    samples = {}
    for sid, status, recent in db.execute("""
        SELECT source_id,status,julianday(checked_at)>=julianday('now','-7 days')
        FROM checks WHERE id IN (
          SELECT MAX(id) FROM checks WHERE country='CH' AND network='internet'
          AND julianday(checked_at)>=julianday('now','-30 days') GROUP BY source_id,run_id)
        AND status NOT IN ('network_required','tool_missing','unsafe_url','rate_limited','restored')
    """):
        item = samples.setdefault(sid, {'n7': 0, 'n30': 0, 'ok7': 0, 'ok30': 0})
        for days in ['7', '30'] if recent else ['30']:
            item['n' + days] += 1
            item['ok' + days] += int(status == 'playable')
    for item in samples.values():
        for days in ('7', '30'):
            n = item['n' + days]
            item['rate' + days] = round(100 * item['ok' + days] / n, 1) if n else None
    return samples


def audio_status(details, languages, evidence, url):
    decoded = details.get('decode', {})
    if not decoded.get('audio_decoded'):
        return 'missing_audio'
    lang = (
        (
            decoded.get('audio_language')
            or next((m['audio_language'] for m in details.get('manifests', []) if m.get('audio_language')), '')
        )
        .lower()
        .split('-')[0]
    )
    if 'fra' not in (languages or '').split(','):
        return 'french_identity_unresolved'
    if lang in {'fr', 'fra', 'fre'}:
        return 'confirmed'
    if evidence and evidence.get('url') == url and evidence.get('language') in {'fr', 'fra', 'fre'}:
        return 'documented'
    if ',' in languages:
        return 'unconfirmed_french_audio'
    return 'untagged' if lang in {'', 'und'} else 'non_french_audio'


def rank(source, stats):
    details = json.loads(source['verification']['details'])
    video = details.get('decode', {})
    # Prefer a proven alternative over a repeatedly failing source. Small
    # samples are neutral. At equal definition/cadence, prefer stable service.
    r = stats.get(source['id'], {})
    rate = r.get('rate7') if r.get('n7', 0) >= 5 else r.get('rate30') if r.get('n30', 0) >= 5 else None
    return (
        rate is None or rate >= 80,
        (video.get('width') or 0) * (video.get('height') or 0),
        video.get('fps') or 0,
        rate if rate is not None else 80,
        details.get('quality', {}).get('bandwidth', 0),
        source.get('official', 0),
        -source['priority'],
    )


def changes(previous, current):
    old = {r['id']: r for r in previous.get('channels', [])}
    new = {r['id']: r for r in current}

    def level(c):
        return (c.get('height') or 0, c.get('fps') or 0)

    return {
        'added': sorted(new.keys() - old.keys()) if previous else [],
        'removed': sorted(old.keys() - new.keys()),
        'source_changed': sorted(k for k in new.keys() & old.keys() if new[k]['source_id'] != old[k]['source_id']),
        'lower': sorted(k for k in new.keys() & old.keys() if level(new[k]) < level(old[k])),
        'higher': sorted(k for k in new.keys() & old.keys() if level(new[k]) > level(old[k])),
    }
