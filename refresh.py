#!/usr/bin/env python3
"""Weekly upkeep for Potential listings. Costs nothing.

For each Potential listing (oldest check first) it reads the funder's page again and:
  * fills a missing closing date, or moves an expired one to the new date the page shows
  * adds the page's own "opens every year" sentence to a closed listing
  * counts weeks the page is 'not found' (404/410); three in a row removes the listing
Verified listings (the ones you published by hand) are never touched. Same safety rules as discover.py.
"""
import argparse
import os
import sys
from datetime import date, datetime, timezone
from urllib.error import HTTPError

import checker as c
import discover as d
import requirements as req
from extract import Rest

MAX_ITEMS = int(os.environ.get('REFRESH_MAX', '150'))


def page_text(html):
    parser = c.PageText()
    parser.feed(html)
    lines = [' '.join(x.split()) for x in ''.join(parser.parts).splitlines()]
    return '\n'.join(x for x in lines if x)


def decide(item, text, today):
    """What to change for one listing, given its page text. Returns a dict (possibly empty)."""
    change = {}
    closing, future = d.closing_info(text, today)
    current = date.fromisoformat(item['deadline']) if item.get('deadline') else None
    if future and (current is None or current < today):
        change['deadline'] = closing.isoformat()
    if not item.get('opens_note') and (current is None or current < today) and 'deadline' not in change:
        note = d.annual_note(text)
        if note:
            change['opens_note'] = note
    # Requirements the page states clearly. Only fills what is still empty, so a hand-entered value is never replaced.
    for key, value in req.extract(text).items():
        if not item.get(key):
            change[key] = value
    return change


def run(db, today=None, dry_run=False, fetch=None, sleep=None, log=print):
    import time
    sleep = sleep or time.sleep
    today = today or datetime.now(timezone.utc).date()
    try:
        items = db.get('cr_verified_items?select=item_id,title,official_url,deadline,opens_note,min_aps,provinces,grades&confidence=eq.potential'
                       '&official_url=not.is.null&order=checked_at.asc.nullsfirst&limit=%d' % MAX_ITEMS)
    except c.CheckError as e:
        log('Could not read listings (has 15-agent-maintenance.sql been run?): %s' % e)
        return {}
    robots, counts, changed = {}, {}, []
    for it in items:
        outcome, payload = 'unchanged', {'item_id': it['item_id']}
        try:
            url = c.canonical_url(it['official_url'])
            html, _ = d.read_candidate(url, robots, fetch=fetch, sleep=sleep)
            change = decide(it, page_text(html), today)
            payload.update(change)
            if change:
                outcome = 'updated ' + ', '.join(sorted(change))
        except HTTPError as e:
            if e.code in (404, 410):
                payload['dead'] = True
                outcome = 'not found (%d)' % e.code
            else:
                outcome = 'skipped: HTTP %d' % e.code
        except c.CheckError as e:
            outcome = 'skipped: ' + str(e)[:60]
        except Exception as e:  # one bad page must never stop the run
            outcome = 'skipped: error (%s)' % type(e).__name__
        if not dry_run:
            try:
                res = db.post('rpc/cr_agent_update_item', {'p': payload}, 'return=representation')
                if res == 'removed':
                    outcome = 'REMOVED after 3 weeks not found'
            except c.CheckError as e:
                outcome = 'skipped: save failed (%s)' % str(e)[:50]
        key = outcome.split(' ')[0]
        counts[key] = counts.get(key, 0) + 1
        if outcome != 'unchanged':
            changed.append((it['title'], outcome, it['official_url']))
        log('%-26s %s' % (outcome[:26], it['official_url'][:100]))
    log('Checked %d listings. %s' % (len(items), counts))
    return {'counts': counts, 'changed': changed}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    try:
        db = Rest()
    except c.CheckError as e:
        print(str(e))
        return 1
    if datetime.now(timezone.utc).weekday() != 0 and not os.environ.get('REFRESH_FORCE') and not args.dry_run:
        print('Listing upkeep runs on Mondays (or when started by hand). Nothing to do today.')
        return 0
    result = run(db, dry_run=args.dry_run)
    path = os.environ.get('GITHUB_STEP_SUMMARY')
    if path and result:
        with open(path, 'a', encoding='utf-8') as f:
            f.write('### Listing upkeep: %s\n\n' % result['counts'])
            for title, outcome, url in result['changed']:
                f.write('- **%s**: %s (%s)\n' % (title, outcome, url))
    return 0


if __name__ == '__main__':
    sys.exit(main())
