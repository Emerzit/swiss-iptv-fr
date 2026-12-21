from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gc
import shlex
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zipfile

import yaml

from swiss_iptv.catalog import add_source, now, parse_m3u
from swiss_iptv.jobs import cancel_job, enqueue, spawn_worker, state_db, tail_log, worker
from swiss_iptv.publish import export_playlists, load_reviews
from swiss_iptv.scheduling import install, next_occurrence, tick
from swiss_iptv.settings import load_config
from swiss_iptv.web import AppServer
from swiss_iptv.workbench import Workbench, catalogue_db

UTC = timezone.utc
BASE = yaml.safe_load(Path('config.yaml').read_text(encoding='utf-8'))


class ApplicationFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.cfg = deepcopy(BASE)
        self.cfg['lineup'] = [{'ids': ['A.ch'], 'number': 1}, {'ids': ['B.ch'], 'number': 2}]
        self.cfg.pop('reference', None)
        self.cfg['epg'] = {'sources': []}
        (self.root / 'config.yaml').write_text(yaml.safe_dump(self.cfg), encoding='utf-8')
        self.app = Workbench(self.root)
        self.ids = {}
        with catalogue_db(self.root) as db:
            for cid, name in [('A.ch', 'Chaîne A'), ('B.ch', 'Chaîne B')]:
                db.execute('INSERT INTO channels(id,name,country,languages,category) VALUES (?,?,?,?,?)', (cid, name, 'CH', 'fra', 'news'))
                sid = add_source(db, cid, 'https://example.org/' + cid + '.m3u8', 'https://example.org/direct', 'a' * 64, official=True)
                self.ids[cid] = sid
                load_reviews(db, [dict(source_id=sid, decision='approved', evidence_url='https://example.org/terms',
                    evidence_sha256='b' * 64, reviewer='Synthetic test only', reviewed_at=now(), scope='public_links',
                    notes='Fixture, not an actual broadcaster review.', access_ch=True, operator='')])
                db.execute('INSERT INTO checks(source_id,run_id,checked_at,country,network,attempt,status,details) VALUES (?,?,?,?,?,?,?,?)',
                    (sid, now(), now(), 'CH', 'internet', 1, 'playable', json.dumps({'decode': {'frames': 125, 'width': 1920, 'height': 1080, 'fps': 25, 'audio_decoded': True}, 'is_live': True})))

    def tearDown(self):
        gc.collect()
        self.temp.cleanup()


