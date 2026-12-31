#!/usr/bin/env python3
"""Daily job watch filter.
Reads <dir>/all.json, writes <dir>/cand.json, and prints a summary. Seen lists,
trackers, watch queues, archives, and application history passed on the command
line are opened read-only and never modified.
Usage: python3 filter_watch.py --dir DIR [--days N] [--include-seen] [--location REGEX] [--seen CSV]
                              [--queue-dir DIR] [--history CSV]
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

# ---- seen list / tracker / queue / application history (read-only) ----
import glob, sys
from urllib.parse import urlsplit, parse_qs

EMPLOYER = {'greenhouse', 'ashby', 'lever', 'workday', 'smartrecruiters', 'eightfold', 'workable', 'oracle', 'amazon',
            'google', 'apple', 'netflix', 'meta', 'icims', 'successfactors', 'phenom', 'bamboohr', 'rippling'}


def warn(path, err):
    print('warning: could not read', path, '-', err, file=sys.stderr)


def load_aliases(path=None):
    """Read the slug-to-company aliases from boards.json next to this script."""
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'boards.json')
    try:
        with open(path) as fh:
            aliases = json.load(fh).get('aliases', {})
    except (OSError, ValueError):
        aliases = {}
    return {squash(k): squash(v) for k, v in aliases.items()}


def squash(value):
    return re.sub(r'[^a-z0-9]+', '', str(value or '').replace('&', ' and ').lower())


ALIASES = load_aliases()


def company_key(company):
    key = squash(company)
    return ALIASES.get(key, key)


def title_key(title):
    return re.sub(r'[^a-z0-9+#]+', ' ', str(title or '').replace('&', ' and ').lower()).strip()


def url_keys(url):
    url = str(url or '').strip()
    if not url.startswith(('http://', 'https://')):
        return set()
    try:
        parts = urlsplit(url)
    except ValueError:
        return set()
    host = parts.netloc.lower()
    if host == 'boards.greenhouse.io':
        host = 'job-boards.greenhouse.io'
    path = parts.path.rstrip('/')
    query = parse_qs(parts.query)
    identity = next((query[k][0] for k in ('gh_jid', 'jobId', 'job_id', 'jk', 'currentJobId') if query.get(k)), '')
    return {(host, path, identity)}


def record_ids(record):
    company = company_key(record.get('company'))
    ids = {str(record.get(f) or '').strip().lower() for f in ('id', 'req id')}
    return {(company, i) for i in ids if company and i}


def pick(row, *names):
    """Return the first non-empty value whose column name matches, ignoring case and spaces."""
    lowered = {re.sub(r'[\s_]+', ' ', str(k or '').strip().lower()): v for k, v in row.items()}
    for name in names:
        value = lowered.get(name)
        if value not in (None, ''):
            return value
    return ''


class History:
    """Postings already recorded in seen lists, trackers, the watch queue, archives, or application history."""

    def __init__(self):
        self.urls, self.ids, self.titles = set(), set(), {}
        self.legacy_urls, self.legacy_ids = set(), set()

    def add(self, company, title, source='', ids=(), urls=()):
        entries = [{'company': company, 'id': i} for i in ids if i]
        for url in urls:
            for match in re.findall(r'https?://[^\s<>"\']+', str(url or '')):
                self.urls.update(url_keys(match))
                entries.append({'company': company, 'url': match})
        for entry in entries:
            self.ids.update(record_ids(entry))
        key = (company_key(company), title_key(title))
        if all(key):
            self.titles.setdefault(key, set()).add(str(source or '').lower())

    def add_csv(self, path, application_history=False):
        try:
            with open(path, errors='replace', newline='') as fh:
                for row in csv.DictReader(fh):
                    for value in row.values():
                        if value and 'http' in value:
                            self.legacy_urls.add(value.strip().rstrip('/').split('?')[0])
                    if not application_history and row.get('id'):
                        self.legacy_ids.add(str(row['id']))
                    source = '' if application_history else pick(row, 'src', 'ats', 'portal/ats', 'ats platform')
                    self.add(pick(row, 'company'),
                             pick(row, 'title', 'role', 'position'),
                             source,
                             [] if application_history else [pick(row, 'id')],
                             [pick(row, 'url'), pick(row, 'posting url'), pick(row, 'apply url'), pick(row, 'link')])
        except FileNotFoundError:
            print('warning: could not read seen file', path, '- missing')
        except OSError as e:
            print('warning: could not read seen file', path, '-', e.strerror)

    def add_queue_dir(self, queue_dir):
        jobs = []
        queue_path = os.path.join(queue_dir, 'watch-queue.json')
        try:
            with open(queue_path) as fh:
                data = json.load(fh)
            jobs.extend(data.get('jobs', []) if isinstance(data, dict) else data)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            warn(queue_path, e)
        for path in sorted(glob.glob(os.path.join(queue_dir, 'archive', '*.jsonl'))):
            try:
                with open(path) as fh:
                    for line in fh:
                        if line.strip():
                            jobs.append(json.loads(line))
            except (OSError, ValueError) as e:
                warn(path, e)
        for job in jobs:
            if not isinstance(job, dict):
                continue
            parts = str(job.get('job_id') or '').split(':', 2)
            ids = [parts[2]] if len(parts) == 3 else []
            source = job.get('ats_platform') or (parts[0] if len(parts) == 3 else '')
            self.add(job.get('company'), job.get('title'), source, ids, [job.get('url')])

    def cross_match(self, company, title, source):
        previous = self.titles.get((company_key(company), title_key(title)))
        if not previous:
            return False
        source = str(source or '').lower()
        for old in previous:
            if not old or old != source:
                if source not in EMPLOYER or old not in EMPLOYER or not old:
                    return True
        return False

    def seen(self, x):
        if str(x.get('id')) in self.legacy_ids:
            return True
        url = (x.get('url') or '').rstrip('/').split('?')[0]
        if url and url in self.legacy_urls:
            return True
        if url_keys(x.get('url')) & self.urls:
            return True
        if record_ids(x) & self.ids:
            return True
        return self.cross_match(x.get('company'), x.get('title'), x.get('src'))


def main(argv=None):
    ap = argparse.ArgumentParser(description='Filter collected postings to leadership and senior engineering candidates.')
    ap.add_argument('--dir', required=True, help='run directory containing all.json; cand.json is written here')
    ap.add_argument('--days', type=int, default=0, help='only keep postings newer than N days (0 = no date cutoff)')
    ap.add_argument('--include-seen', action='store_true', help='keep postings already recorded in a --seen, --queue-dir, or --history input and mark them seen instead of dropping them')
    ap.add_argument('--location', action='append', metavar='REGEX',
                    help='case-insensitive location pattern for your target metro, repeatable '
                         '(example: --location austin --location ", TX\\b"). Without it, only remote and US-wide postings are kept.')
    ap.add_argument('--seen', action='append', metavar='CSV',
                    help='seen-list or tracker CSV to skip already-known postings, repeatable (read-only)')
    ap.add_argument('--queue-dir', action='append', metavar='DIR',
                    help='watch queue directory holding watch-queue.json and archive/*.jsonl, repeatable (read-only)')
    ap.add_argument('--history', action='append', metavar='CSV',
                    help='application history snapshot CSV with Company, Position (or Role), Status, and Posting URL columns, '
                         'repeatable (read-only)')
    a = ap.parse_args(argv)
    local = compile_locations(a.location)
    history = History()
    for path in a.seen or []:
        history.add_csv(path)
    for path in a.history or []:
        history.add_csv(path, application_history=True)
    for queue_dir in a.queue_dir or []:
        history.add_queue_dir(queue_dir)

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
        s = history.seen(x)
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
