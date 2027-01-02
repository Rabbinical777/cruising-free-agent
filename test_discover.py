import unittest
from datetime import date

import checker as c
import discover as d

TODAY = date(2026, 12, 14)
PLAN = {'blocked_domains': ['scholarshipset.com', 'facebook.com'],
        'trusted_hosts': ['vodacom.com', 'acme.co.za', 'dupe.co.za', 'old.co.za', 'listed.co.za', 'found.za', 'web.za', 'a.za', 'x.za'], 'daily_queries': 2, 'max_results': 10,
        'queries': [{'q': 'bursary {year} a', 'region': 'south_africa'}, {'q': 'bursary {year} b', 'region': 'south_africa'},
                    {'q': 'scholarship {year} abroad', 'region': 'abroad'}], 'seeds': []}


def page(title, body, extra=''):
    return ('<html><head><title>%s</title><meta name="description" content="Funding for students.">%s</head>'
            '<body><h1>%s</h1><p>%s</p><p>' % (title, extra, title, body) + 'Apply online. ' * 20 + '</p></body></html>')


GOOD = page('Acme Engineering Bursary 2027 | Acme Mining',
            'The Acme bursary supports South African engineering students. Applications close on 28 February 2027. Apply online.')


class Dates(unittest.TestCase):
    def test_formats(self):
        got = [x for _, x in d.find_dates('15 December 2026, March 3rd 2027 and 2027-01-31 and 5 Sept 2026')]
        self.assertEqual(sorted(got), [date(2026, 9, 5), date(2026, 12, 15), date(2027, 1, 31), date(2027, 3, 3)])

    def test_closing_future_picks_date_after_closing_word(self):
        t = 'Applications open 1 June 2026. Applications close 30 September 2027.'
        self.assertEqual(d.closing_info(t, TODAY), (date(2027, 9, 30), True))

    def test_open_and_close_on_one_line(self):
        t = 'Opens 1 June 2027 and closes 30 September 2027.'
        self.assertEqual(d.closing_info(t, TODAY), (date(2027, 9, 30), True))

    def test_past_only(self):
        self.assertEqual(d.closing_info('Closing date: 31 August 2026', TODAY), (date(2026, 8, 31), False))

    def test_no_closing_word_no_date(self):
        self.assertEqual(d.closing_info('Founded on 5 May 2019. Visit us 3 March 2027.', TODAY), (None, False))

    def test_annual_note(self):
        n = d.annual_note('Bursary info.\nWe open applications every year in September and close in October.')
        self.assertIn('every year', n)
        self.assertLessEqual(len(n), 160)
        self.assertIsNone(d.annual_note('One-off programme for 2026 only.'))


class Rules(unittest.TestCase):
    def test_hosts(self):
        self.assertTrue(d.host_blocked('www.scholarshipset.com', PLAN['blocked_domains']))
        self.assertFalse(d.host_blocked('acme.co.za', PLAN['blocked_domains']))
        self.assertTrue(d.host_trusted('x.ac.za', PLAN))
        self.assertTrue(d.host_trusted('www.vodacom.com', PLAN))
        self.assertFalse(d.host_trusted('random-bursaries.com', PLAN))
        for agg in ('allbursaries.co.za', 'www.edupstairs.org', 'setabursaries.co.za', 'grads24.co.za', 'bursariesmzanzi.co.za', 'unknownbusiness.co.za'):
            self.assertEqual(d.host_class(agg, PLAN), 'lead', agg)
        for ok in ('goseta.co.za', 'bankseta.org.za', 'www.mqa.org.za', 'chevening.org', 'www.dhet.gov.za', 'cambridgetrust.org'):
            self.assertEqual(d.host_class(ok, PLAN), 'official', ok)
        self.assertEqual(d.host_class('www.scholarshipset.com', PLAN), 'drop')

    def test_mode(self):
        self.assertEqual(d.mode_for(date(2026, 12, 1)), 'monthly')
        self.assertEqual(d.mode_for(date(2026, 12, 14)), 'weekly')   # a Monday
        self.assertEqual(d.mode_for(date(2026, 12, 15)), 'daily')
        self.assertEqual(d.mode_for(date(2026, 12, 15), 'weekly'), 'weekly')

    def test_queries_year_and_rotation(self):
        daily = d.queries_for(PLAN, 'daily', TODAY)
        self.assertEqual(len(daily), 2)
        self.assertIn('2027', daily[0]['q'])             # second half of the year looks to next intake
        self.assertEqual(len(d.queries_for(PLAN, 'weekly', TODAY)), 3)
        a = [q['q'] for q in d.queries_for(PLAN, 'daily', date(2026, 12, 15))]
        b = [q['q'] for q in d.queries_for(PLAN, 'daily', date(2026, 12, 16))]
        self.assertNotEqual(a, b)


