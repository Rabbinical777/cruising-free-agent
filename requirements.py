"""Reads the requirements a funder's page states in plain words: minimum APS, province, school stage.

Rules, because a wrong requirement misleads a student:
  * Only what the page clearly says. If it is unclear or the page lists several different values, return nothing.
  * Nothing here ever hides a listing. The app shows these as a checklist; the student always sees the funder's page.
Costs nothing: plain text rules, no paid services.
"""
import re

PROVINCES = {
    'Eastern Cape': r'Eastern\s+Cape',
    'Free State': r'Free\s+State',
    'Gauteng': r'Gauteng',
    'KwaZulu-Natal': r'Kwa-?Zulu[\s-]*Natal|KZN',
    'Limpopo': r'Limpopo',
    'Mpumalanga': r'Mpumalanga',
    'Northern Cape': r'Northern\s+Cape',
    'North West': r'North[\s-]*West',
    'Western Cape': r'Western\s+Cape',
}
_PROV_ANY = '|'.join('(?:%s)' % rx for rx in PROVINCES.values())

# "minimum APS of 28", "APS: 30", "an APS score of at least 32", "at least 28 APS points"
_APS_BEFORE = re.compile(
    r'\b(?:APS|admission\s+point\s+score)\b[^0-9\n]{0,40}?\b(\d{2})\b(?!\s*(?:%|percent|/|\d))', re.I)
_APS_AFTER = re.compile(r'\b(\d{2})\s*\+?\s*(?:APS|admission\s+points?)\b', re.I)

# A residence cue right before the province: "residents of Limpopo", "living in the Eastern Cape and Free State"
_PROV_CUE = re.compile(
    r'(?:resid\w*|domicil\w*|\blive[sd]?\b|\bliving\b|\bborn\b|\bmust\s+be\s+from|\bapplicants?\s+from|\blearners?\s+from|\bstudents?\s+from)'
    r'\s+(?:of\s+|in\s+|at\s+|within\s+)?(?:the\s+)?(?:province\s+of\s+)?'
    r'((?:%s)(?:\s*(?:,|and|or|&)\s*(?:the\s+)?(?:%s)){0,2})' % (_PROV_ANY, _PROV_ANY), re.I)
_ALL_PROVINCES = re.compile(r'all\s+(?:nine\s+)?provinces|any\s+province|nationwide|across\s+south\s+africa', re.I)

_GRADE12 = re.compile(r'\b(?:grade\s*12\s+(?:learners?|students?|pupils?)|matriculants?|matric\s+learners?|learners?\s+in\s+grade\s*12)\b', re.I)
_NOT_ONLY_SCHOOL = re.compile(r'undergraduate|postgraduate|honours|master|doctora|\bphd\b|currently\s+(?:registered|studying|enrolled)|already\s+(?:registered|studying)|first[\s-]*year|returning\s+students?', re.I)


def min_aps(text):
    """The single minimum APS the page states, or None when absent or when the page gives several different ones."""
    t = text[:30000]
    found = {int(m.group(1)) for m in _APS_BEFORE.finditer(t)} | {int(m.group(1)) for m in _APS_AFTER.finditer(t)}
    found = {n for n in found if 18 <= n <= 50}
    return found.pop() if len(found) == 1 else None


def provinces(text):
    """Provinces the page limits applicants to (1 to 3), or [] when it does not say or says all of South Africa."""
    t = text[:30000]
    if _ALL_PROVINCES.search(t):
        return []
    found = []
    for m in _PROV_CUE.finditer(t):
        for name, rx in PROVINCES.items():
            if re.search(rx, m.group(1), re.I) and name not in found:
                found.append(name)
    return found if 1 <= len(found) <= 3 else []


def grades(text):
    """['Grade 12', 'Matric completed'] when the page is clearly for school-leavers only, else []."""
    t = text[:6000]
    if _GRADE12.search(t) and not _NOT_ONLY_SCHOOL.search(t):
        return ['Grade 12', 'Matric completed']
    return []


def extract(text):
    """Only keys that were found. Empty dict when the page says nothing clear."""
    out = {}
    a = min_aps(text)
    if a is not None:
        out['min_aps'] = a
    p = provinces(text)
    if p:
        out['provinces'] = p
    g = grades(text)
    if g:
        out['grades'] = g
    return out
