"""
clean.py - turn data/raw/cache.db into model-ready tables in data/processed/.

    python clean.py            # writes the three tables below and prints a summary

Outputs (parquet):
    reviews.parquet  one row per review of a sampled game: cleaned text, word count,
                     text_ok flag, review-level features, and the game's stratum/tier.
                     in_sample = False marks extra case-study reviews (slices 'case' and
                     'case_post', the latter after the study window);
                     leave those out of everything except the Big Walk case study
    games.parquet    one row per sampled game: store features, studio features,
                     SteamSpy tags, review counts
    cells.parquet    one row per (stratum, tier): estimated pool size and games sampled,
                     for re-weighting to the whole eligible pool

Text rules:
    - BBCode tags ([b], [h1], [url=...], [spoiler] ...) and URLs are removed
    - text_ok = 3+ words AND at least half of the non-space characters are letters
      (keeps ASCII art and emoji walls out of the theme model)
    - is_template flags Steam's checkbox-template reviews (e.g. "☑ Good  ☐ Bad");
      they stay text_ok, so the analysis can decide what to do with them
"""
import argparse
import json
import re
import sqlite3
import time
from pathlib import Path

import numpy as np
import pandas as pd

from collect import END_TS, LAUNCH_DAYS, START_TS, STRATA, TIERS, tier_of

MIN_WORDS = 3
MIN_ALPHA = 0.5
TOP_TAGS = 20
TIER_LABELS = ["50-499", "500-4,999", "5k-49,999", "50k+"]

BBCODE = re.compile(r"\[/?[a-zA-Z0-9*]+(?:=[^\]]*)?\]")
URL = re.compile(r"https?://\S+|www\.\S+")
SPACE = re.compile(r"\s+")
TEMPLATE = re.compile("[☐☑☒✅❌✔✖✓✗]")   # ☐ ☑ ☒ ✅ ❌ ✔ ✖ ✓ ✗


# ---------------------------------------------------------------- helpers
def load_json(s, default):
    if s is None:
        return default
    try:
        v = json.loads(s)
    except (TypeError, ValueError):
        return default
    return default if v is None else v


def studio_key(people_json):
    """Primary developer/publisher -> stable key (Steam creator ID if present, else name)."""
    lst = load_json(people_json, [])
    if not lst:
        return None
    p = lst[0]
    if p.get("id"):
        return f"id:{p['id']}"
    name = (p.get("name") or "").strip().lower()
    return f"name:{name}" if name else None


def first_name(people_json):
    lst = load_json(people_json, [])
    return (lst[0].get("name") if lst else None)


def count_languages(html):
    """'English<strong>*</strong>, French<br><strong>*</strong>languages with full audio support' -> 2"""
    if not html:
        return np.nan
    s = re.split(r"<br", html, maxsplit=1)[0]
    s = re.sub(r"<[^>]+>", "", s).replace("*", "")
    return len([x for x in s.split(",") if x.strip()])


def descriptions(lst):
    return [x.get("description") for x in (lst or []) if isinstance(x, dict) and x.get("description")]


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


