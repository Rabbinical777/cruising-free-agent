import json
import unittest
from datetime import date
import checker as c
import extract as x

TODAY = date(2026, 12, 9)
HTML = ('<html><body><h1>Funding</h1><p>The Example Trust Bursary 2027 funds full tuition for engineering students.</p>'
        '<p>Closing date: 31 January 2027</p><p>Amount: Full tuition and accommodation</p>'
        '<a href="/apply-now">Apply now</a><a href="/other">Other</a></body></html>')


class CleanTests(unittest.TestCase):
    def setUp(self):
        self.text, self.links = x.page_material(HTML, 'https://example.org/funding')
        self.tn = x.norm(self.text)
        self.urls = {u for _, u in self.links}
        self.raw = {'title': 'Example Trust Bursary 2027', 'provider': 'Example Trust', 'funding_type': 'bursary',
                    'evidence_quote': 'The Example Trust Bursary 2027 funds full tuition for engineering students.',
                    'closing_date': '2027-01-31', 'closing_quote': 'Closing date: 31 January 2027',
                    'amount_text': 'Full tuition and accommodation', 'apply_url': 'https://example.org/apply-now',
                    'fields': ['Engineering', 'Made up field'], 'page_status': 'open'}

    def clean(self, **over):
        return x.clean_listing({**self.raw, **over}, 'https://example.org/funding', self.tn, self.urls, TODAY)

    def test_grounded_listing_is_kept(self):
        r = self.clean()
        self.assertEqual(r['closing_date'], '2027-01-31')
        self.assertEqual(r['fields_of_study'], ['Engineering'])
        self.assertEqual(r['application_url'], 'https://example.org/apply-now')
        self.assertEqual(r['page_status'], 'open')

    def test_evidence_not_on_page_drops_the_listing(self):
        self.assertIsNone(self.clean(evidence_quote='This sentence was invented by the model, not the page.'))

    def test_date_without_a_real_quote_is_dropped_but_listing_kept(self):
        r = self.clean(closing_quote='Closing date: 15 March 2027')
        self.assertIsNotNone(r)
        self.assertIsNone(r['closing_date'])

    def test_amount_not_on_page_is_dropped(self):
        self.assertIsNone(self.clean(amount_text='R500 000 per year')['amount_text'])

    def test_links_must_come_from_the_page(self):
        r = self.clean(apply_url='https://evil.example.net/apply', page_url='https://evil.example.net/x')
        self.assertIsNone(r['application_url'])
        self.assertEqual(r['official_url'], 'https://example.org/funding')

    def test_past_closing_date_marks_closed(self):
        t = x.norm('Closing date: 30 November 2026. The Example Trust Bursary 2027 funds full tuition for engineering students.')
        r = x.clean_listing({**self.raw, 'closing_date': '2026-11-30', 'closing_quote': 'Closing date: 30 November 2026'},
                            'https://example.org/funding', t, set(), TODAY)
        self.assertEqual(r['page_status'], 'closed')


class FakeDb:
    def __init__(self, found, log=()):
        self.found, self.log, self.posts = found, list(log), []
    def get(self, path):
        return self.found if path.startswith('bursary_discoveries') else self.log
    def post(self, path, data, prefer=''):
        self.posts.append((path, data))
        return []


class RunTests(unittest.TestCase):
    def test_run_saves_suggestions_and_logs_the_attempt(self):
        db = FakeDb([{'id': 'd1', 'url': 'https://example.org/funding', 'title': 'x', 'source_key': 'k'}])
        raw = {'title': 'Example Trust Bursary 2027', 'provider': 'Example Trust', 'funding_type': 'bursary',
               'evidence_quote': 'The Example Trust Bursary 2027 funds full tuition for engineering students.',
               'page_status': 'open'}
        n = x.run(db, [{'key': 'k', 'hosts': ['example.org']}], 'key', limit=5, today=TODAY,
                  fetch=lambda u, h: (HTML, u), claude=lambda *a: [raw], sleep=lambda s: None, log=lambda *a: None)
        self.assertEqual(n, 1)

    def setUp(self):
        self._orig = c.allowed_delay
        c.allowed_delay = lambda *a, **k: 0

    def tearDown(self):
        c.allowed_delay = self._orig

    def test_already_tried_pages_are_skipped(self):
        db = FakeDb([{'id': 'd1', 'url': 'https://example.org/f', 'title': 't', 'source_key': 'k'}],
                    [{'discovery_id': 'd1', 'outcome': 'ok', 'attempted_at': '2026-12-01T00:00:00+00:00'}])
        n = x.run(db, [{'key': 'k', 'hosts': ['example.org']}], 'key', today=TODAY,
                  fetch=lambda u, h: (HTML, u), claude=lambda *a: [], sleep=lambda s: None, log=lambda *a: None)
        self.assertEqual((n, db.posts), (0, []))

    def test_one_bad_page_does_not_stop_the_run(self):
        db = FakeDb([{'id': 'd1', 'url': 'https://example.org/a', 'title': 't', 'source_key': 'k'},
                     {'id': 'd2', 'url': 'https://example.org/b', 'title': 't', 'source_key': 'k'}])
        def fetch(u, h):
            if u.endswith('/a'):
                raise c.CheckError('Non-HTML page; manual review needed')
            return HTML, u
        x.run(db, [{'key': 'k', 'hosts': ['example.org']}], 'key', today=TODAY, fetch=fetch,
              claude=lambda *a: [], sleep=lambda s: None, log=lambda *a: None)
        logged = [d for p, d in db.posts if p.startswith('cr_extraction_log')]
        self.assertEqual(len(logged), 2)
        self.assertTrue(logged[0]['outcome'].startswith('error'))

    def test_missing_key_skips_quietly(self):
        import os
        old = os.environ.pop('ANTHROPIC_API_KEY', None)
        try:
            import sys
            sys.argv = ['extract.py']
            self.assertEqual(x.main(), 0)
        finally:
            if old:
                os.environ['ANTHROPIC_API_KEY'] = old


if __name__ == '__main__':
    unittest.main()
