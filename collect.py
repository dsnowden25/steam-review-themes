"""
collect.py - pull Steam data for the CS6140 mini project.

Everything is cached in one SQLite file. Every step is resumable:
Ctrl+C or a crash loses at most the requests in flight. Rerun the same
command and it continues. A request that keeps failing is logged and
skipped so an overnight run keeps going; rerunning that step retries it.

Needs a Steam Web API key in the STEAM_API_KEY environment variable.

Steps (run in order, or `all`):
    python collect.py probe     # ~15 s: checks every endpoint (`all` runs it first)
    python collect.py applist   # IStoreService/GetAppList: every game appid (~1 min)
    python collect.py summary   # Steam GetItems: all-time review count for every game, 100 per
                                #   request - a cheap prefilter (~15-30 min)
    python collect.py studio    # Steam GetItems: developers, publishers, franchises, release dates
                                #   for every game (studio features; ~30 min)
    python collect.py counts    # English reviews inside the study window (hours; watch the ETA)
    python collect.py details   # appdetails, ~1.6 s each: big tiers in full, small tiers in random
                                #   order until every release year has N games
    python collect.py sample    # N games per (release year, tier) + forced games
    python collect.py reviews   # review text for sampled games
    python collect.py case      # every English review for forced games (Big Walk): the window
                                #   (slice 'case') and after it up to today ('case_post')
    python collect.py tags      # SteamSpy user tags for sampled games (can run beside `reviews`)
    python collect.py report    # filter funnel + progress (safe any time, from a 2nd terminal)
    python collect.py all       # probe, then applist .. tags, then report

Options:
    --db PATH     SQLite file (default data/raw/cache.db)
    --n N         games per (year, tier) (default 25)
    --seed S      sampling seed (default 6140)
    --workers W   parallel requests for counts/reviews (default 4)
    --resample    redo `sample` even if a sample exists
    --limit K     only process K items this run (for a quick test)
    --refetch     applist: start over
"""
import argparse
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path

import requests
from tqdm import tqdm

# ---------------------------------------------------------------- settings
START = "2014-01-01"
END = "2026-11-01"
MIN_REVIEWS = 50
PREFILTER = 30                 # skip games with < 30 all-time, all-language reviews (store summary).
                               # Below 50 on purpose: the summary leaves out off-topic and
                               # non-Steam-purchase reviews, which our English count includes.
ITEMS_PER_CALL = 100
TIERS = [(50, 499), (500, 4999), (5000, 49999), (50000, None)]
REVIEW_CAPS = [200, 400, 700, 1000]   # per game, by tier; revisit after `report`
LAUNCH_DAYS = 90
ALWAYS_INCLUDE_NAMES = ["Big Walk"]
STRATA = ["legacy"] + [str(y) for y in range(2014, 2027)]
SANITY_APPID = 440             # Team Fortress 2: reviews in every year of the window

PACE = {                       # minimum seconds between requests, per host (shared by all threads)
    "steamapi": 1.0,
    "reviews": 0.25,           # slows itself down on HTTP 429
    "appdetails": 1.6,         # store allows ~200 per 5 min
    "steamspy": 1.0,
    "items": 0.5,              # IStoreBrowseService/GetItems batches
}
TRIES = {"steamapi": 30}       # applist retries longer (~2 h); everything else 8 (~25 min)

APPLIST = "https://api.steampowered.com/IStoreService/GetAppList/v1/"
GETREVIEWS = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
GETITEMS = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
SPY = "https://steamspy.com/api.php"
DETAILS = "https://store.steampowered.com/api/appdetails"
UA = {"User-Agent": "CS6140-research-project (dsnowden25 on GitHub)"}


def ts(date_str):
    return int(datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())


START_TS, END_TS = ts(START), ts(END)

# ---------------------------------------------------------------- db
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS steam_apps (
    appid INTEGER PRIMARY KEY, name TEXT, last_modified INTEGER);
CREATE TABLE IF NOT EXISTS spy_all (
    appid INTEGER PRIMARY KEY, positive INTEGER, negative INTEGER, owners TEXT);
CREATE TABLE IF NOT EXISTS store_summary (
    appid INTEGER PRIMARY KEY, review_count INTEGER, found INTEGER, body TEXT);
CREATE TABLE IF NOT EXISTS store_info (
    appid INTEGER PRIMARY KEY, found INTEGER, developers TEXT, publishers TEXT,
    franchises TEXT, steam_release_ts INTEGER, original_release_ts INTEGER);
CREATE TABLE IF NOT EXISTS appdetails (
    appid INTEGER PRIMARY KEY, success INTEGER, body TEXT, fetched_at INTEGER);
CREATE TABLE IF NOT EXISTS games (
    appid INTEGER PRIMARY KEY, name TEXT, type TEXT, coming_soon INTEGER,
    release_raw TEXT, release_ts INTEGER, release_year INTEGER);
CREATE TABLE IF NOT EXISTS review_counts (
    appid INTEGER PRIMARY KEY, total INTEGER, positive INTEGER, negative INTEGER,
    score_desc TEXT, fetched_at INTEGER);
CREATE TABLE IF NOT EXISTS sample (
    appid INTEGER PRIMARY KEY, stratum TEXT, tier INTEGER, forced INTEGER);
CREATE TABLE IF NOT EXISTS review_progress (
    appid INTEGER, slice TEXT, start_ts INTEGER, end_ts INTEGER, quota INTEGER,
    cursor TEXT, n INTEGER DEFAULT 0, done INTEGER DEFAULT 0,
    PRIMARY KEY (appid, slice));