class WorkbenchTests(ApplicationFixture):
    def test_selection_survives_reimport_and_controls_real_exports(self):
        self.app.preferences({'ids': ['A.ch'], 'changes': {'enabled': False, 'favorite': True}})
        with catalogue_db(self.root) as db:
            add_source(db, 'A.ch', 'https://example.org/A.ch.m3u8', 'https://example.org/direct', 'c' * 64)
            status = export_playlists(db, self.cfg, self.root / 'output/public')
        self.assertEqual(status['playlists']['swiss-fr-internet'], 1)
        rows = {r['id']: r for r in Workbench(self.root).catalogue()}
        self.assertEqual(rows['A.ch']['status'], 'hidden')
        self.assertTrue(rows['A.ch']['favorite'])
        self.assertEqual(rows['B.ch']['status'], 'ready')

    def test_custom_order_changes_m3u_order_and_channel_numbers_and_resets(self):
        self.app.order(['B.ch', 'A.ch'])
        with catalogue_db(self.root) as db:
            export_playlists(db, self.cfg, self.root / 'output/public')
        text = (self.root / 'output/public/swiss-fr-internet.m3u').read_text(encoding='utf-8')
        entries = list(parse_m3u(text))
        self.assertEqual([e['name'] for e in entries], ['Chaîne B', 'Chaîne A'])
        self.assertEqual([e['tvg-chno'] for e in entries], ['1', '2'])
        self.app.order([])
        self.assertEqual([r['id'] for r in self.app.catalogue()], ['A.ch', 'B.ch'])

    def test_unknown_channel_batch_rolls_back_without_partial_selection(self):
        with self.assertRaises(ValueError):
            self.app.preferences({'ids': ['A.ch', 'absent'], 'changes': {'enabled': False}})
        self.assertTrue(self.app.catalogue()[0]['enabled'])

    def test_settings_are_validated_and_do_not_rewrite_audited_yaml(self):
        before = (self.root / 'config.yaml').read_bytes()
        self.app.save_settings({'verification': {'attempts': 4}, 'discovery': {'exploration_minutes': 7}, 'application': {'auto_publish': False}})
        cfg = load_config(self.root / 'config.yaml')
        self.assertEqual(cfg['verification']['attempts'], 4)
        self.assertEqual(cfg['discovery']['exploration_minutes'], 7)
        self.assertFalse(cfg['application']['auto_publish'])
        self.assertEqual((self.root / 'config.yaml').read_bytes(), before)
        for value in [{'verification': {'attempts': 1}}, {'verification': {'ffmpeg': 'command'}}, {'application': {'auto_publish': 'yes'}}]:
            with self.assertRaises(ValueError):
                self.app.save_settings(value)

    def test_collection_controls_cannot_replace_identity_feeds_or_escape_cache(self):
        inputs = self.app.settings()['inputs']
        modified = deepcopy(inputs)
        modified[0]['url'] = 'https://example.org/fake-identities.json'
        with self.assertRaises(ValueError):
            self.app.save_settings({'inputs': modified})
        for filename in ['../escape.m3u', '/absolute.m3u', 'C:/escape.m3u', 'api/../../escape.json']:
            with self.assertRaises(ValueError):
                self.app.save_settings({'inputs': inputs + [{'file': filename, 'url': 'https://example.org/list.m3u', 'enabled': True}]})
        self.app.save_settings({'inputs': inputs + [{'file': 'extra.m3u', 'url': 'https://example.org/list.m3u', 'enabled': False}]})
        self.assertNotIn('extra.m3u', [i['file'] for i in self.app.config()['discovery']['inputs']])

    def test_import_retains_pending_rights_and_requires_provenance(self):
        text = '#EXTM3U\n#EXTINF:-1 tvg-id="New.fr",Nouvelle\nhttps://example.org/new.m3u8\n'
        with self.assertRaises(ValueError):
            self.app.import_m3u({'text': text, 'origin': 'file:///private'})
        self.assertEqual(self.app.import_m3u({'text': text, 'origin': 'https://example.org/list.m3u'})['added'], 1)
        detail = self.app.channel_detail('New.fr')
        self.assertFalse(detail['sources'][0]['eligible'])
        self.assertEqual(detail['sources'][0]['reason'], 'rights_pending')

    def test_backup_is_consistent_and_excludes_credentials_and_media(self):
        (self.root / 'data/github.local.yaml').write_text('secret: do-not-export')
        (self.root / 'data/cookies.json').write_text('private-cookies')
        with zipfile.ZipFile(io.BytesIO(self.app.backup())) as archive:
            self.assertIn('data/catalog.sqlite', archive.namelist())
            self.assertIn('data/ui.sqlite', archive.namelist())
            self.assertNotIn('data/github.local.yaml', archive.namelist())
            self.assertFalse(any('cookie' in name for name in archive.namelist()))

    def test_csv_station_names_cannot_be_spreadsheet_formulas(self):
        with catalogue_db(self.root) as db:
            db.execute('UPDATE channels SET name=? WHERE id=?', ('=HYPERLINK("bad")', 'A.ch'))
        self.assertIn("'=HYPERLINK", self.app.csv().decode('utf-8'))