class Analyse(unittest.TestCase):
    def ctx(self, **k):
        return dict({'region': 'south_africa'}, **k)

    def test_good_page(self):
        row, why = d.analyse(GOOD, 'https://acme.co.za/bursary', self.ctx(), TODAY)
        self.assertIsNone(why)
        self.assertEqual(row['title'], 'Acme Engineering Bursary 2027')
        self.assertEqual(row['provider'], 'Acme Mining')
        self.assertEqual(row['closing_date'], '2027-02-28')
        self.assertIn('Engineering', row['fields_of_study'])
        self.assertEqual(row['kind'], 'bursary')

    def test_closed_without_repeat_skipped(self):
        h = page('Acme Bursary', 'South African students. Closing date: 31 August 2026.')
        self.assertEqual(d.analyse(h, 'https://acme.co.za/b', self.ctx(), TODAY)[1], 'closed, no sign it repeats')

    def test_closed_but_annual_kept_with_note(self):
        h = page('Acme Bursary', 'South African students. Closing date: 31 August 2026. We open applications every year in June.')
        row, why = d.analyse(h, 'https://acme.co.za/b', self.ctx(), TODAY)
        self.assertIsNone(why)
        self.assertIn('every year', row['opens_note'])

    def test_generic_title(self):
        self.assertEqual(d.analyse(page('Bursaries', 'South Africa apply'), 'https://x.za/b', self.ctx(), TODAY)[1], 'generic or missing title')

    def test_not_about_bursary(self):
        self.assertIn('not about', d.analyse(page('Our Company History', 'South Africa apply'), 'https://x.za/h', self.ctx(), TODAY)[1])

    def test_abroad_needs_south_african_eligibility(self):
        h = page('Zeta Scholarship 2027', 'For students of Norway only. Deadline 1 March 2027.')
        self.assertEqual(d.analyse(h, 'https://zeta.org/s', self.ctx(region='abroad'), TODAY)[1], 'not clearly open to South Africans')
        h2 = page('Zeta Scholarship 2027', 'Open to students from South Africa. Deadline 1 March 2027.')
        row, why = d.analyse(h2, 'https://zeta.org/s', self.ctx(region='abroad'), TODAY)
        self.assertIsNone(why)
        self.assertEqual(row['region'], 'abroad')

    def test_stale_years(self):
        h = page('Old Bursary', 'South African students. The 2019 and 2021 intake was great.')
        self.assertEqual(d.analyse(h, 'https://x.za/o', self.ctx(), TODAY)[1], 'page only mentions past years')

    def test_search_result_needs_a_current_signal(self):
        h = page('Plain Bursary', 'South African students may apply to this bursary at any time.')
        self.assertEqual(d.analyse(h, 'https://x.za/p', self.ctx(needs_signal=True), TODAY)[1], 'undated and no current-year signal')
        self.assertIsNone(d.analyse(h, 'https://x.za/p', self.ctx(), TODAY)[1])   # trusted source: undated is fine

    def test_many_links_means_index_page(self):
        links = ''.join('<a href="/bursary-%d">b</a>' % i for i in range(30))
        h = page('Acme Bursary List', 'South Africa apply') .replace('</body>', links + '</body>')
        self.assertEqual(d.analyse(h, 'https://x.za/l', self.ctx(), TODAY)[1], 'looks like a list of many bursaries')

    def test_too_little_text(self):
        self.assertIn('too little', d.analyse('<html><title>x</title></html>', 'https://x.za/a', self.ctx(), TODAY)[1])