CREATE TABLE IF NOT EXISTS reviews (
    recommendationid TEXT PRIMARY KEY, appid INTEGER, slice TEXT,
    voted_up INTEGER, timestamp_created INTEGER, timestamp_updated INTEGER,
    playtime_at_review INTEGER, playtime_forever INTEGER, author_num_reviews INTEGER,
    written_during_early_access INTEGER, refunded INTEGER, steam_purchase INTEGER,
    received_for_free INTEGER, votes_up INTEGER, votes_funny INTEGER,
    weighted_vote_score REAL, comment_count INTEGER, review TEXT);
CREATE INDEX IF NOT EXISTS reviews_appid ON reviews(appid);
CREATE TABLE IF NOT EXISTS tags (appid INTEGER PRIMARY KEY, body TEXT, fetched_at INTEGER);
"""


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=60)        # `tags` and `reviews` may run side by side
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(SCHEMA)
    return con


def meta_get(con, key):
    r = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else None


def meta_set(con, key, value):
    con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, str(value)))


# ---------------------------------------------------------------- http
STOP = threading.Event()        # set on Ctrl+C / errors so worker threads exit fast
_local = threading.local()


def nap(seconds):
    """Sleep in short steps so Ctrl+C works on Windows and workers stop quickly."""
    end = time.time() + seconds
    while True:
        if STOP.is_set():
            raise KeyboardInterrupt
        left = end - time.time()
        if left <= 0:
            return
        time.sleep(min(left, 0.5))


def session():
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
        _local.s.headers.update(UA)
    return _local.s


class Pacer:
    """Spaces requests to one host across all threads; widens the gap after a 429."""

    def __init__(self, base):
        self.base = self.gap = base
        self.next = 0.0
        self.lock = threading.Lock()

    def wait(self):
        with self.lock:
            now = time.time()
            t = max(now, self.next)
            self.next = t + self.gap
        nap(t - now)

    def slow(self):
        with self.lock:
            self.gap = min(self.gap * 2, max(self.base, 4.0))

    def ok(self):
        with self.lock:
            self.gap = max(self.base, self.gap * 0.995)


PACERS = {k: Pacer(v) for k, v in PACE.items()}


def get_json(kind, url, params=None):
    """GET with pacing and backoff. Returns parsed JSON, or None on HTTP 400/404.
    Raises RuntimeError after TRIES attempts."""
    tries = TRIES.get(kind, 8)
    wait_s = 15
    pacer = PACERS[kind]
    for attempt in range(tries):
        pacer.wait()
        try:
            r = session().get(url, params=params, timeout=30)
            if r.status_code in (400, 404):
                return None
            if kind == "steamapi" and r.status_code in (401, 403):
                raise SystemExit(f"Steam rejected the API key (HTTP {r.status_code}). Check STEAM_API_KEY.")
            if r.status_code in (429, 403) or r.status_code >= 500:
                pacer.slow()
                raise RuntimeError(f"HTTP {r.status_code}")
            r.raise_for_status()
            data = r.json()
            if data is None:                       # appdetails returns null when throttled
                pacer.slow()
                raise RuntimeError("null body")
            pacer.ok()
            return data
        except (requests.RequestException, ValueError, RuntimeError) as e:
            tqdm.write(f"  [{kind}] {e} - retry {attempt + 1}/{tries} in {wait_s}s")
            nap(wait_s)
            wait_s = min(wait_s * 2, 300)
    safe = {k: v for k, v in (params or {}).items() if k != "key"}
    raise RuntimeError(f"giving up on {url} {safe}")


def run_pool(fn, items, workers, desc, write):
    """Run fn over items on `workers` threads; call write(result) on the main thread
    (all DB writes happen there)."""
    items = list(items)
    if not items:
        return
    it = iter(items)
    ex = ThreadPoolExecutor(workers)
    bar = tqdm(total=len(items), desc=desc)
    try:
        pending = {ex.submit(fn, x) for x in islice(it, workers * 4)}
        while pending:
            done, pending = wait(pending, timeout=1, return_when=FIRST_COMPLETED)
            for f in done:
                write(f.result())
                bar.update()
                nxt = next(it, None)
                if nxt is not None:
                    pending.add(ex.submit(fn, nxt))
    finally:
        STOP.set()
        bar.close()
        ex.shutdown(wait=True, cancel_futures=True)
        STOP.clear()


def api_key():
    k = os.environ.get("STEAM_API_KEY")
    if not k:
        sys.exit('STEAM_API_KEY not set. Run: $env:STEAM_API_KEY = "your-key"   (this terminal only)\n'
                 '                       or: setx STEAM_API_KEY "your-key"        (then open a new terminal)')
    return k


# ---------------------------------------------------------------- review API
def review_query(appid, start, end, per_page, cursor):
    q = {"appid": appid, "filter": 1,                      # 1 = Recent
         "languages": ["english"], "purchase_type": 1,     # 1 = All purchase types
         "filter_offtopic_activity": False, "num_per_page": per_page, "cursor": cursor,
         "date_range_start": start, "date_range_end": end}
    return {"input_json": json.dumps(q)}


def unwrap(data):
    if not isinstance(data, dict):
        return {}
    return data.get("response", data)


def total_of(r):
    if r.get("total_matching") is not None:
        return r["total_matching"]
    return (r.get("query_summary") or {}).get("total_reviews")


# ---------------------------------------------------------------- probe
def check_reviews():
    """True if GetAppReviews filters by date and pages with cursors."""
    y_s, y_e = START_TS, ts("2015-01-01") - 1
    q = lambda s, e, n, c: unwrap(get_json("reviews", GETREVIEWS, review_query(SANITY_APPID, s, e, n, c)))
    full = q(START_TS, END_TS - 1, 1, "*")
    p1 = q(y_s, y_e, 20, "*")
    p2 = q(y_s, y_e, 20, p1.get("cursor") or "*")
    a, b = total_of(full), total_of(p1)
    r1, r2 = p1.get("reviews") or [], p2.get("reviews") or []
    ids1 = {r.get("recommendationid") for r in r1}
    paged = bool(r2) and not (ids1 & {r.get("recommendationid") for r in r2})
    in_range = all(y_s <= (r.get("timestamp_created") or 0) <= y_e for r in r1 + r2)
    ok = bool(a and b and b < a and r1 and in_range and paged)
    print(f"  reviews     {'OK  ' if ok else 'FAIL'}  TF2 English 2014-2026: {a}, 2014 only: {b}, "
          f"dates in range: {in_range}, page 2 is new: {paged}")
    if not ok:
        print("  RAW:", json.dumps(full)[:1500])
    return ok


def step_probe(con, args):
    print("PROBE")
    ok = check_reviews()

    d = get_json("appdetails", DETAILS, {"appids": SANITY_APPID, "cc": "us", "l": "english"})
    e = (d or {}).get(str(SANITY_APPID)) or {}
    g = e.get("data") or {}
    raw = (g.get("release_date") or {}).get("date")
    year = parse_release(raw)[1]
    good = bool(e.get("success")) and g.get("type") == "game" and year is not None
    print(f"  appdetails  {'OK  ' if good else 'FAIL'}  type: {g.get('type')}, release: '{raw}' -> {year}")
    ok = ok and good

    s = get_json("steamspy", SPY, {"request": "appdetails", "appid": SANITY_APPID})
    tags = (s or {}).get("tags") if isinstance(s, dict) else None
    good = isinstance(tags, dict) and len(tags) > 0
    print(f"  SteamSpy    {'OK  ' if good else 'FAIL'}  {len(tags or {})} tags, e.g. {list(tags or {})[:3]}")
    ok = ok and good

    d = get_json("items", GETITEMS, items_query([SANITY_APPID, 730]))
    its = unwrap(d).get("store_items") or []
    counts = [review_count_of(it) for it in its if isinstance(it, dict)]
    good = len(counts) == 2 and all(c and c > 100000 for c in counts)
    print(f"  GetItems    {'OK  ' if good else 'FAIL'}  all-time reviews TF2/CS2: {counts}")
    if not good:
        print("  RAW:", json.dumps(d)[:1500])
    ok = ok and good

    data = get_json("steamapi", APPLIST, {"key": api_key(), "include_games": "true", "max_results": 5})
    apps = unwrap(data).get("apps") or []
    good = len(apps) > 0
    print(f"  GetAppList  {'OK  ' if good else 'FAIL'}  {len(apps)} apps returned")
    ok = ok and good

    if not ok:
        sys.exit("PROBE FAILED - paste this output to Claude.")
    print("PROBE OK\n")


# ---------------------------------------------------------------- helpers
def tier_of(n):
    for i, (lo, hi) in enumerate(TIERS):
        if n >= lo and (hi is None or n <= hi):
            return i
    return None


def stratum_of(year):
    if year is None or year > 2026:
        return None
    return str(year) if year >= 2014 else "legacy"


DATE_FORMATS = ["%b %d, %Y", "%d %b, %Y", "%B %d, %Y", "%d %B, %Y", "%b %Y", "%B %Y", "%Y"]


def parse_release(raw):
    """Return (ts, year) from Steam's free-text release date, or (None, None)."""
    if not raw:
        return None, None
    s = raw.strip()
    for fmt in DATE_FORMATS:
        try:
            d = datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
            return int(d.timestamp()), d.year
        except ValueError:
            pass
    m = re.findall(r"(?:19|20)\d{2}", s)          # e.g. "Q1 2015", "2015年3月4日"
    if m:
        y = int(m[-1])
        return int(datetime(y, 1, 1, tzinfo=timezone.utc).timestamp()), y
    return None, None


