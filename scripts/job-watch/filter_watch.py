#!/usr/bin/env python3
"""Daily job watch filter.
Reads <dir>/all.json, writes <dir>/cand.json, and prints a summary. Seen lists and
trackers passed with --seen are opened read-only and never modified.
Usage: python3 filter_watch.py --dir DIR [--days N] [--include-seen] [--location REGEX] [--seen CSV]
"""
import json, re, csv, argparse, os, datetime

# ---- title rules ----
LEADER = re.compile(r'\b(director|vp|vice president|head of)\b', re.I)
ENG_DOMAIN = re.compile(r'(engineer|software|\bai\b|\bml\b|machine learning|platform|developer|development|infrastructure|architecture|architect|technolog|\bdata\b|cloud|devops|\bsre\b|reliability|productivity|devex|agentic|transformation|sdlc|delivery|technical|\bdigital\b|\bit\b|systems)', re.I)
TOP_IC = re.compile(r'\b(distinguished|fellow)\b', re.I)
PRINCIPAL = re.compile(r'\bprincipal\b', re.I)
STRATEGY = re.compile(r'(architect|strategy|strateg|ai\b|\bai\b|agentic|platform|developer (experience|productivity)|devex|transformation|software factory|context|enablement)', re.I)
NON_ENG = re.compile(r'(corporate development|business development|organizational development|\bsales\b|account|marketing|revenue|\bgtm\b|go-to-market|partner(ship)?s?\b|business development|customer|client|solutions? (engineer|architect|consult)|presales|pre-sales|finance|financial|accounting|tax|legal|counsel|compliance|people|human resources|\bhr\b|talent|recruit|communications|\bbrand\b|design(?! systems)|creative|content|clinical|medical|nurse|nursing|pharm|supply|procurement|manufactur|facilities|real estate|construction|operations|\bproduct\b(?! engineering| development engineering)|program|project|audit|risk|treasury|investment|underwrit|actuar|merchandis|store|restaurant|quality assurance director|industrial engineering|supplier|packaging|site director|plant)', re.I)
IC_EXCLUDE = re.compile(r'(forward[- ]deployed|\bfde\b|deployment strategist|\bintern\b|solutions? engineer|sales engineer|support engineer)', re.I)

def classify(title):
    t = title or ''
    if IC_EXCLUDE.search(t): return None
    if LEADER.search(t):
        if NON_ENG.search(t): return None
        if re.search(r'\bsecurity\b', t, re.I) and not re.search(r'(software|engineering|platform|developer)', t, re.I): return None
        if not ENG_DOMAIN.search(t): return None
        return 'leadership'
    if TOP_IC.search(t):
        if NON_ENG.search(t): return None
        return 'distinguished'
    if PRINCIPAL.search(t) and STRATEGY.search(t):
        if NON_ENG.search(t): return None
        return 'principal-strategy'
    return None

NONUS = re.compile(r'(canada|\buk\b|united kingdom|london|ireland|india|germany|emea|apac|europe|australia|japan|brazil|mexico|singapore|israel|netherlands|poland|spain|france|toronto|vancouver|dublin|bangalore|bengaluru|hyderabad|portugal|lisbon|argentina|colombia|costa rica|philippines|korea|china|taiwan|sweden|denmark|switzerland|zurich|amsterdam|berlin|paris|munich|tel aviv|sydney|melbourne|ontario|quebec|montreal|romania|czech|prague|serbia|ukraine|chile|uruguay|south africa|kenya|nigeria|egypt|uae|dubai|saudi|warsaw|krakow|madrid|barcelona|milan|italy|malaysia|pune|chennai|noida|gurgaon|mumbai|delhi)', re.I)
def compile_locations(patterns):
    """Compile --location patterns (case-insensitive). Returns None when no local filter is set."""
    pats = [p for p in (patterns or []) if p.strip()]
    return re.compile('|'.join('(?:' + p + ')' for p in pats), re.I) if pats else None

def locok(x, local=None):
    l = (x.get('location') or '') + ' ' + (x.get('workplace') or '')
    if local is not None and local.search(l): return 'local'
    if re.search(r'remote', l, re.I) and (re.search(r'(US|USA|United States|U\.S\.|North America|Americas)', l) or not NONUS.search(l)): return 'remote'
    if re.fullmatch(r'\s*(united states|us|usa|u\.s\.|north america)?\s*(\| ?)?\s*(remote|hybrid)?\s*', l.strip(), re.I) and l.strip(): return 'us?'
    if re.search(r'^(united states|usa|us)\b', l.strip(), re.I) and not NONUS.search(l): return 'us?'
    return ''

# ---- seen list / tracker (read-only) ----
def load_seen(paths):
    """Read seen-list or tracker CSVs read-only. Any cell holding a URL and any 'id' column count as seen."""
    excl_urls, excl_ids = set(), set()
    for f in paths or []:
        try:
            with open(f, errors='replace', newline='') as fh:
                for r in csv.DictReader(fh):
                    for v in r.values():
                        if v and 'http' in v: excl_urls.add(v.strip().rstrip('/').split('?')[0])
                    if r.get('id'): excl_ids.add(str(r['id']))
        except OSError as e:
            print('warning: could not read seen file', f, '-', e.strerror)
    return excl_urls, excl_ids

