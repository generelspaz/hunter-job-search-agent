#!/usr/bin/env python3
"""Daily job watch collector.
Reads boards.json, fetches every configured source, and writes all.json, stat.json,
and collect_summary.json into --out. Read-only against every job source: it never
writes to a seen list or an application tracker.
Usage:
  python3 collect_watch.py --out DIR            # full run
  python3 collect_watch.py --out DIR --smoke    # small sample of each source, fast
  python3 collect_watch.py --out DIR --amazon-location "Austin, Texas, United States"
"""
import json, re, html, time, random, subprocess, argparse, os, sys, urllib.parse as up
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
STAT = {}      # key -> last http code
NOTES = []     # human-readable warnings (429s, blocked sources, ...)

def curl(u, data=None, timeout=40, accept='application/json'):
    cmd = ['curl', '-s', '-m', str(timeout), '-A', UA, '-H', 'Accept-Language: en-US,en;q=0.9',
           '-H', 'Accept: ' + accept, '-w', '\n%{http_code}']
    if data is not None:
        cmd += ['-H', 'Content-Type: application/json', '-d', json.dumps(data)]
    try:
        r = subprocess.run(cmd + [u], capture_output=True, text=True, errors='replace', timeout=timeout + 10)
    except Exception as e:
        return '000', ''
    body, _, code = r.stdout.rpartition('\n')
    return code or '000', body

def get_json(u, data=None, retries=1):
    for a in range(retries + 1):
        code, body = curl(u, data)
        if code in ('429', '500', '502', '503', '000') and a < retries:
            time.sleep(2 + random.random() * 2); continue
        break
    if code != '200':
        return code, None
    try:
        return code, json.loads(body)
    except Exception:
        return 'badjson', None

# ---------------- existing ATS ----------------
def gh(c):
    code, d = get_json(f'https://boards-api.greenhouse.io/v1/boards/{c}/jobs?content=true'); STAT['gh:' + c] = code
    if not d: return []
    return [dict(src='greenhouse', company=c, id=str(j['id']), title=j.get('title', ''), location=(j.get('location') or {}).get('name', ''),
                 url=j.get('absolute_url'), posted=j.get('first_published') or j.get('updated_at'), desc=html.unescape(j.get('content', '') or '')) for j in d.get('jobs', [])]

def ash(c):
    code, d = get_json(f'https://api.ashbyhq.com/posting-api/job-board/{c}?includeCompensation=true'); STAT['ash:' + c] = code
    if not d: return []
    out = []
    for j in d.get('jobs', []):
        locs = [j.get('location', '')] + [x.get('location', '') for x in j.get('secondaryLocations') or []]
        out.append(dict(src='ashby', company=c, id=j['id'], title=j.get('title', ''), location=' | '.join(l for l in locs if l) + (' [remote]' if j.get('isRemote') else ''),
                        url=j.get('jobUrl'), posted=j.get('publishedAt'), workplace=j.get('workplaceType'),
                        comp=(j.get('compensation') or {}).get('compensationTierSummary'), desc=j.get('descriptionPlain', '') or ''))
    return out

def lev(c):
    code, d = get_json(f'https://api.lever.co/v0/postings/{c}?mode=json'); STAT['lev:' + c] = code
    if not isinstance(d, list): return []
    out = []
    for j in d:
        cat = j.get('categories', {}) or {}
        out.append(dict(src='lever', company=c, id=j['id'], title=j.get('text', ''), location=' | '.join(cat.get('allLocations') or [cat.get('location', '') or '']),
                        url=j.get('hostedUrl'), posted=j.get('createdAt'), workplace=j.get('workplaceType'), desc=(j.get('descriptionPlain', '') or '')))
    return out

# ---------------- Workday with pacing + 429 handling ----------------
class Workday:
    def __init__(self, queries, smoke=False):
        self.q = queries[:2] if smoke else queries
        self.max_off = 20 if smoke else 100
        self.blocked = set()
    def post(self, t, payload):
        ten, n, site = t
        url = f'https://{ten}.wd{n}.myworkdayjobs.com/wday/cxs/{ten}/{site}/jobs'
        for a in range(3):
            time.sleep(1.2 + random.random() * 1.0)          # gentle pacing + jitter
            code, body = curl(url, payload, timeout=40)
            if code != '429':
                break
            time.sleep(6 * (a + 1) + random.random() * 2)    # backoff
        return code, body
    def tenant(self, t):
        ten, n, site = t; out = []; fails = 0
        for q in self.q:
            if ten in self.blocked: break
            for off in range(0, self.max_off, 20):
                code, body = self.post(t, {"appliedFacets": {}, "limit": 20, "offset": off, "searchText": q})
                STAT[f'wd:{ten}:{q}:{off}'] = code
                if code == '429':
                    fails += 1
                    if fails >= 2:
                        self.blocked.add(ten); NOTES.append(f'workday {ten}: rate-limited (429) after retries; skipped remaining queries')
                    break
                if code != '200':
                    NOTES.append(f'workday {ten}: HTTP {code} on "{q}"'); break
                try: js = json.loads(body).get('jobPostings', [])
                except Exception: break
                for j in js:
                    out.append(dict(src='workday', company=ten, id=j.get('externalPath'), title=j.get('title', ''), location=j.get('locationsText', '') or '',
                                    url=f"https://{ten}.wd{n}.myworkdayjobs.com/en-US/{site}{j.get('externalPath')}", posted=j.get('postedOn'), desc=''))
                if len(js) < 20: break
        return out