# ---------------------------------------------------------------- applist + store summary
def step_applist(con, args):
    """Every app Steam classifies as a game, 50k per call, resumable by last_appid."""
    if args.refetch:
        with con:
            con.execute("DELETE FROM meta WHERE key IN ('applist_last', 'applist_done')")
    if meta_get(con, "applist_done") == "1":
        n = con.execute("SELECT COUNT(*) FROM steam_apps").fetchone()[0]
        print(f"applist already complete: {n:,} games (use --refetch to redo)")
        return
    key = api_key()
    last = int(meta_get(con, "applist_last") or 0)
    while True:
        tqdm.write(f"GetAppList after appid {last} ...")
        data = get_json("steamapi", APPLIST, {
            "key": key, "include_games": "true", "include_dlc": "false",
            "include_software": "false", "include_videos": "false",
            "include_hardware": "false", "max_results": 50000, "last_appid": last,
        })
        resp = unwrap(data)
        apps = resp.get("apps", []) or []
        rows = [(int(x["appid"]), x.get("name"), x.get("last_modified")) for x in apps]
        more = bool(resp.get("have_more_results"))
        last = int(resp.get("last_appid") or (rows[-1][0] if rows else last))
        with con:
            con.executemany("INSERT OR REPLACE INTO steam_apps VALUES (?,?,?)", rows)
            meta_set(con, "applist_last", last)
            if not more:
                meta_set(con, "applist_done", 1)
        tqdm.write(f"  {len(rows):,} apps")
        if not more:
            break
    n = con.execute("SELECT COUNT(*) FROM steam_apps").fetchone()[0]
    print(f"applist done: {n:,} games")


