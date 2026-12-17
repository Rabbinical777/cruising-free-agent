#!/usr/bin/env python3
"""Weekly digest and deadline reminder emails for Elite members. Costs nothing (Brevo free plan: 300 emails/day).

Sends nothing unless BREVO_API_KEY and BREVO_SENDER_EMAIL are set as GitHub secrets.
  * Reminders (every run): saved listings with reminders on that close within 7 days.
  * Digest (Mondays, or DIGEST_FORCE=1): new listings from the last 7 days, matched to the member's interests when possible.
Each member gets at most one of each kind per day (cr_email_log).
"""
import argparse
import html
import json
import os
import sys
from datetime import date, datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import checker as c

BREVO = 'https://api.brevo.com/v3/smtp/email'
APP_NAME = 'The Bursary App'


def first_name(full):
    return (full or '').strip().split(' ')[0] or 'there'


def days_left(deadline, today):
    return (date.fromisoformat(deadline) - today).days


def pick_items(items, interests):
    """Interests-matched items first, then the rest; at most 8. Matching is on the title (fields are not in the digest rows)."""
    words = [w.lower() for i in (interests or []) for w in i.replace('/', ' ').split() if len(w) > 3]
    def score(it):
        t = (it.get('title') or '').lower()
        return -sum(1 for w in words if w in t)
    return sorted(items, key=score)[:8]


def digest_email(name, items, today):
    rows = ''.join(
        '<li><a href="%s">%s</a>%s</li>' % (
            html.escape(i.get('official_url') or '#', quote=True), html.escape(i['title']),
            (' (closes %s)' % i['deadline']) if i.get('deadline') else '')
        for i in items)
    body = ('<p>Hi %s,</p><p>New on %s this week:</p><ul>%s</ul>'
            '<p>Always apply on the funder\'s own site, and never pay to apply.</p>'
            '<p>You get this because Weekly digest is on in your Profile.</p>') % (html.escape(name), APP_NAME, rows)
    return '%s: %d new this week' % (APP_NAME, len(items)), body


def reminder_email(name, rows, today):
    lines = ''.join(
        '<li><a href="%s">%s</a> closes in %d day%s (%s)</li>' % (
            html.escape(r.get('official_url') or '#', quote=True), html.escape(r['title']),
            days_left(r['deadline'], today), '' if days_left(r['deadline'], today) == 1 else 's', r['deadline'])
        for r in rows)
    body = ('<p>Hi %s,</p><p>Closing soon:</p><ul>%s</ul>'
            '<p>You get this because reminders are on for these saved listings.</p>') % (html.escape(name), lines)
    return '%s: %d closing this week' % (APP_NAME, len(rows)), body


def send_brevo(api_key, sender, to_email, to_name, subject, body):
    payload = {'sender': {'name': APP_NAME, 'email': sender}, 'to': [{'email': to_email, 'name': to_name}],
               'subject': subject, 'htmlContent': '<html><body>' + body + '</body></html>'}
    req = Request(BREVO, method='POST', data=json.dumps(payload).encode(),
                  headers={'api-key': api_key, 'content-type': 'application/json', 'accept': 'application/json'})
    with urlopen(req, timeout=20) as r:
        return r.status


def run(db, api_key, sender, today=None, force_digest=False, dry_run=False, send=send_brevo, log=print):
    today = today or datetime.now(timezone.utc).date()
    sent = 0
    # Reminders: one email per member listing everything closing within 7 days.
    by_user = {}
    for r in db.rpc('cr_reminder_items'):
        by_user.setdefault(r['user_id'], []).append(r)
    for uid, rows in by_user.items():
        rows.sort(key=lambda r: r['deadline'])
        subject, body = reminder_email(first_name(rows[0].get('full_name')), rows, today)
        sent += deliver(db, uid, 'reminder', rows[0]['email'], rows[0].get('full_name') or '', subject, body,
                        api_key, sender, dry_run, send, log)
    if force_digest or today.weekday() == 0:
        new = db.post('rpc/cr_digest_new_items', {'since_days': 7}, 'return=representation')
        if new:
            for u in db.rpc('cr_digest_recipients'):
                subject, body = digest_email(first_name(u.get('full_name')), pick_items(new, u.get('interests')), today)
                sent += deliver(db, u['user_id'], 'digest', u['email'], u.get('full_name') or '', subject, body,
                                api_key, sender, dry_run, send, log)
        else:
            log('No new listings this week; no digest sent.')
    log('Emails %s: %d' % ('that would be sent' if dry_run else 'sent', sent))
    return sent


def deliver(db, uid, kind, email, name, subject, body, api_key, sender, dry_run, send, log):
    if dry_run:
        log('Would send %s to one member' % kind)
        return 1
    if not db.post('rpc/cr_log_email', {'p_user': uid, 'p_kind': kind}, 'return=representation')[0:1] == [True]:
        return 0  # already sent today
    try:
        send(api_key, sender, email, name, subject, body)
        return 1
    except (HTTPError, URLError, OSError) as e:
        log('Could not send one %s email (%s)' % (kind, type(e).__name__))
        return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    key, sender = os.environ.get('BREVO_API_KEY', ''), os.environ.get('BREVO_SENDER_EMAIL', '')
    if not key or not sender:
        print('Emails are switched off: add BREVO_API_KEY and BREVO_SENDER_EMAIL in GitHub secrets to turn them on.')
        return 0
    try:
        run(c.Database(), key, sender, force_digest=bool(os.environ.get('DIGEST_FORCE')), dry_run=args.dry_run)
    except c.CheckError as e:
        print('Email step stopped: %s' % e)
        return 0  # never fail the whole daily run over email
    return 0


if __name__ == '__main__':
    sys.exit(main())