# ---------------- amazon (existing) ----------------
def amazon(locations, smoke=False):
    out = []
    if not locations:
        NOTES.append('amazon: no locations configured; skipped')
        return out
    qs = ['director software development', 'director engineering'] if smoke else ['principal engineer', 'distinguished engineer', 'director software development', 'director engineering', 'developer productivity', 'agentic', 'head of']
    for q in qs:
        for loc in locations:
            code, d = get_json('https://www.amazon.jobs/en/search.json?' + up.urlencode({'base_query': q, 'loc_query': loc, 'result_limit': 100, 'offset': 0, 'sort': 'recent'}))
            STAT[f'amz:{q}:{loc}'] = code
            if not d: continue
            for j in d.get('jobs', []):
                out.append(dict(src='amazon', company=j.get('company_name') or 'Amazon', id=str(j.get('id_icims')), title=j.get('title', ''),
                                location=j.get('normalized_location') or j.get('location') or '', url='https://www.amazon.jobs' + (j.get('job_path') or ''),
                                posted=j.get('posted_date'), desc=(j.get('description', '') or '')))
            time.sleep(1)
    return out

# ---------------- NEW: SmartRecruiters ----------------
def smartrecruiters(c, smoke=False):
    out = []; off = 0; limit = 100
    while True:
        code, d = get_json(f'https://api.smartrecruiters.com/v1/companies/{c}/postings?limit={limit}&offset={off}&country=us')
        STAT['sr:' + c] = code
        if not d: break
        for j in d.get('content', []):
            loc = j.get('location') or {}
            l = loc.get('fullLocation') or ', '.join(x for x in [loc.get('city'), loc.get('region'), loc.get('country')] if x)
            if loc.get('remote'): l += ' [remote]'
            if loc.get('hybrid'): l += ' [hybrid]'
            out.append(dict(src='smartrecruiters', company=c, id=str(j.get('id')), title=j.get('name', ''), location=l,
                            url=f"https://jobs.smartrecruiters.com/{c}/{j.get('id')}", posted=j.get('releasedDate'), desc=''))
        off += limit
        if smoke or off >= (d.get('totalFound') or 0) or off >= 1000: break
        time.sleep(0.4)
    if code == '200' and d is not None and not d.get('totalFound'):
        NOTES.append(f'smartrecruiters {c}: 200 but 0 US postings (check slug)')
    return out

# ---------------- NEW: Eightfold (pcsx search API) ----------------
def eightfold(t, queries, smoke=False):
    ten, dom = t; out = []
    for q in (queries[:1] if smoke else queries):
        for start in ([0] if smoke else [0, 10, 20, 30]):
            time.sleep(1.0 + random.random())
            code, d = get_json(f'https://{ten}.eightfold.ai/api/pcsx/search?' + up.urlencode({'domain': dom, 'query': q, 'start': start, 'location': 'United States'}), retries=2)
            STAT[f'ef:{ten}:{q}:{start}'] = code
            if code == '429':
                NOTES.append(f'eightfold {ten}: rate-limited (429); skipped rest'); return out
            if not d: break
            ps = (d.get('data') or {}).get('positions', [])
            for p in ps:
                locs = p.get('standardizedLocations') or p.get('locations') or []
                l = ' | '.join(locs) + (f" [{p.get('workLocationOption')}]" if p.get('workLocationOption') else '')
                out.append(dict(src='eightfold', company=ten, id=str(p.get('id')), title=p.get('name', ''), location=l,
                                url=f"https://{ten}.eightfold.ai" + (p.get('positionUrl') or ''), posted=p.get('postedTs'), desc=''))
            if len(ps) < 10: break
    return out

# ---------------- NEW (relocations): Workable + Oracle ----------------
def workable(c):
    code, d = get_json(f'https://apply.workable.com/api/v1/widget/accounts/{c}'); STAT['workable:' + c] = code
    if not d: return []
    out = []
    for j in d.get('jobs', []):
        l = ', '.join(x for x in [j.get('city'), j.get('state'), j.get('country')] if x) + (' [remote]' if j.get('telecommuting') else '')
        out.append(dict(src='workable', company=c, id=j.get('shortcode'), title=j.get('title', ''), location=l, url=j.get('url'), posted=j.get('published_on') or j.get('created_at'), desc=''))
    return out