def items_query(appids):
    q = {"ids": [{"appid": a} for a in appids],
         "context": {"language": "english", "country_code": "US", "steam_realm": 1},
         "data_request": {"include_reviews": True, "include_release": True}}
    return {"input_json": json.dumps(q, separators=(",", ":"))}


def review_count_of(item):
    rv = item.get("reviews") or {}
    summ = rv.get("summary_filtered") or rv.get("summary_unfiltered") or {}
    return summ.get("review_count")


def fetch_items(batch):
    """All-time review counts for up to ITEMS_PER_CALL apps. Missing apps -> found=0."""
    try:
        data = get_json("items", GETITEMS, items_query(batch))
    except RuntimeError as e:
        tqdm.write(f"  summary: skipped a batch starting {batch[0]} ({e})")
        return None
    items = unwrap(data).get("store_items")
    if items is None:
        tqdm.write(f"  summary: no store_items for batch starting {batch[0]}")
        return None
    by_id = {it.get("appid", it.get("id")): it for it in items if isinstance(it, dict)}
    rows = []
    for a in batch:
        it = by_id.get(a)
        if it is None or it.get("success", 1) != 1:
            rows.append((a, 0, 0, None))
        else:
            rows.append((a, review_count_of(it) or 0, 1, json.dumps(it, separators=(",", ":"))))
    return rows


def step_summary(con, args):
    """Steam's own batch store lookup: all-time review count per game, used as a prefilter."""
    if meta_get(con, "applist_done") != "1":
        sys.exit("run `applist` first")
    todo = [a for (a,) in con.execute(
        "SELECT appid FROM steam_apps WHERE appid NOT IN (SELECT appid FROM store_summary) ORDER BY appid")]
    if args.limit:
        todo = todo[:args.limit]
    batches = [todo[i:i + ITEMS_PER_CALL] for i in range(0, len(todo), ITEMS_PER_CALL)]
    failed = [0]

    def write(rows):
        if rows is None:
            failed[0] += 1
            return
        with con:
            con.executemany("INSERT OR REPLACE INTO store_summary VALUES (?,?,?,?)", rows)

    run_pool(fetch_items, batches, 2, "store summary (batches)", write)
    left = summary_pending(con)
    if left:
        sys.exit(f"{left:,} games still have no summary ({failed[0]} batches failed) - rerun `summary`")


def summary_pending(con):
    return con.execute("SELECT COUNT(*) FROM steam_apps WHERE appid NOT IN "
                       "(SELECT appid FROM store_summary)").fetchone()[0]


# ---------------------------------------------------------------- studio info
def info_query(appids):
    q = {"ids": [{"appid": a} for a in appids],
         "context": {"language": "english", "country_code": "US", "steam_realm": 1},
         "data_request": {"include_basic_info": True, "include_release": True}}
    return {"input_json": json.dumps(q, separators=(",", ":"))}


def _people(lst):
    return json.dumps([{"name": x.get("name"), "id": x.get("creator_clan_account_id")}
                       for x in (lst or []) if isinstance(x, dict)], ensure_ascii=False)


def fetch_info(batch):
    """Developers, publishers, franchises and release dates for up to ITEMS_PER_CALL apps."""
    try:
        data = get_json("items", GETITEMS, info_query(batch))
    except RuntimeError as e:
        tqdm.write(f"  studio: skipped a batch starting {batch[0]} ({e})")
        return None
    items = unwrap(data).get("store_items")
    if items is None:
        tqdm.write(f"  studio: no store_items for batch starting {batch[0]}")
        return None
    by_id = {it.get("appid", it.get("id")): it for it in items if isinstance(it, dict)}
    rows = []
    for a in batch:
        it = by_id.get(a)
        if it is None or it.get("success", 1) != 1:
            rows.append((a, 0, None, None, None, None, None))
            continue
        bi = it.get("basic_info") or {}
        rel = it.get("release") or {}
        orig = rel.get("original_release_date") or rel.get("original_steam_release_date")
        rows.append((a, 1, _people(bi.get("developers")), _people(bi.get("publishers")),
                     json.dumps([f.get("name") for f in bi.get("franchises") or [] if isinstance(f, dict)],
                                ensure_ascii=False),
                     rel.get("steam_release_date"), orig))
    return rows


def step_studio(con, args):
    """Studio info for every game on Steam (needed to count a publisher's titles and a
    developer's earlier releases, which our ~2k appdetails pages can't give)."""
    if meta_get(con, "applist_done") != "1":
        sys.exit("run `applist` first")
    todo = [a for (a,) in con.execute(
        "SELECT appid FROM steam_apps WHERE appid NOT IN (SELECT appid FROM store_info) ORDER BY appid")]
    if args.limit:
        todo = todo[:args.limit]
    batches = [todo[i:i + ITEMS_PER_CALL] for i in range(0, len(todo), ITEMS_PER_CALL)]
    failed = [0]

    def write(rows):
        if rows is None:
            failed[0] += 1
            return
        with con:
            con.executemany("INSERT OR REPLACE INTO store_info VALUES (?,?,?,?,?,?,?)", rows)

    run_pool(fetch_info, batches, 2, "studio info (batches)", write)
    left = con.execute("SELECT COUNT(*) FROM steam_apps WHERE appid NOT IN "
                       "(SELECT appid FROM store_info)").fetchone()[0]
    if left:
        print(f"{left:,} games still have no studio info ({failed[0]} batches failed) - rerun `studio`")
    else:
        n = con.execute("SELECT COUNT(*) FROM store_info WHERE found=1 AND developers != '[]'").fetchone()[0]
        print(f"studio info done: {n:,} games with a developer listed")


