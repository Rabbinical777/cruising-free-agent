#!/usr/bin/env python3
"""Search agent for The Bursary App. Costs nothing to run.

1. Finds candidate pages: web search (Tavily free plan), a short list of international funders,
   and the official pages the daily checker already found.
2. Reads each page with plain rules (no AI): title, closing date, "opens every year" wording,
   whether it is open to South Africans.
3. Adds what passes as a POTENTIAL listing (never Verified). Students are told to confirm on the funder's page.

Safety rules kept from the checker: https only, robots.txt obeyed, no redirects off the host,
TLS never disabled. Aggregator and social sites are never listed. Existing listings are never changed.
"""
import argparse
import html as htmllib
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener

import checker as c
import requirements as req
from extract import Rest, page_material  # noqa: F401  (page_material kept for parity with extract.py)

ROOT = c.ROOT
SEARCH_URL = 'https://api.tavily.com/search'
MAX_NEW = int(os.environ.get('DISCOVER_MAX_NEW', '40'))
MAX_FETCH = int(os.environ.get('DISCOVER_MAX_FETCH', '160'))
MAX_LEADS = int(os.environ.get('DISCOVER_MAX_LEADS', '25'))
RETRY_AFTER_DAYS = 14

MONTHS = {m: i + 1 for i, m in enumerate(
    ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'])}
MONTHS.update({'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'sept': 9, 'oct': 10, 'nov': 11, 'dec': 12})
MON = r'(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)'
DATE_A = re.compile(r'\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?' + MON + r'\.?,?\s+(20\d\d)\b', re.I)
DATE_B = re.compile(r'\b' + MON + r'\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d)\b', re.I)
DATE_C = re.compile(r'\b(20\d\d)[-/](\d{1,2})[-/](\d{1,2})\b')
CLOSE_WORDS = re.compile(r'clos(?:es|ing|e)\b|deadline|due date|apply by|applications? (?:end|must be)|submit(?:ted)? by|no later than', re.I)
ANNUAL = re.compile(r'(?:every|each) year|annual(?:ly)?\b|opens? (?:in|during|around|from) (?:early |late |mid-?)?' + MON, re.I)
RELEVANT = re.compile(r'bursar|scholarship|fellowship|stipend|funding', re.I)
GENERIC_TITLES = {'bursaries', 'bursary', 'scholarships', 'scholarship', 'contact us', 'contact', 'home', 'financial aid',
                  'student funding', 'funding', 'external bursaries', 'external bursary opportunities', 'payable fees', 'apply now',
                  'careers', 'students', 'graduates', 'bursary applications', 'apply'}
NEWS_PATH = re.compile(r'/(news|blog|blogs|articles?|events?|press|stories|media-releases?)/', re.I)
NEWS_TITLE = re.compile(r'conference|\bwinners?\b|awarded|alumnus|alumni|graduation|congratulat|\bhosts?\b|celebrat|ceremony|webinar|workshop'
                        r'|\blaunch(?:es|ed)\b|\bannounc|\bunveil|\bdonat|\bsigns?\b|partnership with|annual report|year in review|scholarship of ', re.I)
NAME_THEN_VERB = re.compile(r'^(?P<n>(?:the\s+)?[A-Z0-9][^.!?|]{3,80}?(?:bursary|bursaries|scholarships?|programme|program|award|fellowship|fund|trust|foundation))\s+(?:is|are|offers|provides|helps|gives|supports)\b', re.I)
NOT_STUDENTS = re.compile(r'\b(workers|employees|staff)\b', re.I)
SA_WORDS = re.compile(r'south africa|south african|\bsa citizens?\b', re.I)
OPEN_ABROAD = re.compile(r'south africa|south african|african|all nationalit|any nationalit|international students|developing countr|low- and middle|commonwealth', re.I)
FIELD_RULES = {
    'Engineering': r'engineer', 'Health sciences': r'medic|health|nursing|pharmac|dentist|physio',
    'Information technology': r'\bIT\b|computer|software|informatics|data science|cyber',
    'Commerce and accounting': r'accounting|commerce|financ|actuar|economics|\bCA\b',
    'Law': r'\blaw\b|legal|\bLLB\b', 'Education': r'teach|education|pedagog',
    'Natural sciences': r'science|physics|chemistry|biolog|mathemat', 'Agriculture': r'agricult|farming|agri\b',
    'Humanities and social sciences': r'humanit|social science|psycholog|sociolog|journalis',
    'Built environment': r'architect|quantity survey|construction|built environment|town planning',
    'Creative arts and design': r'\bart\b|design|music|creative', 'Mining and geology': r'mining|geolog|metallurg',
}


# ---------- pure helpers (tested) ----------

def find_dates(text):
    """[(position, date)] for every full date written in the text."""
    found = []
    for m in DATE_A.finditer(text):
        found.append((m.start(), m.group(1), m.group(2), m.group(3)))
    for m in DATE_B.finditer(text):
        found.append((m.start(), m.group(2), m.group(1), m.group(3)))
    out = []
    for pos, d, mon, y in found:
        try:
            out.append((pos, date(int(y), MONTHS[mon.lower()], int(d))))
        except (ValueError, KeyError):
            pass
    for m in DATE_C.finditer(text):
        try:
            out.append((m.start(), date(int(m.group(1)), int(m.group(2)), int(m.group(3)))))
        except ValueError:
            pass
    return sorted(out)


def closing_info(text, today):
    """(closing_date or None, is_future). Only dates written right after a closing word count."""
    cands = []
    for k in CLOSE_WORDS.finditer(text):
        window = text[k.start():k.start() + 120].split('\n')[0]
        ds = [d for _, d in find_dates(window)]
        if ds:
            cands.append(ds[0])
    cands = [d for d in cands if 2020 <= d.year <= 2035]
    if not cands:
        return None, False
    future = [d for d in cands if d >= today]
    if future:
        return min(future), True
    return max(cands), False


def annual_note(text):
    """The page's own sentence saying it runs every year, cut to 160 characters. None if absent."""
    for sentence in re.split(r'(?<=[.!?])\s+|\n', text):
        if ANNUAL.search(sentence) and 20 <= len(sentence) <= 400 and re.search(r'bursar|scholar|appl|open|clos', sentence, re.I):
            return ' '.join(sentence.split())[:160]
    return None


def host_blocked(host, blocked):
    host = (host or '').lower()
    return any(host == b or host.endswith('.' + b) for b in blocked)


AGGREGATOR_WORDS = re.compile(r'aggregat|bursar|scholar|opportunit|edup|edufund|career|grads|vacanc|jobs|apply|portal|mzansi|mzanzi|hub|youth|learn|study|nextstep|funds|blog|guide|news|ibursar|fundi', re.I)
OFFICIAL_SUFFIXES = ('.ac.za', '.gov.za', '.gov', '.edu', '.int', '.ac.uk', '.gov.uk', '.edu.au', '.gov.au', '.ac.nz', '.govt.nz')
SETA_HOST = re.compile(r'(^|\.)([a-z]*seta|seta-sa|mqa)\.(org|co)\.za$', re.I)


def host_class(host, plan):
    """'official' = the funder's own kind of site, 'lead' = a site that only lists other sites' bursaries, 'drop' = ignore."""
    host = (host or '').lower()
    if host_blocked(host, plan.get('blocked_domains', [])):
        return 'drop'
    if host.endswith(OFFICIAL_SUFFIXES):
        return 'official'
    if any(host == t or host.endswith('.' + t) for t in plan.get('trusted_hosts', [])):
        return 'official'
    if AGGREGATOR_WORDS.search(host.replace('www.', '', 1).split('.')[0]) and not SETA_HOST.search(host):
        return 'lead'
    if SETA_HOST.search(host) or host.endswith(('.org.za', '.org', '.eu')):
        return 'official'
    return 'lead'   # unknown commercial site: never listed, only mined for links to funders


def host_is_unknown_company(host, plan):
    """Not a known funder and not an obvious aggregator: could be a company's own site."""
    host = (host or '').lower()
    if host_class(host, plan) != 'lead' or host_blocked(host, plan.get('blocked_domains', [])):
        return False
    return not AGGREGATOR_WORDS.search(host.replace('www.', '', 1).split('.')[0])


def host_trusted(host, plan):
    return host_class(host, plan) == 'official'


def outbound_funder_links(html, base, plan, limit=5):
    """Links on a lead page that go to a funder's own site and look like 'apply' or bursary links."""
    from urllib.parse import urljoin
    p = c.Links()
    try:
        p.feed(html)
    except Exception:
        return []
    base_host = urlsplit(base).hostname
    out, seen = [], set()
    for href, text in p.links:
        if not href or href.startswith(('#', 'mailto:', 'tel:', 'javascript:')):
            continue
        try:
            u = c.canonical_url(clean_url(urljoin(base, href)))
        except (ValueError, TypeError):
            continue
        host = urlsplit(u).hostname
        if not host or host == base_host or (host_class(host, plan) != 'official' and not host_is_unknown_company(host, plan)):
            continue
        if urlsplit(u).path.lower().endswith('.pdf') or SHARE_LINK.search(u):
            continue
        if not re.search(r'bursar|scholarship|appl|official|website|funding', href + ' ' + text, re.I):
            continue
        k = u.rstrip('/')
        if k not in seen:
            seen.add(k)
            out.append(u)
        if len(out) >= limit:
            break
    return out


SHARE_LINK = re.compile(r'/(share|sharer|send|intent|sharearticle)([/?.]|$)|[?&](text|u|url|link)=https?|share\\.php', re.I)
AGGREGATOR_TEXT = re.compile(r'leave a reply|related posts|share this (post|article)|read also|not affiliated|disclaimer:|post a comment|all rights reserved by (?!the)', re.I)


def clean_url(url):
    """Encode spaces and other unsafe characters so a link with a space in it cannot crash the fetch."""
    return quote(url.strip(), safe=":/?#[]@!$&'()*+,;=%~-._")


def key_of(url):
    return c.canonical_url(url).rstrip('/')


def norm_title(t):
    return re.sub(r'[^a-z0-9]+', '', t.lower())


def mode_for(today, override=None):
    if override in ('daily', 'weekly', 'monthly'):
        return override
    if today.day == 1:
        return 'monthly'
    return 'weekly' if today.weekday() == 0 else 'daily'


def queries_for(plan, mode, today):
    qs = plan['queries']
    if mode != 'daily':
        chosen = qs
    else:
        n = max(1, int(plan.get('daily_queries', 2)))
        start = (today.toordinal() * n) % len(qs)
        chosen = [qs[(start + i) % len(qs)] for i in range(n)]
    year = today.year + 1 if today.month >= 7 else today.year
    return [{'q': x['q'].replace('{year}', str(year)), 'region': x['region']} for x in chosen]


class Head(c.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.h1, self.meta, self.site, self.og_type = '', '', '', '', ''
        self._in = None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('title', 'h1') and not getattr(self, tag if tag == 'h1' else 'title'):
            self._in = tag
        elif tag == 'meta':
            name = (a.get('name') or a.get('property') or '').lower()
            if name in ('description', 'og:description') and not self.meta:
                self.meta = a.get('content') or ''
            if name == 'og:type':
                self.og_type = (a.get('content') or '').lower()
            if name == 'og:site_name':
                self.site = a.get('content') or ''
    def handle_endtag(self, tag):
        if tag == self._in:
            self._in = None
    def handle_data(self, data):
        if self._in == 'title':
            self.title += data
        elif self._in == 'h1':
            self.h1 += data


def tidy_title(title, page_title=''):
    """Turns a headline into a listing name. Returns '' when it reads like a sentence or a news line rather than a name."""
    t = ' '.join((title or '').split())
    # "Site | Page name" or "Page name | Site": keep the part that is about funding
    if ' | ' in t:
        parts = [p.strip() for p in t.split(' | ') if p.strip()]
        good = [p for p in parts if RELEVANT.search(p)]
        if good:
            t = max(good, key=len) if len(good) > 1 and any(p.lower().startswith(parts[0].lower()) for p in good) else good[0]
    m = NAME_THEN_VERB.match(t)
    if m:  # "The Mandela Rhodes Scholarship is a life-changing journey." -> "The Mandela Rhodes Scholarship"
        t = m.group('n')
    marketing = bool(re.match(r'(unlock|invest|apply|welcome|discover|start|build|your future|secure|claim)\b', t, re.I)) or t.endswith('!')
    t = t.rstrip(' .!')
    if marketing or len(t) > 110 or len(t.split()) > 16:
        alt = ' '.join((page_title or '').split())
        for sep in (' | ', ' - ', ' – ', ' — '):
            if sep in alt:
                alt = alt.split(sep)[0]
        t = alt.rstrip(' .!') if 6 <= len(alt) <= 110 and RELEVANT.search(alt) else ''
    return t


def analyse(html, url, ctx, today):
    """Read one page. Returns (row, None) to add it, or (None, reason) to skip it."""
    head = Head()
    try:
        head.feed(html)
    except Exception:  # malformed HTML: carry on with whatever was parsed
        pass
    parser = c.PageText()
    parser.feed(html)
    lines = [' '.join(x.split()) for x in ''.join(parser.parts).splitlines()]
    text = '\n'.join(x for x in lines if x)
    if len(text) < 200:
        return None, 'too little text (may need JavaScript)'
    host = urlsplit(url).hostname or ''
    provider = ' '.join((ctx.get('provider') or head.site or '').split())
    title = ' '.join((head.h1 or head.title).split())
    page_title = ' '.join(head.title.split())
    for sep in (' | ', ' - ', ' – ', ' — '):
        if sep in title:
            first, last = title.rsplit(sep, 1)
            if len(last) <= 45 and len(first) >= 8:
                provider = provider or last
                title = first
    title = tidy_title(title[:300], page_title)[:140].strip()
    if not title:
        path = urlsplit(url).path
        if provider and re.search(r'bursar|scholarship', path, re.I):
            title = '%s %s' % (provider, 'Scholarship' if re.search(r'scholarship', path, re.I) and not re.search(r'bursar', path, re.I) else 'Bursary')
    if not title:
        return None, 'title reads like a sentence, not a name'
    if NEWS_PATH.search(urlsplit(url).path) or NEWS_TITLE.search(title):
        return None, 'news or event page, not a listing'
    if NOT_STUDENTS.search(title):
        return None, 'for workers or staff, not students'
    if len(title) < 6 or title.lower() in GENERIC_TITLES or norm_title(title) in {norm_title(g) for g in GENERIC_TITLES}:
        return None, 'generic or missing title'
    if not (RELEVANT.search(title) or RELEVANT.search(page_title)):
        return None, 'title is not about a bursary or scholarship'
    if not re.search(r'appl(?:y|ication)', text, re.I):
        return None, 'no application wording'
    link_parser = c.Links()
    link_parser.feed(html)
    if sum(1 for h, _ in link_parser.links if h and re.search(r'bursar|scholarship', h, re.I)) > 25:
        return None, 'looks like a list of many bursaries'
    if ctx.get('from_lead') and AGGREGATOR_TEXT.search(text):
        return None, 'reads like an aggregator, not the funder'
    region = ctx.get('region', 'south_africa')
    if region == 'abroad':
        if not OPEN_ABROAD.search(text[:6000]):
            return None, 'not clearly open to South Africans'
    elif not (SA_WORDS.search(text[:6000]) or host.endswith('.za')):
        return None, 'no South African link'
    years = [int(y) for y in re.findall(r'\b(20[2-3]\d)\b', text)]
    if years and max(years) < today.year:
        return None, 'page only mentions past years'
    closing, future = closing_info(text, today)
    opens = None
    if closing and not future:
        opens = annual_note(text)
        if not opens:
            return None, 'closed, no sign it repeats'
    elif closing is None and ctx.get('needs_signal'):
        opens = annual_note(text)
        if not opens and not re.search(r'\b%d\b|\b%d\b' % (today.year, today.year + 1), title + ' ' + text[:3000]):
            return None, 'undated and no current-year signal'
    zone = title + ' ' + text[:1500]
    fields = [f for f, rx in FIELD_RULES.items() if re.search(rx, zone, re.I)][:4]
    if len(fields) > 3:
        fields = []  # matches too many to be a useful filter
    if not provider:
        provider = (host[4:] if host.startswith('www.') else host)
    kind = ctx.get('kind') or ('scholarship' if re.search(r'scholarship', title, re.I) and not re.search(r'bursar', title, re.I) else 'bursary')
    row = {
        'title': title, 'provider': provider[:200], 'official_url': url, 'kind': kind, 'region': region,
        'closing_date': closing.isoformat() if closing else None, 'opens_note': opens,
        'fields_of_study': fields, 'description': (head.meta or '').strip()[:600] or None,
    }
    row.update(req.extract(text))
    if ctx.get('discovery_url'):
        row['discovery_url'] = ctx['discovery_url']
    return row, None


# ---------- network ----------

def tavily(key, query, depth, plan):
    body = {'query': query, 'search_depth': depth, 'max_results': int(plan.get('max_results', 10)),
            'include_answer': False, 'include_raw_content': False,
            'exclude_domains': sorted(set(plan.get('blocked_domains', [])))[:150]}
    req = Request(SEARCH_URL, method='POST', data=json.dumps(body).encode(),
                  headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json', 'User-Agent': c.UA})
    try:
        with build_opener().open(req, timeout=30) as r:
            return json.loads(r.read(c.MAX_BYTES) or b'{}').get('results', [])
    except HTTPError as e:
        raise c.CheckError('Search HTTP %s (check TAVILY_API_KEY and monthly credits)' % e.code) from None
    except URLError as e:
        raise c.CheckError('Search unreachable (%s)' % c.safe_error(e)) from None


class Store(Rest):
    def rpc_publish(self, row):
        res = self.post('rpc/cr_agent_publish', {'p': row}, 'return=representation')
        return res if isinstance(res, str) else (res[0] if res else '')


def hosts_for(url):
    host = urlsplit(url).hostname or ''
    return [host, host[4:] if host.startswith('www.') else 'www.' + host]


def read_candidate(url, robots_cache, fetch=None, delay=None, sleep=time.sleep):
    fetch = fetch or c.fetch_page
    hosts = hosts_for(url)
    wait = c.allowed_delay(url, hosts, fetch=fetch, cache=robots_cache) if delay is None else delay
    sleep(min(wait, 15))
    return fetch(url, hosts)


# ---------- the run ----------

def collect(plan, today, mode, db, key, log, search=tavily):
    """Candidate list: (url, ctx). Seeds and official pages are trusted; search results must pass host rules."""
    cands, seen = [], set()

    def add(url, ctx):
        try:
            u = c.canonical_url(clean_url(url))
        except (ValueError, TypeError):
            return
        if u in seen:
            return
        if host_blocked(urlsplit(u).hostname, plan.get('blocked_domains', [])):
            return   # social, form and file-sharing links are never a funder's own page
        seen.add(u)
        cands.append((u, ctx))

    def add_finds():
        try:
            found = db.get('bursary_discoveries?select=id,url,title,source_key&tier=eq.official&status=eq.pending_review'
                           '&opportunity_id=is.null&order=first_discovered_at.asc&limit=1000')
        except c.CheckError as e:
            log('Could not read the checker finds: %s' % e)
            found = []
        for r in found:
            add(r['url'], {'region': 'south_africa', 'trusted': True, 'discovery_id': r['id'], 'discovery_url': r['url']})

    for s in plan.get('seeds', []):
        add(s['url'], {'region': s.get('region', 'abroad'), 'kind': s.get('kind'), 'provider': s.get('provider'), 'trusted': True})
    if not key:
        log('TAVILY_API_KEY is not set: skipping web search (seeds and checker finds still run).')
        add_finds()
        return cands
    depth = 'advanced' if mode == 'monthly' else 'basic'
    spent = 0
    for q in queries_for(plan, mode, today):
        try:
            results = search(key, q['q'], depth, plan)
        except c.CheckError as e:
            log('Search failed for "%s": %s' % (q['q'], e))
            break
        spent += 2 if depth == 'advanced' else 1
        for r in results:
            host = urlsplit(r.get('url') or '').hostname or ''
            cls = host_class(host, plan)
            if cls == 'drop':
                continue
            add(r['url'], {'region': q['region'], 'needs_signal': True, 'lead': cls == 'lead'})
    log('Search used about %d credits this run (free plan: 1,000 a month). Web results: %d funder pages, %d aggregator leads.' % (spent, sum(1 for _, x in cands if x.get('needs_signal') and not x.get('lead')), sum(1 for _, x in cands if x.get('lead'))))
    add_finds()
    return cands


def run(db, plan, key, today=None, mode=None, dry_run=False, fetch=None, search=tavily, sleep=time.sleep, log=print):
    today = today or datetime.now(timezone.utc).date()
    mode = mode_for(today, mode or os.environ.get('DISCOVER_MODE'))
    auto = os.environ.get('AUTO_PUBLISH', 'true').lower() != 'false'
    log('Mode: %s. Auto-publish as Potential: %s. Dry run: %s.' % (mode, auto, dry_run))
    cands = collect(plan, today, mode, db, key, log, search=search)
    existing, titles = set(), set()
    try:
        for r in db.get('bursary_opportunities?select=official_url,title&limit=20000'):
            if r.get('official_url'):
                existing.add(key_of(r['official_url']))
            if r.get('title'):
                titles.add(norm_title(r['title']))
    except (c.CheckError, ValueError):
        pass
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=RETRY_AFTER_DAYS)).isoformat()
        tried = {r['discovery_id'] for r in db.get('cr_extraction_log?select=discovery_id,outcome,attempted_at&limit=20000')
                 if r['attempted_at'] > cutoff}
        can_log = True
    except c.CheckError:
        tried, can_log = set(), False
    added, counts, fetched, robots, silent = [], {}, 0, {}, 0
    queued = {key_of(u) for u, _ in cands}
    leads_read = 0
    i = 0
    while i < len(cands):
        url, ctx = cands[i]
        i += 1
        if len(added) >= MAX_NEW or fetched >= MAX_FETCH:
            log('Run limit reached (new %d, pages read %d).' % (len(added), fetched))
            break
        if key_of(url) in existing or ctx.get('discovery_id') in tried:
            silent += 1
            continue
        if urlsplit(url).path.lower().endswith('.pdf'):
            counts['skip'] = counts.get('skip', 0) + 1
            continue
        if ctx.get('lead') and leads_read >= MAX_LEADS:
            continue
        fetched += 1
        outcome = None
        try:
            html, final = read_candidate(url, robots, fetch=fetch, sleep=sleep)
            final = c.canonical_url(final)
            if ctx.get('lead'):
                leads_read += 1
                links = [u for u in outbound_funder_links(html, final, plan) if key_of(u) not in queued and key_of(u) not in existing]
                for u in links:
                    queued.add(key_of(u))
                    cands.insert(i, (u, {'region': ctx.get('region', 'south_africa'), 'needs_signal': True, 'from_lead': True}))
                outcome = 'lead: %d funder links' % len(links)
                log('%-9s %s  (%d funder links)' % ('lead', url[:110], len(links)))
                counts['lead'] = counts.get('lead', 0) + 1
                continue
            elif key_of(final) in existing:
                outcome = 'skip: already listed'
            else:
                row, reason = analyse(html, final, ctx, today)
                if row is None:
                    outcome = 'skip: ' + reason
                elif norm_title(row['title']) in titles:
                    outcome = 'skip: duplicate title'
                elif not auto or dry_run:
                    outcome = 'would add'
                    added.append(row)
                    titles.add(norm_title(row['title']))
                else:
                    res = db.rpc_publish(row)
                    outcome = 'added' if res == 'added' else 'skip: ' + str(res)
                    if res == 'added':
                        added.append(row)
                        titles.add(norm_title(row['title']))
        except c.CheckError as e:
            outcome = 'skip: ' + str(e)[:80]
        except Exception as e:  # one bad page must never stop the whole run
            outcome = 'skip: error (%s)' % type(e).__name__
        counts[outcome.split(':')[0]] = counts.get(outcome.split(':')[0], 0) + 1
        log('%-9s %s%s' % (outcome.split(':')[0], url[:110], '' if not outcome.startswith('skip') else '  (' + outcome[6:] + ')'))
        if can_log and ctx.get('discovery_id') and not dry_run:
            try:
                db.post('cr_extraction_log?on_conflict=discovery_id', {
                    'discovery_id': ctx['discovery_id'], 'outcome': 'discover: ' + outcome[:60], 'n_drafts': 1 if outcome == 'added' else 0,
                    'model': 'rules'}, 'resolution=merge-duplicates,return=minimal')
            except c.CheckError:
                pass
    log('Not re-read: %d already listed or tried recently. PDFs are skipped (they need manual review).' % silent)
    log('Done: %d pages read, %d %s. Outcomes: %s' % (fetched, len(added), 'would be added' if (dry_run or not auto) else 'added as Potential', counts))
    return added


def write_summary(added, dry):
    path = os.environ.get('GITHUB_STEP_SUMMARY')
    if not path:
        return
    with open(path, 'a', encoding='utf-8') as f:
        f.write('### Search agent: %d %s\n\n' % (len(added), 'would be added' if dry else 'added as Potential'))
        for r in added:
            f.write('- **%s** (%s, %s) closes %s: %s\n' % (r['title'], r['provider'], r['region'], r['closing_date'] or 'no date', r['official_url']))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--mode', choices=['daily', 'weekly', 'monthly'])
    args = ap.parse_args()
    plan = json.loads((ROOT / 'search_plan.json').read_text(encoding='utf-8'))
    try:
        db = Store()
    except c.CheckError as e:
        print(str(e))
        return 1
    key = os.environ.get('TAVILY_API_KEY', '').strip()
    added = run(db, plan, key, mode=args.mode, dry_run=args.dry_run)
    write_summary(added, args.dry_run)
    return 0


if __name__ == '__main__':
    sys.exit(main())