def oracle(t):
    name, host, site = t
    u = f'https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber={site},limit=200,sortBy=POSTING_DATES_DESC'
    code, d = get_json(u); STAT['oracle:' + name] = code
    if not d: return []
    out = []
    for it in d.get('items', []):
        for r in it.get('requisitionList', []):
            out.append(dict(src='oracle', company=name, id=str(r.get('Id')), title=r.get('Title', ''), location=(r.get('PrimaryLocation') or '') + (' [remote]' if r.get('WorkplaceTypeCode') == 'ORA_REMOTE' else ''),
                            url=f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{r.get('Id')}", posted=r.get('PostedDate'), desc=r.get('ShortDescriptionStr') or ''))
    return out

# ---------------- NEW: Built In ----------------
def builtin(cfg, smoke=False):
    out = []
    bases = cfg['bases']; queries = cfg['queries'][:1] if smoke else cfg['queries']; pages = 1 if smoke else cfg.get('pages', 2)
    for base in bases:
        for q in queries:
            for pg in range(1, pages + 1):
                u = base + '?' + up.urlencode({'search': q, 'page': pg})
                time.sleep(1.0 + random.random())
                code, body = curl(u, accept='text/html')
                STAT[f'builtin:{base.split("/")[2]}:{q}:{pg}'] = code
                if code != '200':
                    NOTES.append(f'builtin {u}: HTTP {code}'); break
                cards = body.split('<div id="job-card-')[1:]
                for c in cards:
                    m_id = re.match(r'(\d+)', c)
                    m_t = re.search(r'data-id="job-card-title"[^>]*data-alias="([^"]+)"[^>]*>([^<]+)<', c)
                    if not (m_id and m_t): continue
                    m_co = re.search(r'data-id="company-title"[^>]*>\s*<span>([^<]+)</span>', c)
                    ago = re.search(r'fa-clock[^>]*></i>([^<]+)<', c)
                    attrs = re.findall(r'<span class="font-barlow text-gray-04">([^<]*)</span>', c)
                    wp = next((a for a in attrs if a.strip() in ('Hybrid', 'Remote', 'In-Office', 'On-site')), '')
                    loc = next((a for a in attrs if re.search(r', [A-Z]{2}|USA|United States|Remote', a) and a.strip() not in ('Remote',)), '')
                    sal = next((a for a in attrs if 'Annually' in a or 'Hourly' in a), None)
                    host = 'https://builtin.com'
                    out.append(dict(src='builtin', company=html.unescape(m_co.group(1)).strip() if m_co else '', id=m_id.group(1), title=html.unescape(m_t.group(2)).strip(),
                                    location=(html.unescape(loc) + (f' [{wp}]' if wp else '')).strip(), url=host + m_t.group(1), posted=(ago.group(1).strip() if ago else None),
                                    comp=sal, desc=''))
                if len(cards) < 25: break
    return out

# ---------------- shared helpers for the multi-ATS collectors ----------------
def curl_ex(u, data=None, timeout=40, accept='text/html', headers=None, cookie_jar=None, save_cookies=None, form=False):
    """Like curl(), but allows extra headers, cookie jars, redirects (-L) and form-encoded POST bodies.
    data: dict -> JSON body (unless form=True, then application/x-www-form-urlencoded)."""
    cmd = ['curl', '-s', '-L', '-m', str(timeout), '-A', UA, '-H', 'Accept-Language: en-US,en;q=0.9',
           '-H', 'Accept: ' + accept, '-w', '\n%{http_code}']
    for h in headers or []:
        cmd += ['-H', h]
    if cookie_jar:
        cmd += ['-b', cookie_jar]
    if save_cookies:
        cmd += ['-c', save_cookies]
    if data is not None:
        if form:
            cmd += ['-H', 'Content-Type: application/x-www-form-urlencoded', '--data', up.urlencode(data)]
        else:
            cmd += ['-H', 'Content-Type: application/json', '-d', json.dumps(data)]
    try:
        r = subprocess.run(cmd + [u], capture_output=True, text=True, errors='replace', timeout=timeout + 10)
    except Exception:
        return '000', ''
    body, _, code = r.stdout.rpartition('\n')
    return code or '000', body

def paced_fetch(u, key, data=None, accept='text/html', retries=2, **kw):
    """Gentle pacing (0.8-1.6 s + jitter), retry with backoff on 429/5xx/connection failure."""
    code, body = '000', ''
    for a in range(retries + 1):
        time.sleep(0.8 + random.random() * 0.8)
        code, body = curl_ex(u, data, accept=accept, **kw)
        if code in ('429', '500', '502', '503', '504', '000') and a < retries:
            time.sleep(4 * (a + 1) + random.random() * 2)
            continue
        break
    STAT[key] = code
    return code, body

BLOCK_MARKERS = ('just a moment...', 'cf-chl', 'challenge-platform', 'captcha', 'access denied', 'request unsuccessful')
def looks_blocked(body):
    b = (body or '')[:20000].lower()
    return any(m in b for m in BLOCK_MARKERS)

def as_json(body):
    try:
        return json.loads(body)
    except Exception:
        return None

def clean(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s or ''))).strip()