# ---------------------------------------------------------------- counts
COUNT_TARGETS = """
    SELECT a.appid FROM steam_apps a JOIN store_summary s ON s.appid = a.appid
    WHERE s.review_count >= :floor
"""


def counts_pending(con):
    return con.execute(
        f"SELECT COUNT(*) FROM ({COUNT_TARGETS}) WHERE appid NOT IN (SELECT appid FROM review_counts)",
        {"floor": PREFILTER}).fetchone()[0]


def fetch_count(appid):
    try:
        data = get_json("reviews", GETREVIEWS, review_query(appid, START_TS, END_TS - 1, 1, "*"))
    except RuntimeError as e:
        tqdm.write(f"  counts: skipped {appid} ({e})")
        return appid, None, None, None, "error"
    if data is None:
        return appid, 0, None, None, "http4xx"
    r = unwrap(data)
    qs = r.get("query_summary") or {}
    return appid, total_of(r), qs.get("total_positive"), qs.get("total_negative"), qs.get("review_score_desc")


def step_counts(con, args):
    if meta_get(con, "applist_done") != "1" or summary_pending(con):
        sys.exit("run `applist` and `summary` first")
    with con:
        con.execute("DELETE FROM review_counts WHERE score_desc = 'error'")   # retry failures
    if not check_reviews():
        sys.exit("review API check failed - paste this output to Claude")
    rows = [a for (a,) in con.execute(
        f"""SELECT appid FROM ({COUNT_TARGETS})
            WHERE appid NOT IN (SELECT appid FROM review_counts) ORDER BY appid""",
        {"floor": PREFILTER})]
    if args.limit:
        rows = rows[:args.limit]
    errors = [0]

    def write(res):
        errors[0] += res[4] == "error"
        with con:
            con.execute("INSERT OR REPLACE INTO review_counts VALUES (?,?,?,?,?,?)",
                        (*res, int(time.time())))

    run_pool(fetch_count, rows, args.workers, "review counts", write)
    if errors[0]:
        print(f"{errors[0]:,} games failed; rerun `counts` to retry them (or carry on without them)")


# ---------------------------------------------------------------- details
def rank(seed, appid):
    return hashlib.sha256(f"{seed}:{appid}".encode()).hexdigest()


def tier_order(con, tier, seed):
    """Candidates in one tier in a fixed random order (a hash of seed and appid, so the
    order of other games never changes). Fetching details along this order and taking
    the first N eligible games per year gives a uniform random sample per cell."""
    lo, hi = TIERS[tier]
    ids = [a for (a,) in con.execute(
        "SELECT appid FROM review_counts WHERE total >= ? AND total <= ?",
        (lo, hi if hi is not None else 10 ** 12))]
    return sorted(ids, key=lambda a: rank(seed, a))


def eligible_map(con):
    """appid -> stratum for fetched games that pass every filter."""
    return {a: stratum_of(y) for a, y in con.execute(
        """SELECT appid, release_year FROM games
           WHERE type = 'game' AND coming_soon = 0 AND release_year IS NOT NULL""")
        if stratum_of(y)}


def eligible_one(con, appid):
    r = con.execute("""SELECT release_year FROM games WHERE appid=? AND type='game'
                       AND coming_soon=0 AND release_year IS NOT NULL""", (appid,)).fetchone()
    s = stratum_of(r[0]) if r else None
    return {appid: s} if s else {}


def forced_appids(con):
    out = []
    for nm in ALWAYS_INCLUDE_NAMES:
        hits = [a for (a,) in con.execute(
            """SELECT a.appid FROM steam_apps a JOIN review_counts c USING (appid)
               WHERE lower(trim(a.name)) = ? AND c.total >= ?""", (nm.lower(), MIN_REVIEWS))]
        if not hits:
            print(f"  WARNING: '{nm}' not found among games with >= {MIN_REVIEWS} reviews in window")
        out += hits
    return out


def fetch_details(con, appid):
    try:
        data = get_json("appdetails", DETAILS, {"appids": appid, "cc": "us", "l": "english"})
    except RuntimeError as e:
        tqdm.write(f"  appdetails: skipped {appid} ({e})")
        with con:                                   # success = -1: retried on the next `details`
            con.execute("INSERT OR REPLACE INTO appdetails VALUES (?,?,?,?)",
                        (appid, -1, None, int(time.time())))
        return
    entry = data.get(str(appid), {}) if isinstance(data, dict) else {}
    ok = bool(entry.get("success"))
    d = entry.get("data", {}) if ok else {}
    rd = d.get("release_date", {}) or {}
    rts, ry = parse_release(rd.get("date"))
    with con:
        con.execute("INSERT OR REPLACE INTO appdetails VALUES (?,?,?,?)",
                    (appid, int(ok), json.dumps(d) if ok else None, int(time.time())))
        if ok:
            con.execute("INSERT OR REPLACE INTO games VALUES (?,?,?,?,?,?,?)",
                        (appid, d.get("name"), d.get("type"), int(bool(rd.get("coming_soon"))),
                         rd.get("date"), rts, ry))