class ScheduleTests(ApplicationFixture):
    def test_daily_weekly_interval_and_once_next_occurrences(self):
        current = datetime(2026, 12, 21, 10, 0).astimezone(UTC)
        self.assertEqual(next_occurrence({'kind': 'daily', 'start_at': '2026-12-01T12:00'}, current), datetime(2026, 12, 21, 12).astimezone(UTC))
        self.assertEqual(next_occurrence({'kind': 'weekly', 'start_at': '2026-12-01T12:00', 'weekdays': [2]}, current), datetime(2026, 12, 23, 12).astimezone(UTC))
        self.assertEqual(next_occurrence({'kind': 'interval', 'start_at': '2026-12-21T08:00', 'interval_minutes': 45}, current), datetime(2026, 12, 21, 10, 15).astimezone(UTC))
        self.assertIsNone(next_occurrence({'kind': 'once', 'start_at': '2026-12-20T12:00'}, current))

    def test_missed_repeats_catch_up_once_and_active_job_does_not_overlap(self):
        current = datetime.now(UTC)
        with state_db(self.root) as db:
            db.execute('DELETE FROM schedules')
            spec = {'kind': 'interval', 'start_at': '2025-01-01T00:00', 'interval_minutes': 15}
            db.execute('INSERT INTO schedules(id,name,action,enabled,spec,next_run) VALUES (?,?,?,?,?,?)', ('s', 'Test', 'generate', 1, json.dumps(spec), (current-timedelta(days=2)).isoformat()))
        jobs = tick(self.root, launch=False, current=current)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(tick(self.root, launch=False, current=current), [])
        self.assertEqual(tick(self.root, launch=False, current=current+timedelta(hours=1)), [])
        with state_db(self.root) as db:
            db.execute("UPDATE jobs SET status='succeeded' WHERE id=?", (jobs[0],))
        self.assertEqual(len(tick(self.root, launch=False, current=current+timedelta(hours=1))), 1)

    def test_once_schedule_disables_itself_after_enqueue(self):
        current = datetime.now(UTC)
        with state_db(self.root) as db:
            db.execute('DELETE FROM schedules')
            spec = {'kind': 'once', 'start_at': '2026-01-01T12:00'}
            db.execute('INSERT INTO schedules(id,name,action,enabled,spec,next_run) VALUES (?,?,?,?,?,?)', ('s', 'Test', 'generate', 1, json.dumps(spec), (current-timedelta(hours=1)).isoformat()))
        self.assertEqual(len(tick(self.root, launch=False, current=current)), 1)
        self.assertFalse(self.app.schedules()[0]['enabled'])

    def test_invalid_schedule_does_not_persist(self):
        for spec in [{'kind': 'weekly', 'start_at': '2027-01-01T12:00', 'weekdays': []},
                     {'kind': 'interval', 'start_at': '2027-01-01T12:00', 'interval_minutes': 1},
                     {'kind': 'daily', 'start_at': '2027-01-01T12:00+00:00'}]:
            with self.assertRaises(ValueError):
                self.app.save_schedule({'name': 'Test', 'action': 'scan', 'spec': spec})
        self.assertEqual(len(self.app.schedules()), 1)

    def test_cron_aborts_on_read_failure_or_unrelated_entry(self):
        marker = '# Swiss IPTV FR: ' + str(self.root.resolve())
        for reply in (subprocess.CompletedProcess([], 1, '', 'permission denied'),
                      subprocess.CompletedProcess([], 0, marker+'\n* * * * * unrelated\n','')):
            with patch('swiss_iptv.scheduling.os', SimpleNamespace(name='posix', environ={})), \
                 patch('swiss_iptv.scheduling.shutil.which', return_value='/usr/bin/crontab'), \
                 patch('swiss_iptv.scheduling.subprocess.run', return_value=reply) as runner:
                with self.assertRaises(ValueError):
                    install(self.root)
                self.assertEqual(runner.call_count, 1)

    def test_cron_install_preserves_existing_user_entries(self):
        marker = '# Swiss IPTV FR: ' + str(self.root.resolve())
        script = shlex.quote(str(self.root.resolve() / 'tools/scheduler_tick.py'))
        previous = '0 5 * * * backup-command\n' + marker + '\n* * * * * old-command ' + script + '\n'
        replies = [subprocess.CompletedProcess([], 0, previous, ''), subprocess.CompletedProcess([], 0, '', '')]
        with patch('swiss_iptv.scheduling.os', SimpleNamespace(name='posix', environ={})), \
             patch('swiss_iptv.scheduling.shutil.which', return_value='/usr/bin/crontab'), \
             patch('swiss_iptv.scheduling.subprocess.run', side_effect=replies) as runner, \
             patch('swiss_iptv.scheduling.tick'):
            install(self.root)
        installed = runner.call_args_list[1].kwargs['input']
        self.assertIn('0 5 * * * backup-command', installed)
        self.assertEqual(installed.count(marker), 1)
        self.assertNotIn('old-command', installed)

    @unittest.skipUnless(hasattr(time, 'tzset'), 'Linux timezone transition check')
    def test_swiss_daylight_saving_gap_and_fold_do_not_duplicate_runs(self):
        old = os.environ.get('TZ')
        os.environ['TZ'] = 'Europe/Zurich'
        time.tzset()
        try:
            spec = {'kind': 'daily', 'start_at': '2027-01-01T02:30'}
            spring = next_occurrence(spec, datetime(2027, 3, 27, 12, tzinfo=UTC))
            self.assertEqual(spring, datetime(2027, 3, 29, 0, 30, tzinfo=UTC))
            fall = next_occurrence(spec, datetime(2027, 10, 31, 0, 45, tzinfo=UTC))
            self.assertEqual(fall, datetime(2027, 11, 1, 1, 30, tzinfo=UTC))
        finally:
            if old is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = old
            time.tzset()