def slugify(s):
    return re.sub(r'-+', '-', re.sub(r'[^a-z0-9]+', '-', (s or '').lower())).strip('-')

def queries_for(cfg, default, smoke):
    q = (cfg.get('queries') if isinstance(cfg, dict) else None) or default
    return q[:1] if smoke else q

DEFAULT_LEADERSHIP_QUERIES = ['director engineering', 'head of engineering', 'principal engineer']

# ---------------- Google Careers (server-rendered results page, AF_initDataCallback ds:1) ----------------
def google_careers(cfg, smoke=False):
    cfg = cfg or {}
    out = []; seen = set()
    pages = 1 if smoke else int(cfg.get('pages', 2))
    base = 'https://www.google.com/about/careers/applications/jobs/results/'
    for q in queries_for(cfg, DEFAULT_LEADERSHIP_QUERIES, smoke):
        for pg in range(1, pages + 1):
            params = {'q': q, 'sort_by': 'date', 'page': pg}
            if cfg.get('location'): params['location'] = cfg['location']
            code, body = paced_fetch(base + '?' + up.urlencode(params), f'google:{q}:{pg}')
            if code != '200' or looks_blocked(body):
                NOTES.append(f'google careers "{q}" page {pg}: HTTP {code}{" (challenge page)" if looks_blocked(body) else ""}; skipped'); break
            k = body.find("AF_initDataCallback({key: 'ds:1")
            if k < 0:
                NOTES.append(f'google careers "{q}": results data block not found (page layout changed?)'); break
            try:
                data, _ = json.JSONDecoder().raw_decode(body[body.find('data:', k) + 5:])
                jobs = data[0] or []
            except Exception:
                NOTES.append(f'google careers "{q}": could not parse results data'); break
            for j in jobs:
                try:
                    jid = str(j[0])
                    if jid in seen: continue
                    seen.add(jid)
                    locs = ' | '.join(l[0] for l in (j[9] or []) if l and l[0])
                    posted = None
                    if len(j) > 12 and isinstance(j[12], list) and j[12] and j[12][0]:
                        posted = datetime_iso(j[12][0])
                    desc = ' '.join(clean(j[i][1]) for i in (3, 4) if len(j) > i and isinstance(j[i], list) and len(j[i]) > 1 and j[i][1])
                    out.append(dict(src='google', company=j[7] or 'Google', id=jid, title=j[1] or '', location=locs,
                                    url=f'{base}{jid}-{slugify(j[1])}', posted=posted, desc=desc))
                except Exception:
                    continue
            if len(jobs) < 20: break
    return out

def datetime_iso(ts):
    import datetime
    try:
        v = float(ts); v = v / 1000 if v > 1e11 else v
        return datetime.datetime.fromtimestamp(v, datetime.timezone.utc).isoformat()
    except Exception:
        return None

# ---------------- Apple Jobs (server-rendered hydration JSON) ----------------
def apple_jobs(cfg, smoke=False):
    cfg = cfg or {}
    out = []; seen = set()
    pages = 1 if smoke else int(cfg.get('pages', 2))
    locale = cfg.get('locale', 'en-us')
    key = 'window.__staticRouterHydrationData = JSON.parse('
    for q in queries_for(cfg, DEFAULT_LEADERSHIP_QUERIES, smoke):
        for pg in range(1, pages + 1):
            params = {'search': q, 'sort': 'newest'}
            if pg > 1: params['page'] = pg
            if cfg.get('location'): params['location'] = cfg['location']
            code, body = paced_fetch(f'https://jobs.apple.com/{locale}/search?' + up.urlencode(params), f'apple:{q}:{pg}')
            if code != '200' or looks_blocked(body):
                NOTES.append(f'apple jobs "{q}" page {pg}: HTTP {code}{" (challenge page)" if looks_blocked(body) else ""}; skipped'); break
            i = body.find(key)
            if i < 0:
                NOTES.append(f'apple jobs "{q}": hydration data not found (page layout changed?)'); break
            try:
                s, _ = json.JSONDecoder().raw_decode(body[i + len(key):])
                srch = json.loads(s)['loaderData']['search']
                jobs = srch.get('searchResults') or []
            except Exception:
                NOTES.append(f'apple jobs "{q}": could not parse hydration data'); break
            for j in jobs:
                jid = str(j.get('positionId') or j.get('id'))
                if jid in seen: continue
                seen.add(jid)
                locs = ' | '.join(l.get('name', '') for l in j.get('locations') or [] if l.get('name'))
                if j.get('homeOffice'): locs += ' [remote]'
                out.append(dict(src='apple', company='Apple', id=jid, title=(j.get('postingTitle') or '').strip(), location=locs,
                                url=f"https://jobs.apple.com/{locale}/details/{jid}/{j.get('transformedPostingTitle') or slugify(j.get('postingTitle'))}",
                                posted=j.get('postDateInGMT') or j.get('postingDate'), desc=j.get('jobSummary') or ''))
            if len(jobs) < 20: break
    return out

