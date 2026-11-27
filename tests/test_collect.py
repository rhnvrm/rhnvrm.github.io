import importlib.util
from pathlib import Path
import unittest
import tempfile
import json
import sys
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('collect', Path(__file__).parents[1] / 'scripts/collect.py')
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)

class CollectionTests(unittest.TestCase):
    def test_recovery_starts_before_last_success_after_long_outage(self):
        now = c.parse_time('2026-11-27T10:00:00Z')
        previous = {'updated_at': '2026-11-11T15:30:00+05:30'}
        self.assertEqual(c.collection_since(previous, now), c.parse_time('2026-11-10T10:00:00Z'))

    def test_first_and_recent_collections_keep_fourteen_day_overlap(self):
        now = c.parse_time('2026-11-27T10:00:00Z')
        for previous in ({}, {'updated_at': '2026-11-26T10:00:00Z'}):
            self.assertEqual(c.collection_since(previous, now), now - c.timedelta(days=14))

    def test_recovery_includes_archived_and_historical_external_repositories(self):
        since = c.parse_time('2026-11-10T10:00:00Z')
        def repo(name, archived=False):
            return dict(private=False, visibility='public', fork=False, name=name.split('/')[1],
                        full_name=name, html_url='https://github.com/' + name, archived=archived,
                        pushed_at='2026-11-12T00:00:00Z', owner={'login': name.split('/')[0]})
        archived = repo('rhnvrm/archived', archived=True)
        external = repo('other/contribution')
        commit = dict(sha='abc', author={'login':'rhnvrm'}, html_url='https://github.com/other/contribution/commit/abc',
                      commit={'author':{'date':'2026-11-12T00:00:00Z'}, 'message':'Recovered work'})
        previous = dict(updated_at='2026-11-11T10:00:00Z', activity=[dict(
            id='commit:other/contribution:abc', repo='other/contribution', kind='Commit',
            title='Recovered work', url=commit['html_url'], at='2026-11-12T00:00:00Z')])
        calls = []
        def pages(path, **kwargs):
            if path.startswith('/users/rhnvrm/repos'):
                return [archived]
            if path.startswith('/users/rhnvrm/events'):
                return [] # Push events for the external repository have expired.
            calls.append(path)
            self.assertEqual(parse_qs(urlparse(path).query)['since'], [since.isoformat()])
            return [commit]
        with patch.object(c, 'collection_since', return_value=since), patch.object(c, 'pages', side_effect=pages), patch.object(c, 'api', return_value=external):
            snapshot = c.collect(dict(user='rhnvrm', owners=['rhnvrm'], exclude=[]), previous)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(snapshot['activity']), 2) # Overlapping commit was deduplicated.
        self.assertIn('other/contribution', snapshot['public_repositories'])

    def test_unrecoverable_event_gap_is_recorded_and_retained(self):
        previous = dict(updated_at='2026-11-11T10:00:00Z', event_gaps=[dict(since='old', until='old')])
        event = self.event(created_at='2026-11-25T10:00:00Z', type='WatchEvent')
        with patch.object(c, 'pages', return_value=[event]):
            snapshot = c.collect(dict(user='rhnvrm', owners=[], exclude=[]), previous)
        self.assertEqual(snapshot['event_gaps'], previous['event_gaps'] + [dict(
            since='2026-11-11T10:00:00+00:00', until='2026-11-25T10:00:00+00:00')])

    def test_event_history_overlapping_last_success_does_not_report_gap(self):
        with patch.object(c, 'pages', return_value=[self.event(type='WatchEvent')]):
            snapshot = c.collect(dict(user='rhnvrm', owners=[], exclude=[]), {'updated_at':'2026-11-11T10:00:00Z'})
        self.assertEqual(snapshot['event_gaps'], [])

    def test_failed_refresh_preserves_files_and_offline_build_keeps_timestamp(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'data').mkdir()
            (root / 'static').mkdir()
            (root / 'data/settings.json').write_text(json.dumps(dict(user='rhnvrm', owners=[], exclude=[], featured=[])))
            saved = dict(updated_at='2026-11-11T10:00:00Z', projects=[], activity=[], public_repositories=[])
            (root / 'data/github.json').write_text(json.dumps(saved))
            (root / 'static/github.json').write_text('previous public snapshot')
            before = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
            with patch.object(c, 'ROOT', root), patch.object(sys, 'argv', ['collect.py']), patch.object(c, 'api', side_effect=RuntimeError('API unavailable')):
                with self.assertRaises(RuntimeError):
                    c.main()
            self.assertEqual(before, {p:p.read_bytes() for p in root.rglob('*') if p.is_file()})
            with patch.object(c, 'ROOT', root), patch.object(sys, 'argv', ['collect.py', '--offline']), patch.object(c, 'api', side_effect=AssertionError('Offline build called API')):
                c.main()
            self.assertEqual(json.loads((root / 'static/github.json').read_text())['updated_at'], saved['updated_at'])

    def test_event_collection_stops_at_github_limit(self):
        settings = dict(user='rhnvrm', owners=[], exclude=[])
        # Three full pages must not trigger a fourth request. Exercise collect()
        # so this also checks that the event endpoint uses the pagination cap.
        with patch.object(c, 'api', side_effect=[[{}] * 100] * 3) as api:
            snapshot = c.collect(settings, {})
        self.assertEqual(api.call_count, 3)
        self.assertEqual(api.call_args.args[0], '/users/rhnvrm/events/public?per_page=100&page=3')
        self.assertEqual(snapshot['activity'], [])

    def test_other_collections_can_exceed_three_pages(self):
        with patch.object(c, 'api', side_effect=[[{}] * 100] * 3 + [[{}]]) as api:
            self.assertEqual(len(c.pages('/users/rhnvrm/repos')), 301)
        self.assertEqual(api.call_count, 4)

    def test_pagination_stops_at_short_page(self):
        with patch.object(c, 'api', return_value=[{}]) as api:
            self.assertEqual(c.pages('/users/rhnvrm/events/public', max_pages=3), [{}])
        api.assert_called_once()

    def test_pagination_does_not_hide_api_errors(self):
        error = c.HTTPError('https://api.github.com', 422, 'Unprocessable Entity', {}, None)
        with patch.object(c, 'api', side_effect=error):
            with self.assertRaises(c.HTTPError):
                c.pages('/users/rhnvrm/events/public', max_pages=3)

    def event(self, **changes):
        data = dict(id='1', public=True, actor={'login':'rhnvrm'}, repo={'name':'oddship/test'},
                    created_at='2026-10-18T22:00:00Z', type='IssuesEvent',
                    payload={'action':'opened','issue':{'title':'Fix <escaping>', 'html_url':'https://github.com/oddship/test/issues/1'}})
        return dict(data, **changes)

    def test_private_and_other_authors_excluded(self):
        self.assertIsNone(c.normalize_event(self.event(public=False), 'rhnvrm'))
        self.assertIsNone(c.normalize_event(self.event(actor={'login':'other'}), 'rhnvrm'))
        self.assertFalse(c.public_repo({'private':True}))
        self.assertFalse(c.public_repo({'private':False}))
        self.assertFalse(c.public_repo({'visibility':'public'}))

    def test_private_metadata_cannot_reach_any_rendered_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'data').mkdir()
            (root / 'static').mkdir()
            snapshot = dict(updated_at='2026-10-19T00:00:00Z', public_repositories=[],
                            projects=[dict(private=True, visibility='private', full_name='example/secret-project')],
                            activity=[dict(id='1',repo='example/secret-project',at='2026-10-19T00:00:00Z',kind='Commit',title='confidential-title',url='https://example.invalid')])
            with patch.object(c, 'ROOT', root):
                c.render(snapshot, {'featured':[], 'exclude':[]})
            for path in root.rglob('*'):
                if path.is_file():
                    self.assertNotIn('secret-project', path.read_text())
                    self.assertNotIn('confidential-title', path.read_text())
            self.assertEqual(json.loads((root / 'data/github.json').read_text())['activity'], [])

    def test_merged_pr_is_not_closed_pr(self):
        event = self.event(type='PullRequestEvent', payload={'action':'closed','pull_request':{'merged':True,'title':'Ship it','html_url':'https://github.com/a/b/pull/1'}})
        self.assertEqual(c.normalize_event(event, 'rhnvrm')['kind'], 'Merged PR')

    def test_pushes_and_stars_do_not_become_authored_work(self):
        for kind in ('PushEvent','WatchEvent'):
            self.assertIsNone(c.normalize_event(self.event(type=kind), 'rhnvrm'))

    def test_local_day_and_escaping(self):
        at = c.datetime.fromisoformat('2026-10-18T22:00:00+00:00')
        self.assertEqual(at.astimezone(c.IST).date().isoformat(), '2026-10-19')
        self.assertEqual(c.md('[bad]\ntext'), r'\[bad\] text')

if __name__ == '__main__':
    unittest.main()