def walk_tier(order, fetched, elig, n):
    """Go along `order`; return (picked per stratum, index of first unfetched appid or None)."""
    cells = {s: [] for s in STRATA}
    for i, a in enumerate(order):
        if all(len(v) >= n for v in cells.values()):
            return cells, None
        if a not in fetched:
            return cells, i
        s = elig.get(a)
        if s and len(cells[s]) < n:
            cells[s].append(a)
    return cells, None


def step_details(con, args):
    left = counts_pending(con)
    if left:
        sys.exit(f"`counts` not finished: {left:,} games pending")
    with con:
        con.execute("DELETE FROM appdetails WHERE success = -1")             # retry failures
    fetched = {a for (a,) in con.execute("SELECT appid FROM appdetails")}
    budget = args.limit or float("inf")
    for a in forced_appids(con):
        if a not in fetched and budget > 0:
            fetch_details(con, a)
            fetched.add(a)
            budget -= 1
    elig = eligible_map(con)
    for tier in reversed(range(len(TIERS))):
        order = tier_order(con, tier, args.seed)
        cells, i = walk_tier(order, fetched, elig, args.n)
        bar = tqdm(total=len(order), initial=i if i is not None else len(order),
                   desc=f"appdetails tier {tier}")
        while i is not None and budget > 0:
            fetch_details(con, order[i])
            fetched.add(order[i])
            budget -= 1
            elig.update(eligible_one(con, order[i]))
            cells, j = walk_tier(order, fetched, elig, args.n)
            bar.update((j if j is not None else len(order)) - i)
            i = j
        bar.close()
        if budget <= 0:
            return
    errs = con.execute("SELECT COUNT(*) FROM appdetails WHERE success = -1").fetchone()[0]
    if errs:
        print(f"{errs:,} appdetails requests failed; rerun `details` to retry them")


# ---------------------------------------------------------------- sample
def step_sample(con, args):
    if con.execute("SELECT COUNT(*) FROM sample").fetchone()[0] and not args.resample:
        print("sample exists; use --resample to redo it")
        return
    errs = con.execute("SELECT COUNT(*) FROM appdetails WHERE success = -1").fetchone()[0]
    if errs:
        print(f"  WARNING: {errs} appdetails requests failed - for a clean sample, "
              f"rerun `details`, then `sample --resample`")
    fetched = {a for (a,) in con.execute("SELECT appid FROM appdetails")}
    elig = eligible_map(con)
    picked, have = [], set()
    for tier in range(len(TIERS)):
        cells, i = walk_tier(tier_order(con, tier, args.seed), fetched, elig, args.n)
        if i is not None:
            print(f"  WARNING: tier {tier} details incomplete - run `details` first")
        for s, ids in cells.items():
            picked += [(a, s, tier, 0) for a in ids]
            have.update(ids)
    for a in forced_appids(con):
        if a in elig and a not in have:
            total = con.execute("SELECT total FROM review_counts WHERE appid=?", (a,)).fetchone()[0]
            picked.append((a, elig[a], tier_of(total), 1))
    with con:
        con.execute("DELETE FROM sample")
        con.executemany("INSERT INTO sample VALUES (?,?,?,?)", picked)
    print(f"sampled {len(picked):,} games")


# ---------------------------------------------------------------- reviews
def slices_for(release_ts, release_year, total, cap):
    """Spread a game's review cap across years (+ a launch window) so the
    newest-first API doesn't give us only recent reviews. All inside the study window."""
    if total <= cap:
        return [("all", START_TS, END_TS - 1, cap)]
    sl = []
    if release_year >= 2014 and release_ts and release_ts < END_TS:
        sl.append(("launch90", release_ts, min(release_ts + LAUNCH_DAYS * 86400, END_TS) - 1))
    for y in range(max(2014, release_year), 2027):
        s = ts(f"{y}-01-01")
        e = min(ts(f"{y + 1}-01-01"), END_TS) - 1
        if s <= e:
            sl.append((str(y), s, e))
    quota = math.ceil(cap / len(sl))
    return [(label, s, e, quota) for label, s, e in sl]


def review_row(appid, label, rv):
    a = rv.get("author", {}) or {}
    b = lambda x: None if x is None else int(bool(x))
    return (str(rv["recommendationid"]), appid, label, b(rv.get("voted_up")),
            rv.get("timestamp_created"), rv.get("timestamp_updated"),
            a.get("playtime_at_review"), a.get("playtime_forever"), a.get("num_reviews"),
            b(rv.get("written_during_early_access")), b(rv.get("refunded")),
            b(rv.get("steam_purchase")), b(rv.get("received_for_free")),
            rv.get("votes_up"), rv.get("votes_funny"),
            float(rv.get("weighted_vote_score") or 0), rv.get("comment_count"),
            rv.get("review", ""))


def fetch_slice(item):
    """Page through one (game, slice) until its quota is met. Returns rows + final cursor,
    or rows=None if a request kept failing (the slice stays pending)."""
    appid, label, s, e, quota, cursor, n = item
    rows = []
    try:
        while True:
            data = get_json("reviews", GETREVIEWS, review_query(appid, s, e, 100, cursor))
            r = unwrap(data) if data is not None else {}
            batch = [x for x in (r.get("reviews") or []) if s <= (x.get("timestamp_created") or 0) <= e]
            rows += [review_row(appid, label, x) for x in batch]
            nxt = r.get("cursor")
            if not batch or not nxt or nxt == cursor or n + len(rows) >= quota:
                return appid, label, rows[: max(0, quota - n)], nxt or cursor
            cursor = nxt
    except RuntimeError as err:
        tqdm.write(f"  reviews: skipped {appid}/{label} ({err})")
        return appid, label, None, cursor