# ---------------- Netflix (Eightfold-hosted public JSON API) ----------------
def netflix_jobs(cfg, smoke=False):
    cfg = cfg or {}
    out = []; seen = set()
    host = cfg.get('host', 'explore.jobs.netflix.net'); dom = cfg.get('domain', 'netflix.com')
    pages = 1 if smoke else int(cfg.get('pages', 2))
    for q in queries_for(cfg, DEFAULT_LEADERSHIP_QUERIES, smoke):
        for pg in range(pages):
            start = pg * 10
            u = f'https://{host}/api/apply/v2/jobs?' + up.urlencode({'domain': dom, 'query': q, 'start': start, 'num': 10, 'sort_by': 'timestamp'})
            code, body = paced_fetch(u, f'netflix:{q}:{start}', accept='application/json')
            d = as_json(body) if code == '200' else None
            if d is None:
                NOTES.append(f'netflix "{q}" start {start}: HTTP {code}{" (challenge page)" if looks_blocked(body) else ""}; skipped'); break
            ps = d.get('positions') or []
            for p in ps:
                jid = str(p.get('id'))
                if jid in seen: continue
                seen.add(jid)
                locs = ' | '.join(p.get('locations') or ([p['location']] if p.get('location') else []))
                if p.get('work_location_option'): locs += f" [{p['work_location_option']}]"
                ts = p.get('t_update') or p.get('t_create')
                out.append(dict(src='netflix', company='Netflix', id=jid, title=p.get('name') or p.get('posting_name') or '', location=locs,
                                url=p.get('canonicalPositionUrl') or f'https://{host}/careers/job/{jid}',
                                posted=datetime_iso(ts) if ts else None, desc=p.get('job_description') or ''))
            if len(ps) < 10: break
    return out

# ---------------- Meta Careers (public GraphQL used by the job search page) ----------------
META_DOC_ID = '40084319704492118'   # CareersJobSearchResultsDataQuery; override with "doc_id" in boards.json if Meta changes it
META_NAV_HEADERS = ['Accept: text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
                    'Sec-Fetch-Dest: document', 'Sec-Fetch-Mode: navigate', 'Sec-Fetch-Site: none', 'Sec-Fetch-User: ?1',
                    'Upgrade-Insecure-Requests: 1']
def meta_careers(cfg, smoke=False):
    cfg = cfg or {}
    out = []; seen = set()
    import tempfile
    jar = os.path.join(tempfile.gettempdir(), f'meta_watch_cookies_{os.getpid()}.txt')
    fallback = 'fallback: open https://www.metacareers.com/jobsearch/?q=<query> in a browser or use web search, then dedupe by title'
    code, body = paced_fetch('https://www.metacareers.com/jobsearch/', 'meta:page', headers=META_NAV_HEADERS, save_cookies=jar, retries=1)
    m = re.search(r'\["LSD",\[\],\{"token":"([^"]+)"', body or '')
    if code != '200' or not m:
        NOTES.append(f'meta careers: job search page HTTP {code}, no public session token (bot check or layout change); {fallback}')
        return out
    lsd = m.group(1)
    doc = str(cfg.get('doc_id') or META_DOC_ID)
    for q in queries_for(cfg, DEFAULT_LEADERSHIP_QUERIES, smoke):
        form = {'lsd': lsd, 'fb_api_caller_class': 'RelayModern', 'fb_api_req_friendly_name': 'CareersJobSearchResultsDataQuery',
                'server_timestamps': 'true', 'doc_id': doc,
                'variables': json.dumps({'search_input': {'q': q, 'results_per_page': None}, 'isLoggedIn': False, 'viewasUserID': None})}
        code, body = paced_fetch('https://www.metacareers.com/api/graphql/', f'meta:{q}', data=form, form=True, accept='*/*', cookie_jar=jar,
                                 headers=['X-FB-LSD: ' + lsd, 'X-FB-Friendly-Name: CareersJobSearchResultsDataQuery',
                                          'Origin: https://www.metacareers.com', 'Referer: https://www.metacareers.com/jobsearch/',
                                          'Sec-Fetch-Dest: empty', 'Sec-Fetch-Mode: cors', 'Sec-Fetch-Site: same-origin'], retries=1)
        d = as_json(body) if code == '200' else None
        res = ((d or {}).get('data') or {}).get('job_search_with_featured_jobs_v2') if isinstance(d, dict) else None
        if not res:
            NOTES.append(f'meta careers "{q}": HTTP {code}, no job data (blocked, or doc_id {doc} changed); {fallback}'); break
        for j in (res.get('all_jobs') or []) + (res.get('featured_jobs') or []):
            jid = str(j.get('id'))
            if jid in seen: continue
            seen.add(jid)
            out.append(dict(src='meta', company='Meta', id=jid, title=j.get('title') or '', location=' | '.join(j.get('locations') or []),
                            url=f'https://www.metacareers.com/jobs/{jid}/', posted=None, desc=''))
    try: os.remove(jar)
    except Exception: pass
    return out