def seen(x, excl_urls, excl_ids):
    if str(x.get('id')) in excl_ids: return True
    u = (x.get('url') or '').rstrip('/').split('?')[0]
    return bool(u) and u in excl_urls

def main(argv=None):
    ap = argparse.ArgumentParser(description='Filter collected postings to leadership and senior engineering candidates.')
    ap.add_argument('--dir', required=True, help='run directory containing all.json; cand.json is written here')
    ap.add_argument('--days', type=int, default=0, help='only keep postings newer than N days (0 = no date cutoff)')
    ap.add_argument('--include-seen', action='store_true', help='keep postings found in a --seen file and mark them instead of dropping them')
    ap.add_argument('--location', action='append', metavar='REGEX',
                    help='case-insensitive location pattern for your target metro, repeatable '
                         '(example: --location austin --location ", TX\\b"). Without it, only remote and US-wide postings are kept.')
    ap.add_argument('--seen', action='append', metavar='CSV',
                    help='seen-list or tracker CSV to skip already-known postings, repeatable (read-only)')
    a = ap.parse_args(argv)
    local = compile_locations(a.location)
    excl_urls, excl_ids = load_seen(a.seen)

    with open(os.path.join(a.dir, 'all.json')) as fh:
        rows = json.load(fh)

    today = datetime.datetime.now()
    def pdate(p):
        if p is None: return None
        if isinstance(p, (int, float)) or (isinstance(p, str) and p.isdigit()):
            v = float(p); v = v / 1000 if v > 1e11 else v
            try: return datetime.datetime.fromtimestamp(v)
            except Exception: return None
        s = str(p)
        m = re.match(r'(\d{4}-\d{2}-\d{2})', s)
        if m: return datetime.datetime.fromisoformat(m.group(1))
        m = re.search(r'(\d+)\+?\s*(Day|Hour|Minute|Week|Month)', s, re.I)
        if m:
            n = int(m.group(1)); u = m.group(2).lower()
            return today - datetime.timedelta(days=n * {'hour': 0, 'minute': 0, 'day': 1, 'week': 7, 'month': 30}[u])
        if re.search(r'yesterday', s, re.I): return today - datetime.timedelta(days=1)
        if re.search(r'today|hour|minute', s, re.I): return today
        if '30+' in s: return today - datetime.timedelta(days=31)
        for fmt in ('%B %d, %Y', '%b %d, %Y'):
            try: return datetime.datetime.strptime(s, fmt)
            except Exception: pass
        return None

    EMPLOYER = {'greenhouse', 'ashby', 'lever', 'workday', 'smartrecruiters', 'eightfold', 'workable', 'oracle', 'amazon',
                'google', 'apple', 'netflix', 'meta', 'icims', 'successfactors', 'phenom', 'bamboohr', 'rippling'}
    norm = lambda s: re.sub(r'[^a-z0-9]+', ' ', (s or '').lower()).strip()
    uniq, keys = [], set()
    for x in rows:
        k = (x['src'], x['company'], str(x.get('id')))
        if k in keys: continue
        keys.add(k); uniq.append(x)

    cands, dropped_dup = [], 0
    for x in uniq:
        tier = classify(x.get('title'))
        if not tier: continue
        lo = locok(x, local)
        if not lo: continue
        d = pdate(x.get('posted'))
        if a.days and d and d < today - datetime.timedelta(days=a.days): continue
        s = seen(x, excl_urls, excl_ids)
        if s and not a.include_seen: continue
        x = dict(x); x['tier'] = tier; x['loctype'] = lo; x['posted_date'] = d.date().isoformat() if d else '?'
        x['seen'] = s
        cands.append(x)

    # cross-source dedupe: aggregator rows (builtin) that duplicate an employer-board row by normalized title
    emp_titles = {norm(x['title']) for x in cands if x['src'] in EMPLOYER}
    final = []
    for x in cands:
        if x['src'] not in EMPLOYER and norm(x['title']) in emp_titles:
            dropped_dup += 1; continue
        final.append(x)
    agg_seen = set(); dedup2 = []
    for x in final:
        if x['src'] not in EMPLOYER:
            k = (norm(x['company']), norm(x['title']))
            if k in agg_seen: dropped_dup += 1; continue
            agg_seen.add(k)
        dedup2.append(x)
    order = {'leadership': 0, 'distinguished': 1, 'principal-strategy': 2}
    dedup2.sort(key=lambda x: (order[x['tier']], x['posted_date'] == '?', x['posted_date']), reverse=False)
    with open(os.path.join(a.dir, 'cand.json'), 'w') as fh:
        json.dump(dedup2, fh, indent=1, default=str)
    from collections import Counter
    print('rows', len(rows), 'unique', len(uniq), 'candidates', len(dedup2), 'aggregator dups dropped', dropped_dup)
    print('by tier', dict(Counter(x['tier'] for x in dedup2)))
    print('by source', dict(Counter(x['src'] for x in dedup2)))
    for x in dedup2:
        print(x['posted_date'], '|', x['tier'], '|', x['src'], '|', x['company'], '|', x['title'], '|', (x.get('location') or '')[:45], '|', x['loctype'], '|', x.get('url'))

if __name__ == '__main__':
    main()