# ---------------------------------------------------------------- games
def build_games(con):
    g = pd.read_sql(
        """SELECT s.appid, s.stratum, s.tier, s.forced, g.name, g.release_raw, g.release_ts,
                  g.release_year, c.total AS en_reviews_window, c.positive AS en_pos_window,
                  c.negative AS en_neg_window, d.body
           FROM sample s JOIN games g USING (appid) JOIN review_counts c USING (appid)
           JOIN appdetails d USING (appid) ORDER BY s.appid""", con)
    g["tier_label"] = g["tier"].map(dict(enumerate(TIER_LABELS)))
    g["log_en_reviews"] = np.log10(g["en_reviews_window"])
    g["pos_rate_window"] = g["en_pos_window"] / g["en_reviews_window"]

    keys_seen = set()
    rows = []
    for body in g.pop("body"):
        b = load_json(body, {})
        keys_seen.update(b)
        genres = descriptions(b.get("genres"))
        cats = descriptions(b.get("categories"))
        po = b.get("price_overview") or {}
        is_free = bool(b.get("is_free"))
        price = 0.0 if is_free else (po.get("initial") / 100 if po.get("initial") is not None else np.nan)
        plat = b.get("platforms") or {}
        try:
            age = int(b.get("required_age") or 0)
        except (TypeError, ValueError):
            age = np.nan
        rows.append({
            "genres": json.dumps(genres),
            "categories": json.dumps(cats),
            "is_free": is_free,
            "price_usd": price,
            "early_access": "Early Access" in genres,
            "single_player": "Single-player" in cats,
            "multiplayer": any(c in ("Multi-player", "MMO") or "PvP" in c or "Co-op" in c for c in cats),
            "coop": any("Co-op" in c for c in cats),
            "pvp": any("PvP" in c for c in cats),
            "n_languages": count_languages(b.get("supported_languages")),
            "dlc_count": len(b.get("dlc") or []),
            "achievements": (b.get("achievements") or {}).get("total", 0),
            "metacritic": (b.get("metacritic") or {}).get("score", np.nan),
            "required_age": age,
            "controller_support": b.get("controller_support"),
            "mac": bool(plat.get("mac")),
            "linux": bool(plat.get("linux")),
        })
    g = pd.concat([g, pd.DataFrame(rows)], axis=1)

    # multi-hot official genres
    all_genres = sorted({x for s in g["genres"] for x in json.loads(s)})
    for gen in all_genres:
        g[f"genre_{slug(gen)}"] = g["genres"].map(lambda s, gen=gen: gen in json.loads(s))

    # SteamSpy tags, strongest first
    tags = dict(con.execute("SELECT appid, body FROM tags").fetchall())
    def top_tags(a):
        t = load_json(tags.get(a), {})
        if isinstance(t, dict):
            return [k for k, _ in sorted(t.items(), key=lambda kv: -kv[1])][:TOP_TAGS]
        return []
    g["tags_top"] = g["appid"].map(lambda a: json.dumps(top_tags(a)))
    g["n_tags"] = g["tags_top"].map(lambda s: len(json.loads(s)))
    return g, keys_seen


def add_studio(con, g):
    """Studio features computed over every game on Steam (store_info), not just the sample."""
    si = pd.read_sql("""SELECT appid, developers, publishers, franchises, steam_release_ts
                        FROM store_info WHERE found = 1""", con)
    si["dev"] = si["developers"].map(studio_key)
    si["pub"] = si["publishers"].map(studio_key)
    si["franchise"] = si["franchises"].map(lambda s: (load_json(s, []) or [None])[0])
    now = int(time.time())
    rel = si[si["steam_release_ts"].notna() & (si["steam_release_ts"] <= now)]

    pub_titles = rel.groupby("pub").size()
    dev_dates = {k: np.sort(v.to_numpy()) for k, v in rel.groupby("dev")["steam_release_ts"]}
    fr_dates = {k: np.sort(v.to_numpy()) for k, v in rel.groupby("franchise")["steam_release_ts"]}

    mine = si.set_index("appid").reindex(g["appid"])
    g["developer"] = mine["developers"].map(first_name).to_numpy()
    g["publisher"] = mine["publishers"].map(first_name).to_numpy()
    g["franchise"] = mine["franchise"].to_numpy()
    dev, pub, fr = mine["dev"].to_numpy(), mine["pub"].to_numpy(), mine["franchise"].to_numpy()
    ts = mine["steam_release_ts"].to_numpy()

    def prior(dates, key, t):
        if key is None or key not in dates or t is None or np.isnan(t):
            return np.nan
        return int(np.searchsorted(dates[key], t, side="left"))

    g["publisher_titles"] = [pub_titles.get(p, np.nan) if p else np.nan for p in pub]
    g["dev_prior_releases"] = [prior(dev_dates, d, t) for d, t in zip(dev, ts)]
    g["self_published"] = [bool(d) and d == p for d, p in zip(dev, pub)]
    g["in_franchise"] = [f is not None and isinstance(f, str) for f in fr]
    g["franchise_prior"] = [prior(fr_dates, f, t) if isinstance(f, str) else 0 for f, t in zip(fr, ts)]
    g["is_sequel"] = g["franchise_prior"].fillna(0) > 0
    return g