class FakeDb:
    def __init__(self, opps=(), found=()):
        self.opps, self.found, self.published, self.logged = list(opps), list(found), [], []
    def get(self, path):
        if path.startswith('bursary_opportunities'):
            return self.opps
        if path.startswith('bursary_discoveries'):
            return self.found
        if path.startswith('cr_extraction_log'):
            return []
        return []
    def rpc_publish(self, row):
        self.published.append(row)
        return 'added'
    def post(self, path, data, prefer=''):
        self.logged.append((path, data))
        return []


class NewsRules(unittest.TestCase):
    def test_news_path_and_title_rejected(self):
        h = page('Alumnus awarded prestigious Rhodes Scholarship', 'South African student. Apply by 1 March 2027.')
        self.assertEqual(d.analyse(h, 'https://x.ac.za/news/alumnus', {'region': 'south_africa'}, TODAY)[1], 'news or event page, not a listing')
        h2 = page('Acme Bursary 2027', 'South African. Closing 1 March 2027. Apply.')
        self.assertEqual(d.analyse(h2, 'https://x.ac.za/news/acme-bursary', {'region': 'south_africa'}, TODAY)[1], 'news or event page, not a listing')
        self.assertIsNone(d.analyse(h2, 'https://x.ac.za/newsroom/acme-bursary', {'region': 'south_africa'}, TODAY)[1])

    def test_og_article_is_not_news(self):
        h = page('Acme Bursary 2027', 'South African. Closing 1 March 2027. Apply.', '<meta property="og:type" content="article">')
        self.assertIsNone(d.analyse(h, 'https://x.za/p', {'region': 'south_africa'}, TODAY)[1])

    def test_workers_rejected(self):
        h = page('Bursaries for workers 2027', 'South African. Closing 1 March 2027. Apply.')
        self.assertEqual(d.analyse(h, 'https://x.za/w', {'region': 'south_africa'}, TODAY)[1], 'for workers or staff, not students')
        h2 = page('Unemployed bursary 2027', 'South African. Closing 1 March 2027. Apply.')
        self.assertIsNone(d.analyse(h2, 'https://x.za/u', {'region': 'south_africa'}, TODAY)[1])

    def test_search_results_read_before_checker_finds(self):
        db = FakeDb(found=[{'id': 'd1', 'url': 'https://found.za/a', 'title': 't', 'source_key': 'k'}])
        got = d.collect(PLAN, TODAY, 'weekly', db, 'k', lambda m: None, search=lambda *a: [{'url': 'https://web.za/b'}])
        self.assertEqual([u for u, _ in got], ['https://web.za/b', 'https://found.za/a'])


