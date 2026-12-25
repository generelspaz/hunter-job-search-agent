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