# ---------------------------------------------------------------- reviews
def build_reviews(con, g):
    r = pd.read_sql("""SELECT r.* FROM reviews r JOIN sample s USING (appid)""", con)
    n_raw = len(r)
    case = r["slice"].isin(["case", "case_post"])
    in_window = (r["timestamp_created"] >= START_TS) & (r["timestamp_created"] < END_TS)
    r = r[case | in_window].copy()                  # case-study rows may run past the window

    text = r.pop("review").fillna("")
    text = text.str.replace(BBCODE, " ", regex=True).str.replace(URL, " ", regex=True)
    text = text.str.replace(SPACE, " ", regex=True).str.strip()
    r["text"] = text
    r["n_words"] = text.str.split().str.len().fillna(0).astype(int)
    r["n_chars"] = text.str.len()
    nonspace = text.str.count(r"\S").clip(lower=1)
    r["alpha_ratio"] = text.str.count(r"[A-Za-z]") / nonspace
    r["is_template"] = text.str.contains(TEMPLATE)
    r["text_ok"] = (r["n_words"] >= MIN_WORDS) & (r["alpha_ratio"] >= MIN_ALPHA)
    r["in_sample"] = ~r["slice"].isin(["case", "case_post"])

    r["created_year"] = pd.to_datetime(r["timestamp_created"], unit="s", utc=True).dt.year
    r["playtime_at_review_h"] = r["playtime_at_review"] / 60
    r["playtime_forever_h"] = r["playtime_forever"] / 60

    gi = g.set_index("appid")
    r["stratum"] = r["appid"].map(gi["stratum"])
    r["tier"] = r["appid"].map(gi["tier"])
    r["forced"] = r["appid"].map(gi["forced"])
    rel = r["appid"].map(gi["release_ts"])
    r["days_since_release"] = (r["timestamp_created"] - rel) / 86400
    r["in_launch90"] = (r["days_since_release"] >= 0) & (r["days_since_release"] < LAUNCH_DAYS)
    return r.reset_index(drop=True), n_raw