def step_reviews(con, args):
    games = con.execute(
        """SELECT s.appid, s.tier, g.release_ts, g.release_year, c.total
           FROM sample s JOIN games g USING (appid) JOIN review_counts c USING (appid)
           ORDER BY s.appid""").fetchall()
    with con:
        for appid, tier, rts, ry, total in games:
            for label, s, e, q in slices_for(rts, ry, total, REVIEW_CAPS[tier]):
                con.execute("""INSERT OR IGNORE INTO review_progress
                               (appid, slice, start_ts, end_ts, quota, cursor)
                               VALUES (?,?,?,?,?,'*')""", (appid, label, s, e, q))
    items = con.execute(
        """SELECT appid, slice, start_ts, end_ts, quota, cursor, n FROM review_progress
           WHERE done=0 ORDER BY appid, slice""").fetchall()
    if args.limit:
        items = items[:args.limit]
    failed = [0]

    def write(res):
        appid, label, rows, cursor = res
        if rows is None:
            failed[0] += 1
            return
        with con:
            before = con.total_changes
            con.executemany(f"INSERT OR IGNORE INTO reviews VALUES ({','.join('?' * 18)})", rows)
            added = con.total_changes - before
            con.execute("""UPDATE review_progress SET cursor=?, n=n+?, done=1
                           WHERE appid=? AND slice=?""", (cursor, added, appid, label))

    run_pool(fetch_slice, items, args.workers, "review slices", write)
    if failed[0]:
        print(f"{failed[0]:,} slices failed; rerun `reviews` to retry them")


# ---------------------------------------------------------------- case study
def step_case(con, args):
    """Every English review for the forced case-study games (Big Walk): the whole study window
    (slice 'case') plus everything after it up to today (slice 'case_post'), because Big Walk's
    AI disclosure and review bomb came after the window closed. Reviews already collected keep
    their original slice; the main analysis leaves 'case' and 'case_post' rows out."""
    ids = forced_appids(con)
    now = int(time.time())
    with con:
        for a in ids:
            con.execute("""INSERT OR IGNORE INTO review_progress
                           (appid, slice, start_ts, end_ts, quota, cursor)
                           VALUES (?, 'case', ?, ?, ?, '*')""", (a, START_TS, END_TS - 1, 10 ** 9))
            con.execute("""INSERT OR IGNORE INTO review_progress
                           (appid, slice, start_ts, end_ts, quota, cursor)
                           VALUES (?, 'case_post', ?, ?, ?, '*')""", (a, END_TS, now, 10 ** 9))
    items = con.execute("""SELECT appid, slice, start_ts, end_ts, quota, cursor, n
                            FROM review_progress WHERE slice IN ('case', 'case_post') AND done = 0""").fetchall()
    if not items:
        print("case-study reviews already complete")
        return
    print("pulling every review for the case-study games (a few minutes, no progress bar)...")

    def write(res):
        appid, label, rows, cursor = res
        if rows is None:
            print(f"  {appid}/{label}: failed - rerun `case`")
            return
        with con:
            before = con.total_changes
            con.executemany(f"INSERT OR IGNORE INTO reviews VALUES ({','.join('?' * 18)})", rows)
            added = con.total_changes - before
            con.execute("""UPDATE review_progress SET cursor=?, n=n+?, done=1
                           WHERE appid=? AND slice=?""", (cursor, added, appid, label))
        print(f"  {appid}/{label}: {len(rows):,} reviews fetched, {added:,} new")

    run_pool(fetch_slice, items, 1, "case study", write)


# ---------------------------------------------------------------- tags
def step_tags(con, args):
    rows = [a for (a,) in con.execute(
        "SELECT appid FROM sample WHERE appid NOT IN (SELECT appid FROM tags) ORDER BY appid")]
    if args.limit:
        rows = rows[:args.limit]
    for appid in tqdm(rows, desc="tags"):
        try:
            data = get_json("steamspy", SPY, {"request": "appdetails", "appid": appid})
        except RuntimeError as e:
            tqdm.write(f"  tags: skipped {appid} ({e}); rerun `tags` to retry")
            continue
        tags = data.get("tags", {}) if isinstance(data, dict) else {}
        with con:
            con.execute("INSERT OR REPLACE INTO tags VALUES (?,?,?)",
                        (appid, json.dumps(tags), int(time.time())))


