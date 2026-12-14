"""
analyze.py - everything after the theme model: RQ2 prevalence, RQ3 regression, rankings,
Big Walk case study, and hand-label validation.

    python analyze.py run --k 15                # all analyses (about 2 min)
    python analyze.py run --k 15 --families     # same, on theme families (sums of theme
                                                #   probabilities, from results/theme_families_*.csv)
    python analyze.py run --k 15 --families --strict   # robustness: regression only, on reviews
                                                #   with 1+ hour played, bought on Steam, not
                                                #   gifted, and not mainly "Verdicts & style"
    python analyze.py validate-sample --k 15    # 200 random reviews to hand-label
    python analyze.py validate-score --k 15     # agreement after you fill in your labels

Options: --model (default all-mpnet-base-v2), --boot B (bootstrap resamples, default 30)

Inputs: data/processed/{reviews,games}.parquet, the embeddings' ids.parquet, and
data/processed/themes/<model>/k<K>/probs.npy from `themes.py fit`. Theme names come from
results/theme_labels_<model>_k<K>.csv (blank labels show as T<n>).

Outputs (results/, figures/), all tagged <model>_k<K>:
    analysis_*.md          summary of every number below, for the report
    prevalence_year/genre/tier_*.csv + figures   RQ2: how common each theme is
    predictive_*.csv       held-out accuracy / AUC / log loss (split by game), 4 models
    coef_*.csv + figure    RQ3: theme coefficients with game-bootstrap 95% CIs
    coef_period_*.csv + figure   RQ3 over time: one model per review period
    rankings_*.csv/.md     most enjoyed / most suffered games per release year
    bigwalk_daily_*.csv, bigwalk_*.png, bigwalk_themes_*.csv   case study

Method notes:
  - Main analysis uses main-sample reviews with text (in_sample & text_ok) only.
  - Logistic regression: L2 (MAP with a Gaussian prior), C chosen by 3-fold CV grouped by
    game. All K theme probabilities go in with an unpenalized intercept; because they sum
    to 1, the L2 penalty centres them, so each theme coefficient is its log-odds effect
    relative to the average theme.
  - Held-out evaluation: 20% of games held out entirely (no game in both train and test).
  - CIs: resample games with replacement (cluster bootstrap) and refit.
  - Rankings: beta-binomial empirical Bayes; prior Beta(a, b) fit by maximizing the marginal
    likelihood over all randomly sampled games, using each game's full English review counts
    in the window; games ranked within release year by posterior mean.
"""
import argparse
import json
import re
import time
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import optimize, stats
from scipy.special import betaln
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, cohen_kappa_score, log_loss, roc_auc_score
from sklearn.model_selection import GroupKFold, GroupShuffleSplit
from sklearn.neural_network import MLPClassifier

warnings.filterwarnings("ignore", category=FutureWarning)     # sklearn 1.10 renamed C -> alpha
warnings.filterwarnings("ignore", category=UserWarning)

SEED = 6140
DATA = Path("data/processed")
RES, FIG = Path("results"), Path("figures")
PERIODS = [(2014, 2016), (2017, 2019), (2020, 2022), (2023, 2026)]
DISCLOSURE = pd.Timestamp("2026-11-09", tz="UTC")       # House House FAQ update; reviews hit Nov 10-11
STYLE_FAMILY = "Verdicts & style"
AI_WORDS = re.compile(r"\b(ai|a\.i\.|llms?|chat ?gpt|claude|generative|gen ?ai|ai[- ]generated|slop)\b", re.I)

CONT = ["playtime_log", "words_log", "author_reviews_log", "popularity_log", "price_log",
        "publisher_titles_log", "dev_prior_log", "languages_log"]
BIN = ["ea_review", "free_copy", "is_free", "early_access", "single_player", "multiplayer",
       "self_published", "is_sequel"]


# ---------------------------------------------------------------- loading
def load(model, k, families=False):
    base = DATA / "themes" / model / f"k{k}"
    ids = pd.read_parquet(DATA / "embeddings" / model / "ids.parquet")["recommendationid"]
    probs = np.load(base / "probs.npy")
    if len(probs) != len(ids):
        raise SystemExit(f"{base}/probs.npy has {len(probs):,} rows but {len(ids):,} reviews are embedded - "
                         f"rerun `python themes.py fit --k {k} --model {model}`")
    r = pd.read_parquet(DATA / "reviews.parquet").set_index("recommendationid")
    rt = r.loc[ids].reset_index()                      # text_ok reviews, row-aligned with probs
    g = pd.read_parquet(DATA / "games.parquet")

    lab_file = RES / f"theme_labels_{model}_k{k}.csv"
    if families:                                  # collapse K theme probabilities into F families
        fam = pd.read_csv(RES / f"theme_families_{model}_k{k}.csv", encoding="utf-8")
        names = list(dict.fromkeys(fam["family"]))
        M = np.zeros((k, len(names)), dtype=np.float32)
        for t, f_ in zip(fam["theme"], fam["family"]):
            M[int(t), names.index(f_)] = 1
        if (M.sum(1) != 1).any():
            raise SystemExit(f"every theme 0..{k - 1} must appear exactly once in theme_families_{model}_k{k}.csv")
        return r, rt, probs @ M, g, {i: n for i, n in enumerate(names)}
    labels = {t: f"T{t}" for t in range(k)}
    if lab_file.exists():
        lf = pd.read_csv(lab_file, encoding="utf-8", dtype={"label": str}, keep_default_na=False)
        for t, l in zip(lf["theme"], lf["label"]):
            if str(l).strip():
                labels[int(t)] = f"{str(l).strip()} (T{int(t)})"
    return r, rt, probs, g, labels


