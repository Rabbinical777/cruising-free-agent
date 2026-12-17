import unittest
from datetime import date
import digest as g


class FakeDb:
    def __init__(self, reminders, recipients, new):
        self.r, self.u, self.n, self.logged = reminders, recipients, new, set()
    def rpc(self, name):
        return {'cr_reminder_items': self.r, 'cr_digest_recipients': self.u}[name]
    def post(self, path, data, prefer=''):
        if path == 'rpc/cr_digest_new_items':
            return self.n
        key = (data['p_user'], data['p_kind'])
        if key in self.logged:
            return [False]
        self.logged.add(key)
        return [True]


TODAY = date(2026, 12, 21)  # a Monday
REM = [{'user_id': 'a', 'email': 'a@x.test', 'full_name': 'Ann Lee', 'title': 'Bursary <One>', 'deadline': '2026-12-24', 'official_url': 'https://x.ac.za'}]
USR = [{'user_id': 'a', 'email': 'a@x.test', 'full_name': 'Ann Lee', 'interests': ['Engineering'], 'plan': 'elite'}]
NEW = [{'title': 'Arts Bursary', 'deadline': None, 'official_url': 'https://a.ac.za'}, {'title': 'Engineering Bursary', 'deadline': '2027-01-31', 'official_url': 'https://e.ac.za'}]


class T(unittest.TestCase):
    def test_sends_reminder_and_digest_once(self):
        db, out = FakeDb(REM, USR, NEW), []
        send = lambda *a: out.append(a)
        self.assertEqual(g.run(db, 'k', 's@x.test', TODAY, send=send, log=lambda *_: None), 2)
        self.assertEqual(g.run(db, 'k', 's@x.test', TODAY, send=send, log=lambda *_: None), 0)
        self.assertEqual(len(out), 2)

    def test_html_is_escaped(self):
        db, out = FakeDb(REM, [], []), []
        g.run(db, 'k', 's@x.test', TODAY, send=lambda *a: out.append(a), log=lambda *_: None)
        self.assertIn('Bursary &lt;One&gt;', out[0][5])
        self.assertIn('3 days', out[0][5])

    def test_digest_only_on_monday(self):
        db = FakeDb([], USR, NEW)
        self.assertEqual(g.run(db, 'k', 's', date(2026, 12, 22), send=lambda *a: None, log=lambda *_: None), 0)
        self.assertEqual(g.run(db, 'k', 's', date(2026, 12, 22), force_digest=True, send=lambda *a: None, log=lambda *_: None), 1)

    def test_interest_match_first(self):
        self.assertEqual(g.pick_items(NEW, ['Engineering'])[0]['title'], 'Engineering Bursary')

    def test_dry_run_sends_nothing(self):
        db, out = FakeDb(REM, USR, NEW), []
        g.run(db, 'k', 's', TODAY, dry_run=True, send=lambda *a: out.append(a), log=lambda *_: None)
        self.assertEqual(out, [])

    def test_send_failure_does_not_crash(self):
        def boom(*a):
            raise OSError('x')
        self.assertEqual(g.run(FakeDb(REM, [], []), 'k', 's', TODAY, send=boom, log=lambda *_: None), 0)


if __name__ == '__main__':
    unittest.main()