# ---------------------------------------------------------------- report
def step_report(con, args):
    one = lambda sql, *p: con.execute(sql, p).fetchone()[0] or 0
    line = lambda label, n, note="": print(f"  {label:<50}{n:>10,}  {note}")

    print("\nFILTER FUNNEL")
    total = one("SELECT COUNT(*) FROM steam_apps")
    line("Steam apps listed as games", total,
         "" if meta_get(con, "applist_done") == "1" else "(applist incomplete)")
    summ = one("SELECT COUNT(*) FROM store_summary")
    if summ < total:
        line("  (store summary still pending)", total - summ)
    line("  not on the store (hidden/removed)", one("SELECT COUNT(*) FROM store_summary WHERE found=0"))
    line(f"  dropped: < {PREFILTER} all-time reviews (store summary)",
         one("SELECT COUNT(*) FROM store_summary WHERE found=1 AND review_count < ?", PREFILTER))
    line(f">= {PREFILTER} all-time reviews: English count needed",
         one("SELECT COUNT(*) FROM store_summary WHERE review_count >= ?", PREFILTER))
    if summ >= total:
        pend = counts_pending(con)
        if pend:
            line("  (review counts still pending)", pend)
    line("review counts fetched", one("SELECT COUNT(*) FROM review_counts"))
    errs = one("SELECT COUNT(*) FROM review_counts WHERE score_desc='error'")
    if errs:
        line("  (requests failed - rerun `counts` to retry)", errs)
    low = one("""SELECT COUNT(*) FROM review_counts
                 WHERE COALESCE(total,0) < ? AND COALESCE(score_desc,'') != 'error'""", MIN_REVIEWS)
    line(f"  dropped: < {MIN_REVIEWS} English reviews in window", low)
    cand = one("SELECT COUNT(*) FROM review_counts WHERE total >= ?", MIN_REVIEWS)
    line(f">= {MIN_REVIEWS} English reviews in window", cand)

    hdr = ["50-499", "500-4,999", "5k-49,999", "50k+"]
    if cand:
        print("\nAPPDETAILS BY TIER (each tier in random order until every year has N)")
        fetched = {a for (a,) in con.execute("SELECT appid FROM appdetails")}
        for t in range(len(TIERS)):
            order = tier_order(con, t, args.seed)
            line(f"  tier {hdr[t]}: fetched", sum(1 for a in order if a in fetched), f"of {len(order):,}")
        errs = one("SELECT COUNT(*) FROM appdetails WHERE success=-1")
        if errs:
            line("  (requests failed - rerun `details` to retry)", errs)
        line("  dropped: appdetails failed (delisted/region)", one("SELECT COUNT(*) FROM appdetails WHERE success=0"))
        for typ, n in con.execute("SELECT type, COUNT(*) FROM games WHERE type != 'game' GROUP BY type ORDER BY 2 DESC"):
            line(f"  dropped: type = {typ}", n)
        line("  dropped: coming soon", one("SELECT COUNT(*) FROM games WHERE type='game' AND coming_soon=1"))
        line("  dropped: unparseable release date",
             one("SELECT COUNT(*) FROM games WHERE type='game' AND coming_soon=0 AND release_year IS NULL"))
        line("  dropped: release year > 2026",
             one("SELECT COUNT(*) FROM games WHERE type='game' AND coming_soon=0 AND release_year > 2026"))

    elig = eligible_map(con)
    if elig:
        tiers = {a: tier_of(t) for a, t in con.execute(
            "SELECT appid, total FROM review_counts WHERE total >= ?", (MIN_REVIEWS,))}
        grid = {}
        for a, s in elig.items():
            if a in tiers:
                grid[(s, tiers[a])] = grid.get((s, tiers[a]), 0) + 1
        print(f"\nELIGIBLE GAMES FOUND, STRATUM x TIER (small tiers partial by design)\n  {'stratum':<8}"
              + "".join(f"{h:>11}" for h in hdr) + f"{'total':>9}")
        for s in STRATA:
            row = [grid.get((s, t), 0) for t in range(4)]
            print(f"  {s:<8}" + "".join(f"{v:>11,}" for v in row) + f"{sum(row):>9,}")

    si = one("SELECT COUNT(*) FROM store_info")
    if si:
        print(f"\nSTUDIO INFO: {si:,}/{total:,} games looked up, "
              f"{one("SELECT COUNT(*) FROM store_info WHERE found=1 AND developers != '[]'"):,} with a developer, "
              f"{one("SELECT COUNT(*) FROM store_info WHERE franchises != '[]' AND franchises IS NOT NULL"):,} in a franchise")

    ns = one("SELECT COUNT(*) FROM sample")
    if ns:
        print(f"\nSAMPLE: {ns:,} games ({one('SELECT COUNT(*) FROM sample WHERE forced=1')} forced)")
        in_s = "appid IN (SELECT appid FROM sample)"
        done = one(f"SELECT COUNT(DISTINCT appid) FROM review_progress WHERE {in_s} AND appid NOT IN "
                   "(SELECT appid FROM review_progress WHERE done=0)")
        print(f"  reviews: {one(f'SELECT COUNT(*) FROM reviews WHERE {in_s}'):,} collected, "
              f"{done:,}/{ns:,} games complete, "
              f"{one(f'SELECT COUNT(*) FROM review_progress WHERE done=0 AND {in_s}'):,} slices pending")
        print(f"  tags:    {one(f'SELECT COUNT(*) FROM tags WHERE {in_s}'):,}/{ns:,}")
    print()


# ---------------------------------------------------------------- main
STEPS = {"applist": step_applist, "summary": step_summary, "studio": step_studio, "counts": step_counts, "details": step_details,
         "sample": step_sample, "reviews": step_reviews, "case": step_case, "tags": step_tags, "report": step_report}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["probe"] + list(STEPS) + ["all"])
    ap.add_argument("--db", default="data/raw/cache.db")
    ap.add_argument("--n", type=int, default=25)
    ap.add_argument("--seed", type=int, default=6140)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--resample", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--refetch", action="store_true")
    args = ap.parse_args()

    con = connect(args.db)
    if args.step == "probe":
        order = [step_probe]
    elif args.step == "all":
        order = [step_probe] + list(STEPS.values())
    else:
        order = [STEPS[args.step]]
    try:
        for fn in order:
            fn(con, args)
    except KeyboardInterrupt:
        STOP.set()
        print("\nStopped. Progress is saved - rerun the same command to resume.")
        sys.exit(130)
    finally:
        con.close()


if __name__ == "__main__":
    main()