class Leads(unittest.TestCase):
    def test_outbound_links_only_to_funders(self):
        html = ('<a href="https://www.sasol.com/bursaries">Apply here</a><a href="https://other-aggregator.co.za/x">bursary</a>'
                '<a href="https://goseta.co.za/b.pdf">pdf bursary</a><a href="/local">bursary local</a>'
                '<a href="https://nedbank.co.za/careers">Contact</a><a href="https://goseta.co.za/bursary-2027">Bursary 2027</a>')
        plan = dict(PLAN, trusted_hosts=['sasol.com', 'nedbank.co.za'])
        got = d.outbound_funder_links(html, 'https://allbursaries.co.za/a', plan)
        self.assertEqual(got, ['https://www.sasol.com/bursaries', 'https://goseta.co.za/bursary-2027'])

    def test_lead_pages_queue_funder_pages_and_are_never_listed(self):
        lead = page('Sasol Bursary 2027', 'South Africa. Closing 1 March 2027. Apply.', '') .replace('</body>', '<a href="https://www.sasol.com/bursary-2027">Apply here</a></body>')
        funder = GOOD.replace('Acme', 'Sasol')
        pages = {'https://allbursaries.co.za/sasol': lead, 'https://www.sasol.com/bursary-2027': funder}
        def fetch(url, hosts):
            if url.endswith('/robots.txt'):
                raise __import__('urllib.error').error.HTTPError(url, 404, 'nf', {}, None)
            return pages[url], url
        db = FakeDb()
        plan = dict(PLAN, trusted_hosts=['sasol.com'])
        d.run(db, plan, 'k', today=TODAY, mode='weekly', fetch=fetch, search=lambda *a: [{'url': 'https://allbursaries.co.za/sasol'}],
              sleep=lambda s: None, log=lambda m: None)
        self.assertEqual([r['official_url'] for r in db.published], ['https://www.sasol.com/bursary-2027'])


class MoreLeads(unittest.TestCase):
    def test_empty_attributes_do_not_crash(self):
        html = '<a href title>Bursary</a><a href="https://x.za/b" title aria-label>Apply here for the bursary</a>'
        got = d.outbound_funder_links(html, 'https://allbursaries.co.za/a', dict(PLAN, trusted_hosts=['x.za']))
        self.assertEqual(got, ['https://x.za/b'])

    def test_unknown_company_site_followed_but_aggregators_not(self):
        html = '<a href="https://www.sarb.co.za/bursary">Apply here</a><a href="https://studybursaryhub.com/x">apply bursary</a><a href="https://goseta.co.za/b">bursary</a>'
        got = d.outbound_funder_links(html, 'https://allbursaries.co.za/a', PLAN)
        self.assertEqual(got, ['https://www.sarb.co.za/bursary', 'https://goseta.co.za/b'])

    def test_aggregator_text_rejected_when_from_lead(self):
        h = page('Acme Bursary 2027', 'South African. Closing 1 March 2027. Apply. Leave a reply. Related posts.')
        self.assertEqual(d.analyse(h, 'https://acme-co.com/b', {'region': 'south_africa', 'from_lead': True}, TODAY)[1], 'reads like an aggregator, not the funder')
        self.assertIsNone(d.analyse(h, 'https://acme-co.com/b', {'region': 'south_africa'}, TODAY)[1])


class ShareLinks(unittest.TestCase):
    def test_share_buttons_never_followed(self):
        html = ('<a href="https://api.whatsapp.com/send?text=Bursary+2027&url=x">Share bursary</a>'
                '<a href="https://t.me/share/url?url=https://a.za">bursary</a>'
                '<a href="https://vk.com/share.php?url=https://a.za">bursary</a>'
                '<a href="https://www.sarb.co.za/bursary">Apply here</a>'
                '<a href="https://unknown-biz.co.za/share/bursary">share bursary</a>')
        plan = dict(PLAN, blocked_domains=PLAN['blocked_domains'] + ['whatsapp.com', 't.me', 'vk.com'])
        got = d.outbound_funder_links(html, 'https://allbursaries.co.za/a', plan)
        self.assertEqual(got, ['https://www.sarb.co.za/bursary'])


class Blocked(unittest.TestCase):
    def test_blocked_hosts_never_become_candidates(self):
        plan = dict(PLAN, blocked_domains=['docs.google.com', 'forms.gle'], seeds=[{'url': 'https://docs.google.com/forms/d/e/abc/viewform', 'region': 'abroad'}])
        db = FakeDb(found=[{'id': 'd1', 'url': 'https://forms.gle/xyz', 'title': 't', 'source_key': 'k'},
                           {'id': 'd2', 'url': 'https://ok.za/b', 'title': 't', 'source_key': 'k'}])
        got = d.collect(plan, TODAY, 'weekly', db, '', lambda m: None)
        self.assertEqual([u for u, _ in got], ['https://ok.za/b'])