def features(df, g):
    """Review- and game-level controls, one row per review in df."""
    gi = g.set_index("appid")
    num = lambda c: pd.to_numeric(df[c], errors="coerce").astype(float)
    f = pd.DataFrame(index=df.index)
    f["playtime_log"] = np.log1p(num("playtime_at_review_h").clip(lower=0))
    f["words_log"] = np.log1p(num("n_words"))
    f["author_reviews_log"] = np.log1p(num("author_num_reviews").clip(lower=0))
    f["ea_review"] = num("written_during_early_access").fillna(0)
    f["free_copy"] = num("received_for_free").fillna(0)
    a = df["appid"]
    f["popularity_log"] = a.map(gi["log_en_reviews"])
    f["price_log"] = np.log1p(a.map(gi["price_usd"]))
    f["publisher_titles_log"] = np.log1p(a.map(gi["publisher_titles"]))
    f["dev_prior_log"] = np.log1p(a.map(gi["dev_prior_releases"]))
    f["languages_log"] = np.log1p(a.map(gi["n_languages"]))
    for c in ["is_free", "early_access", "single_player", "multiplayer", "self_published", "is_sequel"]:
        f[c] = pd.to_numeric(a.map(gi[c]), errors="coerce").astype(float)
    genres = [c for c in g if c.startswith("genre_") and c != "genre_early_access"]
    for c in genres:
        f[c] = pd.to_numeric(a.map(gi[c]), errors="coerce").astype(float)
    for c in ["popularity_log", "price_log", "publisher_titles_log", "dev_prior_log", "languages_log"]:
        f[c] = pd.to_numeric(f[c], errors="coerce").astype(float)
    f = f.fillna(f.median(numeric_only=True)).fillna(0)
    return f, genres


def standardize(f, train_idx):
    f = f.copy()
    mu, sd = f.loc[train_idx, CONT].mean(), f.loc[train_idx, CONT].std().replace(0, 1)
    f[CONT] = (f[CONT] - mu) / sd
    return f


# ---------------------------------------------------------------- RQ2
def prevalence(m, P, g, labels, tag, out):
    k = P.shape[1]
    names = [labels[t] for t in range(k)]
    overall = P.mean(0)

    year = pd.DataFrame(P, columns=names).groupby(m["created_year"].to_numpy()).mean()
    year.to_csv(RES / f"prevalence_year_{tag}.csv")
    lift_y = year / overall
    gen_cols = [c for c in g if c.startswith("genre_")]
    gi = g.set_index("appid")
    rows = {}
    for c in gen_cols:
        mask = m["appid"].map(gi[c]).fillna(False).to_numpy().astype(bool)
        if mask.sum() >= 2000:
            rows[c.replace("genre_", "").replace("_", " ")] = P[mask].mean(0)
    genre = pd.DataFrame(rows, index=names).T
    genre.to_csv(RES / f"prevalence_genre_{tag}.csv")
    tier = pd.DataFrame(P, columns=names).groupby(m["tier"].map(
        {0: "50-499", 1: "500-4,999", 2: "5k-49,999", 3: "50k+"}).to_numpy()).mean()
    tier.to_csv(RES / f"prevalence_tier_{tag}.csv")

    for df, name, title in [(lift_y, "year", "Theme prevalence by review year (relative to overall)"),
                            (genre / overall, "genre", "Theme prevalence by official genre (relative to overall)")]:
        fig, ax = plt.subplots(figsize=(1.0 + 0.55 * len(df), 0.9 + 0.32 * k))
        im = ax.imshow(np.log2(df.T.to_numpy()), cmap="RdBu_r", vmin=-1.5, vmax=1.5, aspect="auto")
        ax.set_xticks(range(len(df)), [str(x) for x in df.index], rotation=60, ha="right", fontsize=8)
        ax.set_yticks(range(k), names, fontsize=8)
        ax.set_title(title, fontsize=10)
        cb = fig.colorbar(im, ax=ax, shrink=0.8)
        cb.set_label("log2(share / overall share)")
        fig.tight_layout()
        fig.savefig(FIG / f"prevalence_{name}_{tag}.png", dpi=150)
        plt.close(fig)

    pos = (P * m["voted_up"].to_numpy()[:, None]).sum(0) / P.sum(0)
    t = pd.DataFrame({"theme": names, "share": overall, "positive_rate": pos}).sort_values("share", ascending=False)
    t.to_csv(RES / f"theme_summary_{tag}.csv", index=False)
    out.append("## RQ2: themes\n")
    out.append("Share = average theme probability over main-sample reviews with text. "
               "% positive weights each review by its theme probability.\n")
    out.append("| Theme | Share | % positive |\n|---|---:|---:|")
    out += [f"| {r.theme} | {r.share:.1%} | {r.positive_rate:.1%} |" for r in t.itertuples()]
    out.append(f"\nFigures: `prevalence_year_{tag}.png`, `prevalence_genre_{tag}.png`. "
               f"Tables: `prevalence_year/genre/tier_{tag}.csv`.\n")