class JobTests(ApplicationFixture):
    def test_windows_tick_starts_worker_in_a_separate_native_task(self):
        result = subprocess.CompletedProcess([], 0, b'', b'')
        with patch('swiss_iptv.jobs.os', SimpleNamespace(name='nt')), \
             patch('swiss_iptv.jobs.subprocess.CREATE_NO_WINDOW', 0, create=True), \
             patch('swiss_iptv.jobs.subprocess.run', return_value=result) as runner, \
             patch('swiss_iptv.jobs.subprocess.Popen') as child:
            spawn_worker(self.root, native=True)
        self.assertEqual(runner.call_args.args[0], ['schtasks.exe', '/Run', '/TN', 'Swiss IPTV FR - Traitement'])
        child.assert_not_called()

    def fixture_runner(self, code):
        (self.root / 'tools').mkdir()
        (self.root / 'tools/app_job.py').write_text(code, encoding='utf-8')

    def test_queue_validation_and_pending_cancellation(self):
        for action, params in [('shell', {}), ('verify', {'source_ids': [1]}), ('generate', {'command': 'anything'})]:
            with self.assertRaises(ValueError):
                enqueue(self.root, action, params, launch=False)
        job = enqueue(self.root, 'generate', launch=False)
        cancel_job(self.root, job)
        with state_db(self.root) as db:
            self.assertEqual(db.execute('SELECT status FROM jobs WHERE id=?', (job,)).fetchone()[0], 'cancelled')

    def test_worker_drains_queue_and_recovers_interrupted_execution(self):
        self.fixture_runner('import sys\nprint("Fixture completed",flush=True)\n')
        old = enqueue(self.root, 'generate', launch=False)
        with state_db(self.root) as db:
            db.execute("UPDATE jobs SET status='running' WHERE id=?", (old,))
        jobs = [enqueue(self.root, 'generate', launch=False) for _ in range(2)]
        worker(self.root)
        with state_db(self.root) as db:
            result = {r['id']: r['status'] for r in db.execute('SELECT * FROM jobs')}
        self.assertEqual(result[old], 'interrupted')
        self.assertTrue(all(result[j] == 'succeeded' for j in jobs))
        self.assertIn('Fixture completed', tail_log(self.root, jobs[0]))

    def test_running_job_can_be_cancelled_without_leaving_its_process(self):
        self.fixture_runner('import time\nprint("Fixture waiting",flush=True)\ntime.sleep(60)\n')
        job = enqueue(self.root, 'generate', launch=False)
        thread = threading.Thread(target=worker, args=(self.root,))
        thread.start()
        try:
            deadline = time.monotonic()+8
            while time.monotonic()<deadline:
                with state_db(self.root) as db:
                    row = db.execute('SELECT * FROM jobs WHERE id=?', (job,)).fetchone()
                if row['pid']:
                    break
                time.sleep(.05)
            self.assertTrue(row['pid'])
            cancel_job(self.root, job)
            thread.join(timeout=15)
            self.assertFalse(thread.is_alive())
            with state_db(self.root) as db:
                self.assertEqual(db.execute('SELECT status FROM jobs WHERE id=?', (job,)).fetchone()[0], 'cancelled')
        finally:
            cancel_job(self.root, job)
            thread.join(timeout=15)