# ---------------- iCIMS (public career portal search HTML) ----------------
def icims(entry, smoke=False):
    host, name = (entry, entry) if isinstance(entry, str) else (entry.get('host') or f"careers-{entry.get('slug')}.icims.com", entry.get('company') or entry.get('slug'))
    if '.' not in host: host = f'{host}.icims.com'
    out = []; seen = set()
    pages = 1 if smoke else 3
    for pg in range(pages):
        u = f'https://{host}/jobs/search?' + up.urlencode({'ss': 1, 'in_iframe': 1, 'pr': pg})
        code, body = paced_fetch(u, f'icims:{name}:{pg}', retries=1)
        if code == '000':
            NOTES.append(f'icims {name} ({host}): connection/TLS failed from this network; fallback: web search "site:{host} <title>" or the company careers page')
            return out
        if code != '200' or looks_blocked(body):
            NOTES.append(f'icims {name}: HTTP {code}{" (challenge page)" if looks_blocked(body) else ""}; skipped'); return out
        rows = re.split(r'<div class="row[^"]*iCIMS_JobsTable|<div class="[^"]*iCIMS_JobListing', body)[1:] or re.findall(r'(<a[^>]+href="https?://[^"]+/jobs/\d+/[^"]+"[\s\S]*?</a>)', body)
        n_before = len(seen)
        for r in rows:
            m = re.search(r'href="(https?://[^"]+/jobs/(\d+)/[^"?]*)[^"]*"', r)
            if not m or m.group(2) in seen: continue
            seen.add(m.group(2))
            t = re.search(r'<h[23][^>]*>([\s\S]*?)</h[23]>', r)
            title = clean(t.group(1)) if t else clean(re.search(r'<a[^>]*>([\s\S]*?)</a>', r).group(1) if re.search(r'<a[^>]*>([\s\S]*?)</a>', r) else '')
            loc = re.search(r'iCIMS_JobHeaderField[^>]*>\s*(?:<[^>]+>\s*)*</span>\s*<span[^>]*>([\s\S]*?)</span>', r) or re.search(r'Job Locations?</span>\s*<span[^>]*>([\s\S]*?)</span>', r)
            dt = re.search(r'(?:Posted Date|Date Posted)[\s\S]{0,200}?title="([^"]+)"', r)
            out.append(dict(src='icims', company=name, id=m.group(2), title=title, location=clean(loc.group(1)) if loc else '',
                            url=m.group(1), posted=dt.group(1) if dt else None, desc=''))
        if len(seen) == n_before: break
    return out

# ---------------- SAP SuccessFactors career sites (RMK search HTML, table or tile layout) ----------------
def successfactors(entry, queries, smoke=False):
    if isinstance(entry, str): entry = {'host': entry}
    host = entry['host'].replace('https://', '').strip('/')
    name = entry.get('company') or host
    out = []; seen = set()
    qs = (entry.get('queries') or queries or [''])
    qs = qs[:1] if smoke else qs
    pages = 1 if smoke else int(entry.get('pages', 2))
    for q in qs:
        for pg in range(pages):
            params = {'q': q, 'sortColumn': 'referencedate', 'sortDirection': 'desc'}
            if pg: params['startrow'] = pg * 25
            code, body = paced_fetch(f'https://{host}/search/?' + up.urlencode(params), f'sf:{name}:{q}:{pg}')
            if code != '200' or looks_blocked(body):
                NOTES.append(f'successfactors {name}: HTTP {code}{" (challenge page)" if looks_blocked(body) else ""} on "{q}"; skipped'); break
            found = []
            # table layout
            for r in body.split('<tr class="data-row')[1:]:
                m = re.search(r'<a href="([^"]+)" class="jobTitle-link">(.*?)</a>', r, re.S)
                if not m: continue
                loc = re.search(r'<span class="jobLocation">([\s\S]*?)</span>', r)
                dt = re.search(r'<span class="jobDate[^"]*">([\s\S]*?)</span>', r)
                found.append((m.group(1), clean(m.group(2)), clean(loc.group(1)) if loc else '', clean(dt.group(1)) if dt else None))
            # tile layout
            if not found:
                for r in body.split('<div class="row job job-row')[1:]:
                    m = re.search(r'<a class="jobTitle-link[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', r, re.S) or re.search(r'<a[^>]*href="([^"]+)"[^>]*class="jobTitle-link[^"]*"[^>]*>(.*?)</a>', r, re.S)
                    if not m: continue
                    loc = re.search(r'section-field location[^>]*>([\s\S]*?)</div>', r)
                    lt = clean(loc.group(1)) if loc else ''
                    lt = re.sub(r'^Location\s*', '', lt)
                    dt = re.search(r'Date Posted\s*</span>\s*<(?:span|div)[^>]*>([\s\S]*?)</(?:span|div)>', r)
                    found.append((m.group(1), clean(m.group(2)), lt, clean(dt.group(1)) if dt else None))
            if not found and 'jobTitle-link' not in body and pg == 0:
                if not re.search(r'(no jobs|0 jobs|did not match)', body, re.I):
                    NOTES.append(f'successfactors {name}: no job rows parsed for "{q}" (not an RMK site, or layout changed)')
                break
            n_before = len(seen)
            for href, title, loc, dt in found:
                jid_m = re.search(r'/(\d+)/?$', href.split('?')[0])
                jid = jid_m.group(1) if jid_m else href
                if jid in seen: continue
                seen.add(jid)
                href = html.unescape(href)
                url = href if href.startswith('http') else f'https://{host}' + href
                out.append(dict(src='successfactors', company=name, id=jid, title=title, location=loc, url=url, posted=dt or None, desc=''))
            if len(found) < 25 or len(seen) == n_before: break
    return out