class Robust(unittest.TestCase):
    def test_clean_url_encodes_spaces(self):
        self.assertEqual(d.clean_url('https://a.za/news/8th Annual - Scholarship'), 'https://a.za/news/8th%20Annual%20-%20Scholarship')
        self.assertEqual(d.clean_url('https://a.za/a%20b?x=1&y=2'), 'https://a.za/a%20b?x=1&y=2')

    def test_unexpected_error_skips_page_not_run(self):
        import http.client
        def fetch(url, hosts):
            if url.endswith('/robots.txt'):
                raise __import__('urllib.error').error.HTTPError(url, 404, 'nf', {}, None)
            raise http.client.InvalidURL('bad')
        db = FakeDb(found=[{'id': 'd1', 'url': 'https://a.za/x y', 'title': 't', 'source_key': 'k'}])
        logs = []
        d.run(db, PLAN, '', today=TODAY, mode='weekly', fetch=fetch, sleep=lambda s: None, log=logs.append)
        self.assertTrue(any('skip' in l and 'InvalidURL' in l for l in logs))
        self.assertTrue(any(l.startswith('Done:') for l in logs))


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.pages = {
            'https://acme.co.za/bursary': GOOD,
            'https://dupe.co.za/b': GOOD,                     # same title as the first
            'https://old.co.za/b': page('Old Bursary', 'South African. Closing date: 1 March 2020. Apply.'),
            'https://listed.co.za/b': page('Listed Bursary', 'South Africa closing date 1 March 2027'),
        }
        def fetch(url, hosts):
            if url.endswith('/robots.txt'):
                raise __import__('urllib.error').error.HTTPError(url, 404, 'nf', {}, None)
            if url not in self.pages:
                raise c.CheckError('unreachable')
            return self.pages[url], url
        self.fetch = fetch
        self.logs = []
        def search(key, q, depth, plan):
            return [{'url': 'https://acme.co.za/bursary'}, {'url': 'https://www.scholarshipset.com/x'},
                    {'url': 'https://dupe.co.za/b'}, {'url': 'https://random.com/x'}, {'url': 'https://old.co.za/b'},
                    {'url': 'https://listed.co.za/b'}, {'url': 'http://insecure.za/x'}]
        self.search = search

    def go(self, db, key='k', dry=False):
        return d.run(db, PLAN, key, today=TODAY, mode='weekly', dry_run=dry, fetch=self.fetch, search=self.search,
                     sleep=lambda s: None, log=self.logs.append)

    def test_adds_only_the_good_new_page(self):
        db = FakeDb(opps=[{'official_url': 'https://listed.co.za/b/', 'title': 'Listed Bursary'}])
        added = self.go(db)
        self.assertEqual([r['official_url'] for r in db.published], ['https://acme.co.za/bursary'])
        self.assertEqual(len(added), 1)

    def test_dry_run_publishes_nothing(self):
        db = FakeDb()
        added = self.go(db, dry=True)
        self.assertEqual(db.published, [])
        self.assertEqual(sorted(r['title'] for r in added), ['Acme Engineering Bursary 2027', 'Listed Bursary'])  # duplicate title dropped

    def test_no_key_skips_search_but_reads_checker_finds(self):
        db = FakeDb(found=[{'id': 'd1', 'url': 'https://acme.co.za/bursary', 'title': 't', 'source_key': 'x'}])
        self.go(db, key='')
        self.assertTrue(any('TAVILY_API_KEY is not set' in l for l in self.logs))
        self.assertEqual(len(db.published), 1)
        self.assertEqual(db.published[0]['discovery_url'], 'https://acme.co.za/bursary')
        self.assertTrue(any(p.startswith('cr_extraction_log') for p, _ in db.logged))

    def test_auto_publish_off_publishes_nothing(self):
        import os
        os.environ['AUTO_PUBLISH'] = 'false'
        try:
            db = FakeDb()
            self.go(db)
        finally:
            del os.environ['AUTO_PUBLISH']
        self.assertEqual(db.published, [])

    def test_search_failure_does_not_crash(self):
        def boom(*a, **k):
            raise c.CheckError('Search HTTP 432')
        db = FakeDb()
        d.run(db, PLAN, 'k', today=TODAY, mode='weekly', fetch=self.fetch, search=boom, sleep=lambda s: None, log=self.logs.append)
        self.assertTrue(any('Search failed' in l for l in self.logs))

    def test_max_new_cap(self):
        old = d.MAX_NEW
        d.MAX_NEW = 0
        try:
            db = FakeDb()
            self.go(db)
        finally:
            d.MAX_NEW = old
        self.assertEqual(db.published, [])


