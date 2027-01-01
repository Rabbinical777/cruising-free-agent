import unittest
from datetime import date
from urllib.error import HTTPError

import refresh as r

TODAY = date(2026, 12, 17)


def html(body):
    return '<html><head><title>Acme Bursary</title></head><body><p>%s</p></body></html>' % body


class FakeDb:
    def __init__(self, items, result='updated'):
        self.items, self.posts, self.result = items, [], result
    def get(self, path):
        return self.items
    def post(self, path, data, prefer=''):
        self.posts.append((path, data))
        return self.result


def item(**k):
    return dict({'item_id': '11111111-1111-1111-1111-111111111111', 'title': 'Acme Bursary', 'official_url': 'https://acme.co.za/b',
                 'deadline': None, 'opens_note': None}, **k)


def fetcher(pages):
    def f(url, hosts):
        if url.endswith('/robots.txt'):
            raise HTTPError(url, 404, 'nf', {}, None)
        v = pages[url]
        if isinstance(v, Exception):
            raise v
        return v, url
    return f


class Decide(unittest.TestCase):
    def test_fills_missing_deadline(self):
        self.assertEqual(r.decide(item(), 'Applications close on 28 February 2027.', TODAY), {'deadline': '2027-02-28'})

    def test_rolls_expired_deadline_forward(self):
        self.assertEqual(r.decide(item(deadline='2026-09-30'), 'Closing date: 30 September 2027', TODAY), {'deadline': '2027-09-30'})

    def test_keeps_future_deadline(self):
        self.assertEqual(r.decide(item(deadline='2027-01-31'), 'Closing date: 15 March 2027', TODAY), {})

    def test_annual_note_added_to_closed_listing(self):
        got = r.decide(item(deadline='2026-09-30'), 'Closing date: 30 September 2026. We open applications every year in June.', TODAY)
        self.assertIn('every year', got['opens_note'])

    def test_nothing_when_page_has_no_dates(self):
        self.assertEqual(r.decide(item(), 'Welcome to our bursary page.', TODAY), {})


class Run(unittest.TestCase):
    def go(self, items, pages, dry=False, result='updated'):
        db = FakeDb(items, result)
        logs = []
        out = r.run(db, today=TODAY, dry_run=dry, fetch=fetcher(pages), sleep=lambda s: None, log=logs.append)
        return db, out, logs

    def test_updates_deadline_and_posts(self):
        db, out, _ = self.go([item()], {'https://acme.co.za/b': html('Applications close on 28 February 2027. ' * 5)})
        self.assertEqual(db.posts[0][0], 'rpc/cr_agent_update_item')
        self.assertEqual(db.posts[0][1]['p']['deadline'], '2027-02-28')

    def test_404_marks_dead(self):
        db, out, _ = self.go([item()], {'https://acme.co.za/b': HTTPError('u', 404, 'nf', {}, None)})
        self.assertTrue(db.posts[0][1]['p']['dead'])

    def test_500_is_not_dead(self):
        db, out, _ = self.go([item()], {'https://acme.co.za/b': HTTPError('u', 503, 'x', {}, None)})
        self.assertNotIn('dead', db.posts[0][1]['p'])

    def test_unexpected_error_skips_not_crashes(self):
        db, out, logs = self.go([item(), item(item_id='22222222-2222-2222-2222-222222222222', official_url='https://b.co.za/x')],
                                {'https://acme.co.za/b': ValueError('boom'), 'https://b.co.za/x': html('Closing date: 1 March 2027. ' * 5)})
        self.assertEqual(len(db.posts), 2)

    def test_dry_run_posts_nothing(self):
        db, out, _ = self.go([item()], {'https://acme.co.za/b': html('Applications close on 28 February 2027. ' * 5)}, dry=True)
        self.assertEqual(db.posts, [])
        self.assertEqual(out['counts'], {'updated': 1})

    def test_removed_is_reported(self):
        db, out, logs = self.go([item()], {'https://acme.co.za/b': HTTPError('u', 410, 'gone', {}, None)}, result='removed')
        self.assertTrue(any('REMOVED' in l for l in logs))


class Requirements(unittest.TestCase):
    TEXT = 'Grade 12 learners who are residents of Limpopo with a minimum APS of 26. Closes 28 February 2027.'

    def test_fills_blank_requirements(self):
        out = r.decide(item(deadline='2027-02-28'), self.TEXT, TODAY)
        self.assertEqual(out, {'min_aps': 26, 'provinces': ['Limpopo'], 'grades': ['Grade 12', 'Matric completed']})

    def test_never_replaces_a_value_already_there(self):
        out = r.decide(item(deadline='2027-02-28', min_aps=30, provinces=['Gauteng'], grades=['Grade 11']), self.TEXT, TODAY)
        self.assertEqual(out, {})


if __name__ == '__main__':
    unittest.main()