# ---------------- Phenom People career sites (POST /widgets refineSearch) ----------------
def phenom(entry, queries, smoke=False):
    if isinstance(entry, str): entry = {'host': entry}
    host = entry['host'].replace('https://', '').strip('/')
    name = entry.get('company') or host
    locale = entry.get('locale', 'us/en')
    out = []; seen = set()
    qs = entry.get('queries') or queries or ['']
    qs = qs[:1] if smoke else qs
    size = 50
    pages = 1 if smoke else int(entry.get('pages', 2))
    for q in qs:
        for pg in range(pages):
            payload = {'ddoKey': 'refineSearch', 'jobs': True, 'from': pg * size, 'size': size, 'keywords': q,
                       'sort': {'order': 'desc', 'field': 'dateCreated'}}
            code, body = paced_fetch(f'https://{host}/widgets', f'phenom:{name}:{q}:{pg}', data=payload, accept='application/json')
            d = as_json(body) if code == '200' else None
            if not isinstance(d, dict):
                NOTES.append(f'phenom {name}: HTTP {code}{" (challenge page)" if looks_blocked(body) else ""} on "{q}"; skipped'); break
            js = ((d.get('refineSearch') or {}).get('data') or {}).get('jobs') or []
            for j in js:
                jid = str(j.get('jobSeqNo') or j.get('jobId') or j.get('reqId'))
                if jid in seen: continue
                seen.add(jid)
                loc = j.get('cityStateCountry') or j.get('location') or ', '.join(x for x in [j.get('city'), j.get('state'), j.get('country')] if x)
                if j.get('isRemote') in (True, 'true', 'True') or re.search(r'work\s*at\s*home', loc or '', re.I): loc = (loc or '') + ' [remote]'
                out.append(dict(src='phenom', company=name, id=jid, title=j.get('title') or '', location=(loc or '').replace('\xa0', ' '),
                                url=f'https://{host}/{locale}/job/{j.get("jobSeqNo") or jid}', posted=j.get('postedDate') or j.get('dateCreated'),
                                desc=j.get('descriptionTeaser') or ''))
            if len(js) < size: break
    return out

# ---------------- BambooHR (public careers list JSON) ----------------
def bamboohr(slug):
    code, body = paced_fetch(f'https://{slug}.bamboohr.com/careers/list', f'bamboohr:{slug}', accept='application/json', retries=1)
    d = as_json(body) if code == '200' else None
    if not isinstance(d, dict):
        NOTES.append(f'bamboohr {slug}: HTTP {code}{" (redirected: unknown slug?)" if code in ("301", "302") else ""}; skipped'); return []
    out = []
    for j in d.get('result') or []:
        loc = j.get('location') or {}; atl = j.get('atsLocation') or {}
        l = ', '.join(x for x in [loc.get('city') or atl.get('city'), loc.get('state') or atl.get('state') or atl.get('province'), atl.get('country')] if x)
        if j.get('isRemote') in (True, 'true') or str(j.get('locationType')) == '1': l = (l + ' [remote]').strip()
        out.append(dict(src='bamboohr', company=slug, id=str(j.get('id')), title=j.get('jobOpeningName') or '', location=l,
                        url=f'https://{slug}.bamboohr.com/careers/{j.get("id")}', posted=None, desc=''))
    return out