class Titles(unittest.TestCase):
    def test_tagline_becomes_the_name(self):
        self.assertEqual(d.tidy_title('The Mandela Rhodes Scholarship is a life-changing leadership journey.'), 'The Mandela Rhodes Scholarship')

    def test_keeps_the_funding_part_of_a_pipe_title(self):
        self.assertEqual(d.tidy_title('Acme Engineering Bursary 2027 | Acme Mining'), 'Acme Engineering Bursary 2027')
        self.assertEqual(d.tidy_title('Vodacom | Vodacom Foundation Bursary'), 'Vodacom Foundation Bursary')

    def test_plain_names_are_untouched(self):
        self.assertEqual(d.tidy_title('Ruth First Scholarship 2027'), 'Ruth First Scholarship 2027')

    def test_long_sentence_without_a_fallback_is_rejected(self):
        long = 'Apply now for the chance to receive funding that will change your life and the lives of everyone around you this year'
        self.assertEqual(d.tidy_title(long, ''), '')

    def test_marketing_lines_are_not_names(self):
        self.assertEqual(d.tidy_title('Unlock Your Future: Apply for the 2027 Mayoral Bursary Today!', ''), '')
        self.assertEqual(d.tidy_title('Invest in your future.', 'Pyrotec Bursary | Pyrotec'), 'Pyrotec Bursary')

    def test_long_title_falls_back_to_the_page_title(self):
        long = 'Apply now for the chance to receive funding that will change your life and the lives of everyone around you this year'
        self.assertEqual(d.tidy_title(long, 'Acme Bursary | Acme'), 'Acme Bursary')


class NewsPages(unittest.TestCase):
    def test_conference_and_launch_pages_are_not_listings(self):
        for title in ('CUT hosts the International Conference on the Scholarship of Teaching and Learning',
                      'University launches new bursary for engineers', 'Foundation announces bursary partnership with Acme'):
            row, reason = d.analyse(page(title, 'South African students. Applications close 28 February 2027.'), 'https://acme.co.za/x', {}, TODAY)
            self.assertIsNone(row, title)

    def test_marketing_title_on_a_bursary_page_uses_the_provider_name(self):
        row, reason = d.analyse(page('Invest in your future.', 'Pyrotec bursary for South African students. Applications close on 28 February 2027.', '<meta property="og:site_name" content="Pyrotec">'),
                                'https://pyrotec.co.za/bursary/', {'provider': 'Pyrotec'}, TODAY)
        self.assertIsNotNone(row, reason)
        self.assertEqual(row['title'], 'Pyrotec Bursary')

    def test_real_listing_still_passes(self):
        row, reason = d.analyse(GOOD, 'https://acme.co.za/bursary', {}, TODAY)
        self.assertIsNotNone(row, reason)
        self.assertEqual(row['title'], 'Acme Engineering Bursary 2027')


if __name__ == '__main__':
    unittest.main()