# ---------------------------------------------------------------- RQ3
def choose_c(X, y, groups, cs=(0.01, 0.1, 1.0, 10.0), n=200_000):
    rng = np.random.default_rng(SEED)
    idx = rng.choice(len(y), size=min(n, len(y)), replace=False)
    best, scores = None, {}
    for c in cs:
        ll = []
        for tr, va in GroupKFold(3).split(X[idx], y[idx], groups[idx]):
            lr = LogisticRegression(C=c, max_iter=2000).fit(X[idx][tr], y[idx][tr])
            ll.append(log_loss(y[idx][va], lr.predict_proba(X[idx][va])[:, 1]))
        scores[c] = float(np.mean(ll))
    best = min(scores, key=scores.get)
    return best, scores


def boot_coefs(X, y, groups, c, b, seed):
    rng = np.random.default_rng(seed)
    games = np.unique(groups)
    rows_by_game = pd.Series(np.arange(len(groups))).groupby(groups).apply(np.array).to_dict()
    out = []
    for _ in range(b):
        pick = rng.choice(games, size=len(games), replace=True)
        idx = np.concatenate([rows_by_game[a] for a in pick])
        out.append(LogisticRegression(C=c, max_iter=2000).fit(X[idx], y[idx]).coef_[0])
    return np.array(out)