# ---------------- Rippling ATS (public board JSON) ----------------
def rippling(slug):
    code, body = paced_fetch(f'https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs', f'rippling:{slug}', accept='application/json', retries=1)
    d = as_json(body) if code == '200' else None
    if not isinstance(d, list):
        NOTES.append(f'rippling {slug}: HTTP {code}; skipped'); return []
    by = {}
    for j in d:   # one row per work location; merge locations per job
        jid = str(j.get('uuid'))
        loc = (j.get('workLocation') or {}).get('label') or ''
        if jid not in by:
            by[jid] = dict(src='rippling', company=slug, id=jid, title=j.get('name') or '', location=loc,
                           url=j.get('url') or f'https://ats.rippling.com/{slug}/jobs/{jid}', posted=None, desc='')
        elif loc and loc not in by[jid]['location'].split(' | '):
            by[jid]['location'] = (by[jid]['location'] + ' | ' + loc).strip(' |')
    return list(by.values())

def collect_multi_ats(B, smoke=False):
    """Runs every configured multi-ATS / big-tech source. Missing keys are skipped, so older boards.json files still work."""
    out = []
    def run(label, fn, *args):
        try:
            r = fn(*args)
        except Exception as e:
            NOTES.append(f'{label}: collector error {type(e).__name__}: {e}'); r = []
        print(f'{label} done', len(r), flush=True)
        return r
    for key, fn, label in (('google', google_careers, 'google'), ('apple', apple_jobs, 'apple'), ('netflix', netflix_jobs, 'netflix'), ('meta', meta_careers, 'meta')):
        if key in B and B[key] is not False and (B[key] or {}).get('enabled', True):
            out += run(label, fn, B[key] if isinstance(B[key], dict) else {}, smoke)
    for e in (B.get('icims') or [])[:1 if smoke else None]:
        out += run('icims', icims, e, smoke)
    for e in (B.get('successfactors') or [])[:1 if smoke else None]:
        out += run('successfactors', successfactors, e, B.get('successfactors_queries') or [], smoke)
    for e in (B.get('phenom') or [])[:1 if smoke else None]:
        out += run('phenom', phenom, e, B.get('phenom_queries') or [], smoke)
    for s in B.get('bamboohr') or []:
        out += run('bamboohr ' + s, bamboohr, s)
    for s in B.get('rippling') or []:
        out += run('rippling ' + s, rippling, s)
    return out

def main():
    ap = argparse.ArgumentParser(description='Collect job postings from the boards listed in boards.json.')
    ap.add_argument('--out', required=True, help='directory for all.json, stat.json, and collect_summary.json')
    ap.add_argument('--smoke', action='store_true')
    ap.add_argument('--boards', default=os.path.join(HERE, 'boards.json'), help='path to the board config (default: boards.json next to this script)')
    ap.add_argument('--amazon-location', action='append', metavar='LOCATION',
                    help='Amazon Jobs location query, repeatable (default: amazon_locations in the board config)')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    B = json.load(open(a.boards))
    k = 3 if a.smoke else None
    pick = lambda L: L[:k] if k else L
    t0 = time.time(); out = []
    with ThreadPoolExecutor(8) as ex:
        for f, L in ((gh, pick(B['greenhouse'])), (ash, pick(B['ashby'])), (lev, pick(B['lever']))):
            for r in ex.map(f, L): out += r
    print(f'ats {len(out)} jobs, {sum(1 for v in STAT.values() if v != "200")} non-200', flush=True)
    wd = Workday(B['workday_queries'], a.smoke)
    for t in (B['workday'][:3] if a.smoke else B['workday']):
        out += wd.tenant(t)
    print('workday done', len(out), 'blocked:', sorted(wd.blocked), flush=True)
    out += amazon(a.amazon_location or B.get('amazon_locations', []), a.smoke)
    for c in (B['smartrecruiters'][:2] if a.smoke else B['smartrecruiters']): out += smartrecruiters(c, a.smoke)
    print('smartrecruiters done', len(out), flush=True)
    for t in (B['eightfold'][:2] if a.smoke else B['eightfold']): out += eightfold(t, B['eightfold_queries'], a.smoke)
    print('eightfold done', len(out), flush=True)
    for c in B['workable']: out += workable(c)
    for t in B['oracle']: out += oracle(t)
    out += builtin(B['builtin'], a.smoke)
    print('builtin/workable/oracle done', len(out), flush=True)
    out += collect_multi_ats(B, a.smoke)
    al = B.get('aliases', {})
    for x in out:
        x['company_key'] = al.get(x['company'], x['company']).lower()
    json.dump(out, open(os.path.join(a.out, 'all.json'), 'w'))
    json.dump(STAT, open(os.path.join(a.out, 'stat.json'), 'w'), indent=0)
    bad = {kk: v for kk, v in STAT.items() if v != '200'}
    summary = dict(total=len(out), requests=len(STAT), non200=bad, notes=NOTES, seconds=round(time.time() - t0, 1), smoke=a.smoke)
    json.dump(summary, open(os.path.join(a.out, 'collect_summary.json'), 'w'), indent=1)
    from collections import Counter
    print('by source', dict(Counter(x['src'] for x in out)))
    print('non-200', bad)
    for n in NOTES: print('note:', n)
    print('done in', summary['seconds'], 's')

if __name__ == '__main__':
    main()
