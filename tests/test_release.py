from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from unittest.mock import patch
from test_workbench import ApplicationFixture, catalogue_db
from swiss_iptv.catalog import add_source, now, parse_m3u
from swiss_iptv.delivery import guard, confirm
from swiss_iptv.jobs import state_db, worker
from swiss_iptv.locking import update_lock
from swiss_iptv.maintenance import retention, snapshot, restore
from swiss_iptv.pipeline import targets
from swiss_iptv.publish import export_playlists
from swiss_iptv.quality import changes, rank, reliability
from swiss_iptv.remote import site_payload, SITE_FILES
from swiss_iptv.scheduling import tick, queued, validate_schedule
from swiss_iptv.settings import write_json
from swiss_iptv.web import history


class ReleaseTests(ApplicationFixture):
    def setup_due(self, n):
        with state_db(self.root) as db:
            db.execute('DELETE FROM schedules')
            for i in range(n):
                db.execute(
                    'INSERT INTO schedules VALUES(?,?,?,1,?,?,NULL,NULL)',
                    (
                        str(i),
                        'test',
                        'generate',
                        json.dumps(dict(kind='daily', start_at='2025-01-01T12:00')),
                        '2025-01-01T12:00:00+00:00',
                    ),
                )

    def test_one_year_daily_at_noon(self):
        from swiss_iptv.scheduling import next_occurrence

        after = datetime(2027, 1, 1, 0, tzinfo=timezone.utc)
        dates = set()
        for _ in range(365):
            after = next_occurrence(dict(kind='daily', start_at='2026-12-21T12:00'), after)
            local = after.astimezone()
            self.assertEqual((local.hour, local.minute), (12, 0))
            dates.add(local.date())
        self.assertEqual(len(dates), 365)

    def test_report_survives_other_jobs(self):
        with state_db(self.root) as db:
            db.execute(
                "INSERT INTO jobs(id,action,parameters,created_at,status,finished_at) VALUES('cycle','update','{}',?,'succeeded',?)",
                (now(), now()),
            )
        write_json(self.root / 'data/history/cycle.json', dict(issues=['XMLTV']))
        write_json(self.root / 'data/last-run.json', dict(action='publish', issues=[]))
        dashboard = self.app.dashboard()
        self.assertEqual(dashboard['cycle_report']['issues'], ['XMLTV'])
        self.assertEqual(dashboard['last_run']['issues'], [])

    def test_category_and_origin_selection(self):
        with catalogue_db(self.root) as db:
            db.execute("UPDATE channels SET category='unknown' WHERE id='A.ch'")
            self.cfg['category_fallbacks'] = {'A.ch': 'general'}
            folder = self.root / 'output/public'
            export_playlists(db, self.cfg, folder)
            self.assertIn('group-title="general"', (folder / 'swiss-fr-internet.m3u').read_text(encoding='utf8'))
        write_json(self.root / 'data/inputs/sync-report.json', [dict(url='https://example.org/direct')])
        self.assertEqual(self.app.settings()['sync'][0]['selected'], 2)

    def test_capacity_and_deferral(self):
        self.setup_due(6)
        self.assertEqual(len(tick(self.root, False)), 5)
        self.assertFalse(tick(self.root, False))
        with state_db(self.root) as db:
            db.execute("UPDATE jobs SET status='succeeded'")
        self.assertEqual(len(tick(self.root, False)), 1)

    def test_orphan_recovery_and_live_lock(self):
        self.setup_due(1)
        tick(self.root, False)
        with state_db(self.root) as db:
            db.execute("UPDATE jobs SET status='running',heartbeat='2025-01-01'")
        self.assertTrue(queued(self.root))
        with patch('swiss_iptv.scheduling.spawn_worker') as spawn:
            tick(self.root)
            spawn.assert_called_once()
        with update_lock(self.root / 'data/update.lock'):
            worker(self.root)
        self.assertTrue(queued(self.root))
        (self.root / 'tools').mkdir()
        (self.root / 'tools/app_job.py').write_text('print(1)')
        worker(self.root)
        self.assertFalse(queued(self.root))
        with state_db(self.root) as db:
            self.assertEqual(
                [r[0] for r in db.execute('SELECT status FROM jobs ORDER BY rowid')], ['interrupted', 'succeeded']
            )

    def test_nonexistent_start(self):
        with patch('swiss_iptv.scheduling.local_to_utc', return_value=datetime(2026, 1, 1, tzinfo=timezone.utc)):
            for kind in ('once', 'interval', 'daily'):
                with self.assertRaisesRegex(ValueError, 'inexistante'):
                    validate_schedule(
                        dict(action='update', name='Test', spec=dict(start_at='2027-03-28T02:30', kind=kind))
                    )

    def test_empty_and_rights(self):
        with catalogue_db(self.root) as db:
            site = self.root / 'site'
            old = export_playlists(db, self.cfg, site)
            db.execute("UPDATE checks SET checked_at='2025-01-01T00:00:00+00:00'")
            empty = export_playlists(db, self.cfg, site)
            with self.assertRaises(ValueError):
                site_payload(site)
            blocked, intentional = guard(db, self.cfg['publication'], old, empty, {}, datetime.now(timezone.utc))
            self.assertTrue(blocked)
            self.assertFalse(intentional)
            db.execute("UPDATE reviews SET decision='rejected'")
            self.assertEqual(
                guard(db, self.cfg['publication'], old, empty, blocked, datetime.now(timezone.utc)), (None, True)
            )

    def test_mixed_withdrawals_and_outage(self):
        with catalogue_db(self.root) as db:
            old = export_playlists(db, self.cfg, self.root / 'site')
            db.execute("INSERT INTO channel_preferences(channel_id,enabled) VALUES('A.ch',0)")
            current = datetime.now(timezone.utc)
            reduced = dict(channels=[{'id': 'C.ch'}])
            hold, _ = guard(db, self.cfg['publication'], old, reduced, {}, current)
            self.assertEqual(hold['removed'], ['B.ch'])
            db.execute("UPDATE reviews SET decision='rejected' WHERE source_id=?", (self.ids['A.ch'],))
            self.assertEqual(guard(db, self.cfg['publication'], old, dict(channels=[]), {}, current), (None, True))

    def test_drop_retries_once(self):
        with catalogue_db(self.root) as db:
            old = export_playlists(db, self.cfg, self.root / 'site')
            reduced = dict(channels=old['channels'][:1])
            current = datetime.now(timezone.utc)
            hold, _ = guard(db, self.cfg['publication'], old, reduced, {}, current)
            self.assertTrue(hold)
            self.assertEqual(
                guard(db, self.cfg['publication'], old, reduced, hold, current + timedelta(hours=25)),
                (None, False),
            )
            write_json(self.root / 'data/delivery-hold.json', dict(hold, automatic=True, retry_at=now()))
        self.assertEqual(len(tick(self.root, False)), 1)
        with state_db(self.root) as db:
            db.execute("UPDATE jobs SET status='failed'")
        self.assertFalse(tick(self.root, False))

    def test_playback_scope_and_large_lists(self):
        with catalogue_db(self.root) as db:
            db.execute("INSERT INTO channels(id,name,languages) VALUES('M','Multicast','fra')")
            add_source(db, 'M', 'udp://@239.1.2.3:1000', 'https://example.org', 'a' * 64)
            with self.assertRaises(ValueError):
                targets(db, self.cfg, self.root, dict(channel_id='M'))
            with self.assertRaises(ValueError):
                targets(db, self.cfg, self.root, dict(source_ids=[]))
            for i in range(101):
                sid = add_source(db, 'A.ch', f'https://example.org/{i}.m3u8', 'https://example.org', 'b' * 64)
                db.execute(
                    'INSERT INTO reviews SELECT ?,decision,evidence_url,evidence_sha256,reviewer,reviewed_at,scope,notes,access_ch,operator FROM reviews WHERE source_id=?',
                    (sid, self.ids['A.ch']),
                )
            channels = [dict(source_id=r[0]) for r in db.execute("SELECT id FROM sources WHERE protocol='hls'")]
            write_json(self.root / 'output/public/status.json', dict(channels=channels))
            self.assertEqual(len(targets(db, self.cfg, self.root, {})), 103)
            db.execute("UPDATE reviews SET decision='pending'")
            with self.assertRaises(ValueError):
                targets(db, self.cfg, self.root, dict(channel_ids=['A.ch', 'B.ch']))

    def test_missing_audio_and_bilingual(self):
        with catalogue_db(self.root) as db:
            db.execute("UPDATE checks SET details=json_set(details,'$.decode.audio_decoded',0)")
            self.assertFalse(export_playlists(db, self.cfg, self.root / 'site')['channels'])
            db.execute(
                "UPDATE checks SET details=json_set(details,'$.decode.audio_decoded',1,'$.decode.audio_language','deu')"
            )
            db.execute("UPDATE channels SET languages='fra,deu'")
            self.assertFalse(export_playlists(db, self.cfg, self.root / 'site')['channels'])

    def test_numbers_and_hidden(self):
        self.app.preferences(dict(ids=['A.ch'], changes={'enabled': False}))
        self.app.order(['B.ch'])
        self.app.preferences(dict(ids=['A.ch'], changes={'enabled': True}))
        with catalogue_db(self.root) as db:
            export_playlists(db, self.cfg, self.root / 'site')
            text = (self.root / 'site/swiss-fr-internet.m3u').read_text(encoding='utf8')
            self.assertEqual([e['tvg-chno'] for e in parse_m3u(text)], ['1', '2'])

    def test_terminal_attempts_and_quality(self):
        with catalogue_db(self.root) as db:
            db.execute(
                "INSERT INTO checks(source_id,run_id,checked_at,country,network,attempt,status,details) SELECT source_id,run_id,checked_at,country,network,2,'timeout',details FROM checks"
            )
            stats = reliability(db)
            self.assertEqual(stats[self.ids['A.ch']]['n7'], 1)
            self.assertEqual(stats[self.ids['A.ch']]['rate30'], 0)
        low = dict(
            id='stable',
            priority=10,
            verification={'details': json.dumps(dict(decode=dict(height=720, width=1280)))},
        )
        high = dict(
            low, id='flaky', verification={'details': json.dumps(dict(decode=dict(height=1080, width=1920)))}
        )
        self.assertGreater(rank(low, {}), rank(high, {'flaky': dict(n7=7, rate7=50)}))
        edition = dict(id='A', height=1080, source_id='a')
        self.assertEqual(changes(dict(channels=[edition]), [dict(edition, height=720)])['lower'], ['A'])

    def test_pages_checks_all_files(self):
        with catalogue_db(self.root) as db:
            export_playlists(db, self.cfg, self.root / 'site')
        files = {n: (self.root / 'site' / n).read_bytes() for n in SITE_FILES}
        receipt = dict(
            repository='https://github.com/example/tv',
            hashes={n: hashlib.sha256(v).hexdigest() for n, v in files.items()},
        )
        with patch('swiss_iptv.delivery.download', side_effect=lambda repo, n: files[n]):
            saved = files['index.html']
            files['index.html'] = b'stale'
            self.assertFalse(confirm(self.root, receipt))
            self.assertFalse((self.root / 'data/online.json').exists())
            files['index.html'] = saved
            self.assertTrue(confirm(self.root, receipt))
            self.assertEqual(receipt['count'], 2)

    def test_pruning_references_and_dry_run(self):
        folder = self.root / 'data/evidence/autonomy'
        folder.mkdir(parents=True)
        for digit in 'abc':
            path = folder / (digit * 64 + '.html')
            path.write_text('sample')
            os.utime(path, (1, 1))
        with catalogue_db(self.root) as db:
            self.assertEqual(retention(self.root, db, 30)['count'], 1)
            self.assertTrue(path.exists())
            retention(self.root, db, 30, True)
            self.assertFalse(path.exists())
            self.assertEqual(len(list(folder.iterdir())), 2)

    def test_restore_paused_and_safe(self):
        name = snapshot(self.app)
        self.app.preferences(dict(ids=['B.ch'], changes=dict(enabled=False)))
        with self.assertRaises(ValueError):
            restore(self.app, '../other.zip')
        restored = restore(self.app, name)
        self.assertIn('safety', restored)
        self.assertFalse(self.app.schedules()[0]['enabled'])
        self.assertFalse(self.app.settings()['application']['auto_publish'])
        self.assertTrue(self.app.catalogue()[1]['enabled'])
        self.assertFalse(self.app.dashboard()['counts']['ready'])

    def test_filter_dates(self):
        with catalogue_db(self.root) as db:
            self.assertEqual(
                len(history(db, dict(q='A', date=datetime.now().date().isoformat()), True)['items']), 2
            )
            self.assertFalse(history(db, dict(date='2020-01-01'), True)['items'])