def regression(m, P, g, labels, tag, boot, out):
    k = P.shape[1]
    tnames = [labels[t] for t in range(k)]
    f, genres = features(m, g)
    y = m["voted_up"].to_numpy().astype(int)
    groups = m["appid"].to_numpy()

    tr, te = next(GroupShuffleSplit(1, test_size=0.2, random_state=SEED).split(f, y, groups))
    fz = standardize(f, f.index[tr])
    ctrl_cols = CONT + BIN + genres
    Xc = fz[ctrl_cols].to_numpy()
    Xt = P.astype(float)
    Xa = np.hstack([Xt, Xc])
    names_all = tnames + ctrl_cols

    t0 = time.time()
    c_best, c_scores = choose_c(Xa[tr], y[tr], groups[tr])
    print(f"  C chosen by grouped CV: {c_best} ({', '.join(f'{c}: {s:.4f}' for c, s in c_scores.items())})")

    res = []
    majority = max(y[te].mean(), 1 - y[te].mean())
    for name, X in [("controls only", Xc), ("themes only", Xt), ("themes + controls", Xa)]:
        lr = LogisticRegression(C=c_best, max_iter=2000).fit(X[tr], y[tr])
        p = lr.predict_proba(X[te])[:, 1]
        res.append({"model": f"L2 logistic: {name}", "accuracy": accuracy_score(y[te], p > 0.5),
                    "auc": roc_auc_score(y[te], p), "log_loss": log_loss(y[te], p)})
    rng = np.random.default_rng(SEED)
    sub = rng.choice(tr, size=min(200_000, len(tr)), replace=False)
    mlp = MLPClassifier(hidden_layer_sizes=(64, 32), alpha=1e-4, early_stopping=True,
                        max_iter=60, random_state=SEED).fit(Xa[sub], y[sub])
    p = mlp.predict_proba(Xa[te])[:, 1]
    res.append({"model": "neural net (64-32) on themes + controls", "accuracy": accuracy_score(y[te], p > 0.5),
                "auc": roc_auc_score(y[te], p), "log_loss": log_loss(y[te], p)})
    res.append({"model": "always predict majority class", "accuracy": majority, "auc": 0.5,
                "log_loss": log_loss(y[te], np.full(len(te), y[tr].mean()))})
    pred = pd.DataFrame(res)
    pred.to_csv(RES / f"predictive_{tag}.csv", index=False)
    print(f"  predictive models done ({time.time() - t0:.0f}s)")

    # full-data fit + game bootstrap for coefficients
    fz_all = standardize(f, f.index)
    Xa_all = np.hstack([Xt, fz_all[ctrl_cols].to_numpy()])
    t0 = time.time()
    lr = LogisticRegression(C=c_best, max_iter=2000).fit(Xa_all, y)
    bs = boot_coefs(Xa_all, y, groups, c_best, boot, SEED)
    lo, hi = np.percentile(bs, [2.5, 97.5], axis=0)
    coef = pd.DataFrame({"feature": names_all, "coef": lr.coef_[0], "ci_low": lo, "ci_high": hi,
                         "odds_ratio": np.exp(lr.coef_[0]),
                         "kind": ["theme"] * k + ["control"] * len(ctrl_cols)})
    coef.to_csv(RES / f"coef_{tag}.csv", index=False)
    print(f"  coefficients + {boot} bootstrap fits ({time.time() - t0:.0f}s)")

    th = coef[coef.kind == "theme"].sort_values("coef")
    fig, ax = plt.subplots(figsize=(7, 0.9 + 0.33 * k))
    colors = np.where(th["coef"] > 0, "#2b7bba", "#c0392b")
    ax.errorbar(th["coef"], range(k), xerr=[(th["coef"] - th["ci_low"]).clip(lower=0),
                                           (th["ci_high"] - th["coef"]).clip(lower=0)],
                fmt="none", ecolor="gray", lw=1)
    ax.scatter(th["coef"], range(k), c=colors, zorder=3)
    ax.axvline(0, color="black", lw=0.8)
    ax.set_yticks(range(k), th["feature"], fontsize=8)
    ax.set_xlabel("log-odds of a positive review vs. the average theme (95% CI, game bootstrap)")
    ax.set_title("Which themes go with positive and negative reviews", fontsize=10)
    fig.tight_layout()
    fig.savefig(FIG / f"coef_{tag}.png", dpi=150)
    plt.close(fig)

    # over time: one model per review period, same C
    t0 = time.time()
    per = []
    yr = m["created_year"].to_numpy()
    for a, b_ in PERIODS:
        rows = np.flatnonzero((yr >= a) & (yr <= b_))
        if len(rows) < 5000:
            continue
        lr_p = LogisticRegression(C=c_best, max_iter=2000).fit(Xa_all[rows], y[rows])
        bsp = boot_coefs(Xa_all[rows], y[rows], groups[rows], c_best, max(10, boot // 2), SEED + a)
        lo_p, hi_p = np.percentile(bsp, [2.5, 97.5], axis=0)
        for j in range(k):
            per.append({"period": f"{a}-{b_}", "theme": tnames[j], "coef": lr_p.coef_[0][j],
                        "ci_low": lo_p[j], "ci_high": hi_p[j], "n_reviews": len(rows)})
    per = pd.DataFrame(per, columns=["period", "theme", "coef", "ci_low", "ci_high", "n_reviews"])
    per.to_csv(RES / f"coef_period_{tag}.csv", index=False)
    print(f"  per-period models ({time.time() - t0:.0f}s)")

    order = list(th["feature"])
    if per.empty:
        periods = []
    else:
        periods = list(dict.fromkeys(per["period"]))
        fig, ax = plt.subplots(figsize=(7.5, 0.9 + 0.38 * k))
        for i, pname in enumerate(periods):
            d = per[per.period == pname].set_index("theme").loc[order]
            yy = np.arange(k) + (i - (len(periods) - 1) / 2) * 0.18
            ax.errorbar(d["coef"], yy, xerr=[(d["coef"] - d["ci_low"]).clip(lower=0),
                                             (d["ci_high"] - d["coef"]).clip(lower=0)],
                        fmt="o", ms=3.5, lw=0.8, label=pname)
        ax.axvline(0, color="black", lw=0.8)
        ax.set_yticks(range(k), order, fontsize=8)
        ax.set_xlabel("log-odds of a positive review vs. the average theme")
        ax.set_title("Theme associations by review period", fontsize=10)
        ax.legend(title="reviews written", fontsize=8)
        fig.tight_layout()
        fig.savefig(FIG / f"coef_period_{tag}.png", dpi=150)
        plt.close(fig)

    out.append("## RQ3: themes and positive reviews\n")
    out.append(f"L2 logistic regression, C = {c_best} (3-fold CV grouped by game; "
               f"log loss by C: {', '.join(f'{c}: {s:.4f}' for c, s in c_scores.items())}). "
               f"Test set: {len(te):,} reviews from {len(np.unique(groups[te])):,} held-out games.\n")
    out.append("| Model | Accuracy | AUC | Log loss |\n|---|---:|---:|---:|")
    out += [f"| {r.model} | {r.accuracy:.3f} | {r.auc:.3f} | {r.log_loss:.4f} |" for r in pred.itertuples()]
    out.append("\n**Theme coefficients** (log-odds vs. the average theme; 95% CI from "
               f"{boot} game-bootstrap refits; full data):\n")
    out.append("| Theme | Coef | 95% CI | Odds ratio |\n|---|---:|---|---:|")
    for r in th.sort_values("coef", ascending=False).itertuples():
        out.append(f"| {r.feature} | {r.coef:+.2f} | [{r.ci_low:+.2f}, {r.ci_high:+.2f}] | {r.odds_ratio:.2f} |")
    ctrl = coef[coef.kind == "control"].sort_values("coef")
    out.append("\n**Controls** (continuous ones standardized: coefficient per 1 SD):\n")
    out.append("| Feature | Coef | 95% CI |\n|---|---:|---|")
    out += [f"| {r.feature} | {r.coef:+.3f} | [{r.ci_low:+.3f}, {r.ci_high:+.3f}] |" for r in ctrl.itertuples()]
    if not per.empty:
        out.append("\n**By review period** (separate model per period, same features and C):\n")
        wide = per.pivot(index="theme", columns="period", values="coef").loc[order[::-1]]
        out.append("| Theme | " + " | ".join(wide.columns) + " |\n|---|" + "---:|" * len(wide.columns))
        for t_, row in wide.iterrows():
            out.append(f"| {t_} | " + " | ".join(f"{v:+.2f}" for v in row) + " |")
    out.append(f"\nFigures: `coef_{tag}.png`, `coef_period_{tag}.png`.\n")


# ---------------------------------------------------------------- rankings
def rankings(g, tag, out):
    d = g[(g["forced"] == 0) & g["en_pos_window"].notna()]
    k_, n_ = d["en_pos_window"].to_numpy(float), d["en_reviews_window"].to_numpy(float)

    def nll(theta):
        a, b = np.exp(theta)
        return -np.sum(betaln(k_ + a, n_ - k_ + b) - betaln(a, b))
    res = optimize.minimize(nll, x0=np.log([5.0, 1.0]), method="Nelder-Mead")
    a, b = np.exp(res.x)

    g = g[g["en_pos_window"].notna()].copy()
    g["raw_rate"] = g["en_pos_window"] / g["en_reviews_window"]
    g["post_mean"] = (a + g["en_pos_window"]) / (a + b + g["en_reviews_window"])
    g["post_low5"] = stats.beta.ppf(0.05, a + g["en_pos_window"], b + g["en_reviews_window"] - g["en_pos_window"])
    g["year"] = g["stratum"]
    cols = ["year", "name", "tier_label", "en_reviews_window", "raw_rate", "post_mean", "post_low5", "forced"]
    g[cols].sort_values(["year", "post_mean"], ascending=[True, False]).to_csv(RES / f"rankings_{tag}.csv", index=False)

    md = [f"# Most enjoyed and most suffered games by release year\n",
          f"Beta prior fit by marginal likelihood over {len(d):,} randomly sampled games: "
          f"a = {a:.2f}, b = {b:.2f} (prior mean {a / (a + b):.1%}, worth {a + b:.1f} reviews). "
          "Posterior mean = (a + positive) / (a + b + total), using each game's full English review "
          "counts in the window. Rankings are among the sampled games only.\n"]
    for yr in ["legacy"] + [str(y) for y in range(2014, 2027)]:
        s = g[g["year"] == yr].sort_values("post_mean", ascending=False)
        if s.empty:
            continue
        md.append(f"\n## {yr if yr != 'legacy' else 'Before 2014'} ({len(s)} games)\n")
        md.append("| | Game | Tier | Reviews | Raw % positive | Posterior mean |\n|---|---|---|---:|---:|---:|")
        for lab, part in [("top", s.head(5)), ("bottom", s.tail(5).iloc[::-1])]:
            for r in part.itertuples():
                md.append(f"| {'enjoyed' if lab == 'top' else 'suffered'} | {r.name} | {r.tier_label} | "
                          f"{int(r.en_reviews_window):,} | {r.raw_rate:.1%} | {r.post_mean:.1%} |")
    (RES / f"rankings_{tag}.md").write_text("\n".join(md), encoding="utf-8")

    fig, ax = plt.subplots(figsize=(6, 4))
    sc = ax.scatter(g["raw_rate"], g["post_mean"], c=np.log10(g["en_reviews_window"]), s=8, cmap="viridis")
    ax.plot([0, 1], [0, 1], color="gray", lw=0.8)
    ax.set(xlabel="raw % positive", ylabel="posterior mean", title="Beta-Bernoulli shrinkage")
    fig.colorbar(sc, ax=ax).set_label("log10(English reviews in window)")
    fig.tight_layout()
    fig.savefig(FIG / f"rankings_shrinkage_{tag}.png", dpi=150)
    plt.close(fig)
    out.append("## Rankings\n")
    out.append(f"Prior Beta({a:.2f}, {b:.2f}), mean {a / (a + b):.1%}. Per-year top/bottom 5 in "
               f"`rankings_{tag}.md`; full list in `rankings_{tag}.csv`; figure `rankings_shrinkage_{tag}.png`.\n")


# ---------------------------------------------------------------- Big Walk
def big_walk(r, rt, P, g, labels, tag, out):
    bw = g[g["name"].str.lower() == "big walk"]
    if bw.empty:
        out.append("## Big Walk\n\nNot found.\n")
        return
    appid = int(bw["appid"].iloc[0])
    allr = r[r["appid"] == appid].copy()
    allr["date"] = pd.to_datetime(allr["timestamp_created"], unit="s", utc=True)
    allr["ai_mention"] = allr["text"].fillna("").str.contains(AI_WORDS)
    allr["after"] = allr["date"] >= DISCLOSURE

    day = allr.set_index("date").resample("D").agg(
        {"voted_up": ["size", "sum"], "ai_mention": "mean"})
    day.columns = ["reviews", "positive", "ai_mention_rate"]
    day["negative"] = day["reviews"] - day["positive"]
    day["pct_positive"] = day["positive"] / day["reviews"].replace(0, np.nan)
    day.to_csv(RES / f"bigwalk_daily_{tag}.csv")

    k = P.shape[1]
    mask = (rt["appid"] == appid).to_numpy()
    th = pd.DataFrame(P[mask], columns=[labels[t] for t in range(k)])
    th["after"] = (pd.to_datetime(rt.loc[mask, "timestamp_created"], unit="s", utc=True) >= DISCLOSURE).to_numpy()
    th["week"] = pd.to_datetime(rt.loc[mask, "timestamp_created"], unit="s", utc=True).dt.to_period("W").dt.start_time.to_numpy()
    ai_rate_theme = (P[mask] * allr.loc[rt.loc[mask, "recommendationid"], "ai_mention"]
                     .to_numpy()[:, None]).sum(0) / P[mask].sum(0)
    ai_theme = labels[int(np.argmax(ai_rate_theme))]
    window = th[(th["after"]) & (th["week"] < (DISCLOSURE + pd.Timedelta(days=21)).tz_localize(None))]
    before = th[~th["after"]]
    comp = pd.DataFrame({"before": before.drop(columns=["after", "week"]).mean(),
                         "first 3 weeks after": window.drop(columns=["after", "week"]).mean()})
    comp["change"] = comp["first 3 weeks after"] - comp["before"]
    comp = comp.sort_values("change")
    comp.to_csv(RES / f"bigwalk_themes_{tag}.csv")
    weekly = th.drop(columns=["after"]).groupby("week").mean()

    fig, ax = plt.subplots(3, 1, figsize=(8, 7.5), sharex=True)
    d = day[day.index >= pd.Timestamp("2026-08-01", tz="UTC")]
    ax[0].bar(d.index, d["positive"], color="#2b7bba", label="positive", width=1)
    ax[0].bar(d.index, -d["negative"], color="#c0392b", label="negative", width=1)
    ax[0].set_ylabel("reviews per day")
    ax[0].legend(fontsize=8)
    ax[1].plot(d.index, d["ai_mention_rate"] * 100, color="black")
    ax[1].set_ylabel("% mentioning AI")
    top = comp.index[[0, 1, -2, -1]]
    for col in dict.fromkeys(list(top) + [ai_theme]):
        ax[2].plot(pd.to_datetime(weekly.index), weekly[col] * 100, marker="o", ms=3, label=col)
    ax[2].set_ylabel("theme share, % (weekly)")
    ax[2].legend(fontsize=7)
    for a_ in ax:
        a_.axvline(DISCLOSURE, color="gray", ls="--", lw=1)
    ax[0].set_title("Big Walk: reviews around the AI disclosure (dashed line: 2026-11-09)", fontsize=10)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(FIG / f"bigwalk_{tag}.png", dpi=150)
    plt.close(fig)

    b, a_ = allr[~allr["after"]], allr[allr["after"]]
    a3 = a_[a_["date"] < DISCLOSURE + pd.Timedelta(days=21)]
    out.append("## Big Walk case study\n")
    out.append(f"{len(allr):,} English reviews ({len(b):,} before 2026-11-09, {len(a_):,} on or after). "
               f"% positive before: {b['voted_up'].mean():.1%}; first 3 weeks after: {a3['voted_up'].mean():.1%}. "
               f"Reviews mentioning AI: {b['ai_mention'].mean():.1%} before, {a3['ai_mention'].mean():.1%} after.\n")
    out.append(f"Theme with the highest AI-mention rate: **{ai_theme}**.\n")
    out.append("Theme shares before vs. the first 3 weeks after (reviews with text):\n")
    out.append("| Theme | Before | After | Change |\n|---|---:|---:|---:|")
    out += [f"| {t_} | {r_.before:.1%} | {r_['first 3 weeks after']:.1%} | {r_.change:+.1%} |"
            for t_, r_ in comp.iloc[::-1].iterrows()]
    peak = day["negative"].idxmax()
    out.append(f"\nMost negative reviews in one day: {int(day['negative'].max())} on {peak.date()}. "
               f"Figure `bigwalk_{tag}.png`; daily table `bigwalk_daily_{tag}.csv`.\n")


# ---------------------------------------------------------------- validation
def validate_sample(args):
    _, rt, P, g, labels = load(args.model, args.k)
    m = rt[rt["in_sample"]].reset_index(drop=True)
    Pm = P[rt["in_sample"].to_numpy()]
    rng = np.random.default_rng(SEED)
    ok = np.flatnonzero(m["n_words"].between(5, 80).to_numpy() & ~m["is_template"].to_numpy())
    pick = np.sort(rng.choice(ok, size=200, replace=False))
    names = g.set_index("appid")["name"]
    top2 = np.argsort(-Pm[pick], axis=1)[:, :2]
    s = pd.DataFrame({"recommendationid": m.loc[pick, "recommendationid"].to_numpy(),
                      "game": m.loc[pick, "appid"].map(names).to_numpy(),
                      "text": m.loc[pick, "text"].to_numpy(),
                      "your_theme": "",
                      "model_theme": [labels[t] for t in top2[:, 0]],
                      "model_second": [labels[t] for t in top2[:, 1]]})
    f = RES / f"validation_{args.model}_k{args.k}.csv"
    if f.exists():
        raise SystemExit(f"{f} exists - delete it first if you really want a new sample")
    s.to_csv(f, index=False, encoding="utf-8-sig")
    allowed = RES / f"validation_themes_{args.model}_k{args.k}.txt"
    allowed.write_text("\n".join(labels[t] for t in range(args.k)) + "\nnone of these\n", encoding="utf-8")
    print(f"wrote {f}\nFill in `your_theme` for each row BEFORE looking at the model columns (hide them in "
          f"Excel), using a name from {allowed}. Then run: python analyze.py validate-score --k {args.k}")


def validate_score(args):
    f = RES / f"validation_{args.model}_k{args.k}.csv"
    s = pd.read_csv(f, encoding="utf-8-sig")
    s = s[s["your_theme"].fillna("").astype(str).str.strip() != ""]
    # compare theme numbers, so renaming a label later doesn't break the score
    def tid(col):
        c = col.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
        out = c.str.extract(r"\bT(\d+)\)?\s*$", expand=False)
        return out.fillna(c.where(c.str.fullmatch(r"\d+"))).fillna("none")
    yours, top, second = tid(s["your_theme"]), tid(s["model_theme"]), tid(s["model_second"])
    yours = yours.where(~yours.str.fullmatch(r"\d+") | (yours.str.fullmatch(r"\d+") &
                        (pd.to_numeric(yours, errors="coerce") < args.k)), "none")   # e.g. 20 = none
    exact = (yours == top).mean()
    top2 = ((yours == top) | (yours == second)).mean()
    kappa = cohen_kappa_score(yours, top)
    none = (yours == "none").mean()
    print(f"{len(s)} labeled reviews: agreement {exact:.1%} (top theme), {top2:.1%} (top 2), "
          f"Cohen's kappa {kappa:.2f}, 'none of these' {none:.1%}")
    ff = RES / f"theme_families_{args.model}_k{args.k}.csv"
    if ff.exists():
        fam = pd.read_csv(ff, encoding="utf-8")
        fmap = {str(int(t)): f_ for t, f_ in zip(fam["theme"], fam["family"])}
        fmap["none"] = "none"
        fy, ft = yours.map(fmap), top.map(fmap)
        print(f"families: agreement {(fy == ft).mean():.1%}, Cohen's kappa {cohen_kappa_score(fy, ft):.2f}")
    ct = pd.crosstab(yours.rename("yours"), top.rename("model"))
    ct.to_csv(RES / f"validation_confusion_{args.model}_k{args.k}.csv")
    print(f"confusion table: {RES / f'validation_confusion_{args.model}_k{args.k}.csv'}")


# ---------------------------------------------------------------- strict robustness
def strict_filter(m, P, labels, args, out):
    num = lambda c: pd.to_numeric(m[c], errors="coerce")
    n0 = len(m)
    play = num("playtime_at_review_h") >= 1
    bought = num("steam_purchase").fillna(0) == 1
    gifted = num("received_for_free").fillna(0) == 1
    if args.families:
        style_idx = [i for i, n in labels.items() if n == STYLE_FAMILY]
    else:
        ff = RES / f"theme_families_{args.model}_k{args.k}.csv"
        fam = pd.read_csv(ff, encoding="utf-8") if ff.exists() else pd.DataFrame(columns=["theme", "family"])
        style_idx = [int(t) for t, f_ in zip(fam["theme"], fam["family"]) if f_ == STYLE_FAMILY]
    style = pd.Series(np.isin(P.argmax(1), style_idx), index=m.index)
    keep = play & bought & ~gifted & ~style
    out.append("## Strict subset (robustness)\n")
    out.append(f"Kept {int(keep.sum()):,} of {n0:,} reviews ({keep.mean():.0%}). Dropped (overlapping): "
               f"under 1 hour played {int((~play).sum()):,}; not a Steam purchase {int((~bought).sum()):,}; "
               f"received for free {int(gifted.sum()):,}; mainly {STYLE_FAMILY} {int(style.sum()):,}.\n")
    k = keep.to_numpy()
    return m[k].reset_index(drop=True), P[k]


def compare_to_main(tag, out):
    main_tag = tag.replace("_strict", "")
    a, b = RES / f"coef_{main_tag}.csv", RES / f"coef_{tag}.csv"
    if not a.exists():
        out.append(f"(No `coef_{main_tag}.csv` to compare with - run without --strict first.)\n")
        return
    d = pd.read_csv(a).merge(pd.read_csv(b), on="feature", suffixes=("_main", "_strict"))
    th = d[d["kind_main"] == "theme"]
    rho = stats.spearmanr(th["coef_main"], th["coef_strict"]).correlation
    same = int((np.sign(th["coef_main"]) == np.sign(th["coef_strict"])).sum())
    out.append(f"**Compared with the main run:** theme coefficients rank correlation (Spearman) {rho:.2f}; "
               f"same sign for {same} of {len(th)} themes.\n")
    out.append("| Theme | Main | Strict |\n|---|---:|---:|")
    out += [f"| {r.feature} | {r.coef_main:+.2f} | {r.coef_strict:+.2f} |"
            for r in th.sort_values("coef_main", ascending=False).itertuples()]
    print(f"  strict vs main: Spearman {rho:.2f}, same sign {same}/{len(th)}")


# ---------------------------------------------------------------- main
def run(args):
    RES.mkdir(exist_ok=True)
    FIG.mkdir(exist_ok=True)
    tag = f"{args.model}_k{args.k}" + ("_families" if args.families else "") + ("_strict" if args.strict else "")
    r, rt, P, g, labels = load(args.model, args.k, args.families)
    main = rt["in_sample"].to_numpy()
    m, Pm = rt[main].reset_index(drop=True), P[main]
    out = [f"# Analysis: {args.model}, K = {args.k}" + (" (theme families)" if args.families else "") + "\n",
           f"Main-sample reviews with text: {len(m):,} from {m['appid'].nunique():,} games; "
           f"{m['voted_up'].mean():.1%} positive.\n"]
    t0 = time.time()
    if args.strict:
        m, Pm = strict_filter(m, Pm, labels, args, out)
        print(f"strict subset: {len(m):,} reviews")
        print("RQ3 regression...")
        regression(m, Pm, g, labels, tag, args.boot, out)
        compare_to_main(tag, out)
        f = RES / f"analysis_{tag}.md"
        f.write_text("\n".join(out), encoding="utf-8")
        print(f"\ndone in {time.time() - t0:.0f}s - summary in {f}")
        return
    print("RQ2 prevalence...")
    prevalence(m, Pm, g, labels, tag, out)
    print("RQ3 regression...")
    regression(m, Pm, g, labels, tag, args.boot, out)
    print("rankings...")
    rankings(g, tag, out)
    print("Big Walk...")
    big_walk(r, rt, P, g, labels, tag, out)
    f = RES / f"analysis_{tag}.md"
    f.write_text("\n".join(out), encoding="utf-8")
    print(f"\ndone in {time.time() - t0:.0f}s - summary in {f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["run", "validate-sample", "validate-score"])
    ap.add_argument("--model", default="all-mpnet-base-v2")
    ap.add_argument("--k", type=int, required=True)
    ap.add_argument("--boot", type=int, default=30)
    ap.add_argument("--families", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    {"run": run, "validate-sample": validate_sample, "validate-score": validate_score}[args.step](args)


if __name__ == "__main__":
    main()