class HttpApplicationTests(ApplicationFixture):
    def setUp(self):
        super().setUp()
        self.server = AppServer(self.root, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()
        super().tearDown()

    def request(self, path, value=None, headers=None):
        custom = {'Content-Type': 'application/json'} if value is not None else {}
        custom.update(headers or {})
        return urllib.request.urlopen(urllib.request.Request(self.url+path,
            data=json.dumps(value).encode() if value is not None else None, headers=custom), timeout=10)

    def test_single_playlist_download_uses_preview_eligibility(self):
        path = '/api/download?name=chaine.m3u&id=' + self.ids['A.ch']
        with self.request(path) as response:
            self.assertIn('chaine.m3u', response.headers['Content-Disposition'])
            entries = list(parse_m3u(response.read().decode('utf-8')))
            self.assertEqual([r['url'] for r in entries], ['https://example.org/A.ch.m3u8'])
        self.app.preferences({'ids':['A.ch'], 'changes':{'enabled':False}})
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request(path)
        self.assertEqual(error.exception.code, 400)

    def test_stale_stop_cannot_kill_next_preview(self):
        self.server.preview_session = 'new'
        with patch.object(self.server, 'preview_process') as decoder:
            decoder.poll.return_value = None
            for session in ('previous','new'):
                with self.request('/api/preview/stop',{'session':session},{'X-Swiss-IPTV-CSRF':self.server.csrf}):
                    pass
                self.assertEqual(decoder.kill.call_count, int(session == 'new'))
            self.assertIsNone(self.server.preview_session)

    def test_readonly_dashboard_filters_and_packaged_assets(self):
        with self.request('/api/dashboard') as r:
            d=json.load(r)
        self.assertEqual(d['counts']['ready'], 2)
        with self.request('/api/channels?q=Cha%C3%AEne%20A') as r:
            rows=json.load(r)
        self.assertEqual(rows['total'], 1)
        for path, mime in [('/', 'text/html'), ('/app.js', 'application/javascript'), ('/style.css', 'text/css')]:
            with self.request(path) as r:
                self.assertIn(mime, r.headers['Content-Type'])
                self.assertIn("frame-ancestors 'none'", r.headers['Content-Security-Policy'])

    def test_csrf_origin_and_host_guards_before_mutation(self):
        body = {'ids': ['A.ch'], 'changes': {'enabled': False}}
        for headers in [{}, {'X-Swiss-IPTV-CSRF': self.server.csrf, 'Origin': 'https://untrusted.example'},
                        {'X-Swiss-IPTV-CSRF': self.server.csrf, 'Host': 'untrusted.example'}]:
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.request('/api/preferences', body, headers)
            self.assertEqual(error.exception.code, 403)
        with self.request('/api/preferences', body, {'X-Swiss-IPTV-CSRF': self.server.csrf}) as r:
            self.assertEqual(json.load(r)['updated'], 1)
        self.assertEqual(self.app.catalogue()[0]['status'], 'hidden')

    def test_private_paths_and_unapproved_preview_are_not_served(self):
        for path in ['/config.yaml', '/data/catalog.sqlite', '/api/download?name=../../config.yaml']:
            with self.assertRaises(urllib.error.HTTPError):
                self.request(path)
        self.app.preferences({'ids': ['A.ch'], 'changes': {'enabled': False}})
        with patch('swiss_iptv.web.subprocess.Popen') as player:
            with self.assertRaises(urllib.error.HTTPError):
                self.request('/api/preview?id='+self.ids['A.ch'])
        player.assert_not_called()

    def test_schedule_http_round_trip_and_job_enqueue(self):
        stamp = (datetime.now()+timedelta(days=1)).isoformat(timespec='minutes')
        headers = {'X-Swiss-IPTV-CSRF': self.server.csrf}
        value = {'name': 'Essai', 'action': 'scan', 'enabled': False, 'spec': {'kind': 'once', 'start_at': stamp}}
        with self.request('/api/schedules', value, headers) as r:
            sid = json.load(r)['id']
        self.assertIn(sid, [s['id'] for s in self.app.schedules()])
        with self.request('/api/schedules/remove', {'id': sid}, headers) as r:
            self.assertTrue(json.load(r)['removed'])
        with patch('swiss_iptv.jobs.spawn_worker') as launch:
            with self.request('/api/jobs', {'action': 'generate'}, headers) as r:
                self.assertEqual(r.status, 202)
                self.assertTrue(json.load(r)['id'])
        launch.assert_called_once()