# ---------------------------------------------------------------- cells
def build_cells(con, g):
    """Estimated pool size per (stratum, tier) for re-weighting. Each tier's candidate count is
    known exactly. If every candidate in a tier was looked up, cell sizes are exact; otherwise the
    stratum shares come from the games looked up, which are a uniform random prefix of the tier
    (forced games left out of the shares)."""
    forced = {a for (a,) in con.execute("SELECT appid FROM sample WHERE forced = 1")}
    fetched = {a for (a,) in con.execute("SELECT appid FROM appdetails")}
    years = dict(con.execute("""SELECT appid, release_year FROM games
                                WHERE type='game' AND coming_soon=0 AND release_year IS NOT NULL"""))
    strat = {a: (str(y) if y >= 2014 else "legacy") for a, y in years.items() if y <= 2026}
    totals = dict(con.execute("SELECT appid, total FROM review_counts WHERE total >= 50"))
    out = []
    for t in range(len(TIERS)):
        cand = [a for a, n in totals.items() if tier_of(n) == t]
        exact = all(a in fetched for a in cand)
        base = cand if exact else [a for a in cand if a in fetched and a not in forced]
        for s in STRATA:
            k = sum(1 for a in base if strat.get(a) == s)
            pool = k if exact else (len(cand) * k / len(base) if base else np.nan)
            n = int(((g["stratum"] == s) & (g["tier"] == t) & (g["forced"] == 0)).sum())
            out.append({"stratum": s, "tier": t, "tier_label": TIER_LABELS[t],
                        "pool_est": pool, "pool_exact": exact, "sampled": n,
                        "weight": pool / n if n else np.nan})
    return pd.DataFrame(out)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/raw/cache.db")
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(args.db)

    g, keys_seen = build_games(con)
    g = add_studio(con, g)
    r, n_raw = build_reviews(con, g)

    per = r[r["in_sample"]].groupby("appid").agg(n_reviews=("voted_up", "size"), n_positive=("voted_up", "sum"),
                                 n_text_ok=("text_ok", "sum"))
    g = g.join(per, on="appid")
    g["pos_rate_sample"] = g["n_positive"] / g["n_reviews"]
    cells = build_cells(con, g)

    r.to_parquet(out / "reviews.parquet", index=False)
    n_window = len(r)
    case = r[~r["in_sample"]]
    r = r[r["in_sample"]]                                   # summary below: main sample only
    g.to_parquet(out / "games.parquet", index=False)
    cells.to_parquet(out / "cells.parquet", index=False)

    # ------------------------------------------------------------ summary
    pct = lambda x: f"{x:.1%}"
    print("\nREVIEWS")
    print(f"  rows (main sample)           {len(r):>9,}   (outside window, dropped: {n_raw - n_window:,}; "
          f"extra case-study rows: {len(case):,})")
    print(f"  text_ok (3+ words, letters)  {int(r['text_ok'].sum()):>9,}   {pct(r['text_ok'].mean())}")
    print(f"    under 3 words              {int((r['n_words'] < MIN_WORDS).sum()):>9,}")
    print(f"    3+ words but mostly symbols{int(((r['n_words'] >= MIN_WORDS) & (r['alpha_ratio'] < MIN_ALPHA)).sum()):>9,}")
    print(f"  checkbox templates           {int(r['is_template'].sum()):>9,}   {pct(r['is_template'].mean())}")
    print(f"  positive                     {pct(r['voted_up'].mean())}")
    print(f"  median words: positive {r.loc[r.voted_up == 1, 'n_words'].median():.0f}, "
          f"negative {r.loc[r.voted_up == 0, 'n_words'].median():.0f}")
    print(f"  written in early access      {pct(r['written_during_early_access'].mean())}")
    print(f"  refunded                     {pct(r['refunded'].mean())}")

    print("\nGAMES")
    print(f"  rows                         {len(g):>9,}")
    for col in ["price_usd", "n_languages", "metacritic", "developer", "publisher_titles", "dev_prior_releases"]:
        print(f"  missing {col:<21}{int(g[col].isna().sum()):>9,}")
    print(f"  free to play                 {pct(g['is_free'].mean())}")
    print(f"  early access (now)           {pct(g['early_access'].mean())}")
    print(f"  self-published               {pct(g['self_published'].mean())}")
    print(f"  in a Steam franchise         {pct(g['in_franchise'].mean())}   sequels: {pct(g['is_sequel'].mean())}")
    print(f"  median publisher titles      {g['publisher_titles'].median():.0f}")
    print(f"  median dev prior releases    {g['dev_prior_releases'].median():.0f}")
    print(f"  genres                       {len([c for c in g if c.startswith('genre_')])}")
    print(f"  positive rate, full window (median game): {g['pos_rate_window'].median():.0%}")
    big_walk = g[g["name"].str.lower() == "big walk"]
    if len(big_walk):
        bw = big_walk.iloc[0]
        print(f"  Big Walk: appid {bw.appid}, {bw.stratum}, tier {bw.tier_label}, "
              f"{int(bw.en_reviews_window):,} English reviews in window ({bw.pos_rate_window:.0%} positive), "
              f"{int(bw.n_reviews)} in sample")
        allbw = pd.concat([r[r.appid == bw.appid], case[case.appid == bw.appid]])
        if len(case):
            post = (allbw["timestamp_created"] >= END_TS).sum()
            print(f"  Big Walk case-study reviews stored: {len(allbw):,} ({post:,} after the study window)")

    print("\nCELLS (estimated pool / sampled)")
    piv = cells.pivot(index="stratum", columns="tier_label", values="pool_est").reindex(STRATA)[TIER_LABELS]
    print(piv.round(0).astype("Int64").to_string())
    print("\nappdetails fields seen:", ", ".join(sorted(keys_seen)))
    print(f"\nwrote {out / 'reviews.parquet'}, {out / 'games.parquet'}, {out / 'cells.parquet'}")


if __name__ == "__main__":
    main()