"""
themes.py - review themes with a Gaussian mixture model fit by EM (RQ2), k-means baseline.

    python themes.py sweep            # PCA, then GMMs for a range of K: BIC + held-out log-likelihood
    python themes.py fit --k 15       # final GMM with K themes, k-means baseline, theme report

Options:
    --model NAME   embedding folder under data/processed/embeddings (default all-mpnet-base-v2)
    --dims D       PCA dimensions (default 50)
    --cov TYPE     GMM covariance: full (default) or diag
    --ks LIST      sweep: comma-separated K values (default 5,8,10,12,15,20,25,30,40)
    --fit-n N      fit: reviews used to fit the GMM (default 150,000); all reviews get probabilities

Only main-sample reviews (in_sample, text_ok) are used to fit anything. Big Walk case-study
reviews are projected and scored with the same models afterwards.

Writes:
    data/processed/themes/<model>/pca<D>.npy      reduced embeddings (all embedded reviews)
    data/processed/themes/<model>/k<K>/probs.npy  theme probabilities [n_reviews, K]
    data/processed/themes/<model>/k<K>/assign.parquet  recommendationid, theme, theme_prob, kmeans
    results/k_sweep_<model>.csv, figures/k_sweep_<model>.png
    results/themes_<model>_k<K>.md                per theme: size, % positive, top words, examples
    results/theme_labels_<model>_k<K>.csv         fill in a short label for each theme
"""
import argparse
import time
from pathlib import Path

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score
from sklearn.mixture import GaussianMixture

SEED = 6140
DATA = Path("data/processed")


def load(model):
    ids = pd.read_parquet(DATA / "embeddings" / model / "ids.parquet")["recommendationid"]
    r = pd.read_parquet(DATA / "reviews.parquet",
                        columns=["recommendationid", "appid", "voted_up", "n_words", "text",
                                 "in_sample", "text_ok", "is_template"])
    r = r.set_index("recommendationid").reindex(ids).reset_index()
    assert r["text_ok"].all(), "embeddings and reviews.parquet are out of sync - rerun embed.py"
    return r


def reduced(model, dims, r):
    """PCA fit on main-sample reviews only, applied to every embedded review. Cached."""
    out = DATA / "themes" / model
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"pca{dims}.npy"
    emb = np.load(DATA / "embeddings" / model / "emb.npy", mmap_mode="r")
    if f.exists():
        z = np.load(f)
        if len(z) < len(emb):                       # reviews appended by embed.py since last time
            pca = joblib.load(out / f"pca{dims}.joblib")
            z = np.vstack([z, pca.transform(emb[len(z):]).astype(np.float32)])
            np.save(f, z)
            print("projected appended reviews with the saved PCA")
        return z, out
    main = np.flatnonzero(r["in_sample"].to_numpy())
    rng = np.random.default_rng(SEED)
    fit_rows = np.sort(rng.choice(main, size=min(100_000, len(main)), replace=False))
    t = time.time()
    pca = PCA(n_components=dims, random_state=SEED).fit(emb[fit_rows])
    z = np.vstack([pca.transform(emb[i:i + 100_000]) for i in range(0, len(emb), 100_000)]).astype(np.float32)
    np.save(f, z)
    joblib.dump(pca, out / f"pca{dims}.joblib")
    print(f"PCA {emb.shape[1]} -> {dims} dims keeps {pca.explained_variance_ratio_.sum():.1%} "
          f"of the variance ({time.time() - t:.0f}s)")
    return z, out


def main_rows(r):
    return np.flatnonzero(r["in_sample"].to_numpy())


# ---------------------------------------------------------------- sweep
def sweep(args):
    r = load(args.model)
    z, _ = reduced(args.model, args.dims, r)
    rng = np.random.default_rng(SEED)
    rows = rng.permutation(main_rows(r))
    n_tr = min(60_000, len(rows) * 2 // 3)
    train, val = z[rows[:n_tr]], z[rows[n_tr:n_tr + min(30_000, len(rows) - n_tr)]]
    ks = [int(k) for k in args.ks.split(",")]
    out = []
    print(f"{'K':>4} {'BIC (train)':>14} {'held-out LL/review':>20} {'iters':>6} {'time':>6}")
    for k in ks:
        t = time.time()
        gm = GaussianMixture(k, covariance_type=args.cov, max_iter=300, random_state=SEED).fit(train)
        row = {"k": k, "bic": gm.bic(train), "heldout_ll": gm.score(val),
               "converged": gm.converged_, "iters": gm.n_iter_, "seconds": time.time() - t}
        out.append(row)
        print(f"{k:>4} {row['bic']:>14,.0f} {row['heldout_ll']:>20.3f} {gm.n_iter_:>6} {row['seconds']:>5.0f}s")
    df = pd.DataFrame(out)
    Path("results").mkdir(exist_ok=True)
    Path("figures").mkdir(exist_ok=True)
    df.to_csv(f"results/k_sweep_{args.model}.csv", index=False)

    fig, ax = plt.subplots(1, 2, figsize=(10, 3.6))
    ax[0].plot(df["k"], df["bic"], "o-")
    ax[0].set(xlabel="K (themes)", ylabel="BIC (lower is better)", title=f"BIC on {len(train):,} training reviews")
    ax[1].plot(df["k"], df["heldout_ll"], "o-", color="C1")
    ax[1].set(xlabel="K (themes)", ylabel="avg log-likelihood", title=f"Held-out log-likelihood ({len(val):,} reviews)")
    fig.tight_layout()
    fig.savefig(f"figures/k_sweep_{args.model}.png", dpi=150)
    print(f"\nwrote results/k_sweep_{args.model}.csv and figures/k_sweep_{args.model}.png")


# ---------------------------------------------------------------- fit
def ctfidf(texts, labels, k, top=15):
    """Class-based TF-IDF: words frequent in one theme and rare in the others."""
    cv = CountVectorizer(stop_words="english", min_df=30, max_df=0.4, ngram_range=(1, 2),
                         max_features=60_000, token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z']+\b")
    x = cv.fit_transform(texts)
    member = sparse.csr_matrix((np.ones(len(labels)), (labels, np.arange(len(labels)))), shape=(k, len(labels)))
    c = (member @ x).toarray().astype(float)                      # K x vocab word counts
    tf = c / np.maximum(c.sum(1, keepdims=True), 1)
    idf = np.log(1 + c.sum() / k / np.maximum(c.sum(0), 1))
    score = tf * idf
    vocab = np.array(cv.get_feature_names_out())
    return [list(vocab[np.argsort(-score[i])[:top]]) for i in range(k)]


def fit(args):
    r = load(args.model)
    z, base = reduced(args.model, args.dims, r)
    k = args.k
    out = base / f"k{k}"
    out.mkdir(parents=True, exist_ok=True)
    main = main_rows(r)
    rng = np.random.default_rng(SEED)
    fit_rows = np.sort(rng.choice(main, size=min(args.fit_n, len(main)), replace=False))

    t = time.time()
    gm = GaussianMixture(k, covariance_type=args.cov, max_iter=500, n_init=2, random_state=SEED)
    gm.fit(z[fit_rows])
    print(f"GMM K={k} ({args.cov}) on {len(fit_rows):,} reviews: converged={gm.converged_}, "
          f"{gm.n_iter_} EM iterations, {time.time() - t:.0f}s")
    probs = np.vstack([gm.predict_proba(z[i:i + 100_000]) for i in range(0, len(z), 100_000)]).astype(np.float32)
    theme = probs.argmax(1)

    t = time.time()
    km = KMeans(k, n_init=3, random_state=SEED).fit(z[fit_rows])
    kml = np.concatenate([km.predict(z[i:i + 100_000]) for i in range(0, len(z), 100_000)])
    ari = adjusted_rand_score(theme[main], kml[main])
    nmi = normalized_mutual_info_score(theme[main], kml[main])
    print(f"k-means baseline ({time.time() - t:.0f}s): agreement with GMM  ARI {ari:.3f}  NMI {nmi:.3f}")

    np.save(out / "probs.npy", probs)
    pd.DataFrame({"recommendationid": r["recommendationid"], "theme": theme,
                  "theme_prob": probs.max(1), "kmeans": kml}).to_parquet(out / "assign.parquet", index=False)
    joblib.dump(gm, out / "gmm.joblib")
    joblib.dump(km, out / "kmeans.joblib")

    # ------------------------------------------------------------ report
    m = r.iloc[main].copy()
    m["theme"], m["prob"] = theme[main], probs[main].max(1)
    print("finding each theme's distinctive words (a few minutes)...")
    words = ctfidf(m["text"].tolist(), m["theme"].to_numpy(), k)
    names = pd.read_parquet(DATA / "games.parquet", columns=["appid", "name"]).set_index("appid")["name"]

    summary = m.groupby("theme").agg(share=("theme", "size"), positive=("voted_up", "mean"),
                                     median_words=("n_words", "median"), mean_prob=("prob", "mean"),
                                     games=("appid", "nunique"))
    summary["share"] /= len(m)
    order = summary.sort_values("share", ascending=False).index

    Path("results").mkdir(exist_ok=True)
    lines = [f"# Themes: {args.model}, K = {k}, {args.cov} covariance\n",
             f"Main-sample reviews with text: {len(m):,}. GMM fit on {len(fit_rows):,}. "
             f"k-means agreement: ARI {ari:.3f}, NMI {nmi:.3f}. "
             f"Overall positive: {m['voted_up'].mean():.1%}.\n",
             "| Theme | Share | % positive | Median words | Avg membership | Games | Top words |",
             "|---:|---:|---:|---:|---:|---:|---|"]
    for t_ in order:
        s = summary.loc[t_]
        lines.append(f"| {t_} | {s.share:.1%} | {s.positive:.0%} | {s.median_words:.0f} | {s.mean_prob:.2f} | "
                     f"{int(s.games)} | {', '.join(words[t_][:8])} |")
    for t_ in order:
        s = summary.loc[t_]
        lines += [f"\n## Theme {t_}  ({s.share:.1%} of reviews, {s.positive:.0%} positive)\n",
                  f"**Top words:** {', '.join(words[t_])}\n",
                  "**Most typical reviews:**\n"]
        ex = m[(m["theme"] == t_) & m["n_words"].between(6, 80) & ~m["is_template"]]
        ex = ex.sort_values("prob", ascending=False).drop_duplicates("text").head(12)
        for _, e in ex.iterrows():
            thumb = "+" if e.voted_up else "-"
            text = e.text.replace("|", "/").replace("\n", " ")
            lines.append(f"- ({thumb}) {text}  _[{names.get(e.appid, e.appid)}, p={e.prob:.2f}]_")
    md = Path(f"results/themes_{args.model}_k{k}.md")
    md.write_text("\n".join(lines), encoding="utf-8")

    lab = Path(f"results/theme_labels_{args.model}_k{k}.csv")
    if not lab.exists():
        pd.DataFrame({"theme": list(order), "label": "", "top_words": [", ".join(words[t_][:6]) for t_ in order]}
                     ).to_csv(lab, index=False, encoding="utf-8")
    print(f"\nwrote {md} and {lab}")
    print(summary.loc[order].assign(share=lambda d: (d.share * 100).round(1),
                                    positive=lambda d: (d.positive * 100).round(0)).to_string())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["sweep", "fit"])
    ap.add_argument("--model", default="all-mpnet-base-v2")
    ap.add_argument("--dims", type=int, default=50)
    ap.add_argument("--cov", default="full", choices=["full", "diag"])
    ap.add_argument("--ks", default="5,8,10,12,15,20,25,30,40")
    ap.add_argument("--k", type=int, default=15)
    ap.add_argument("--fit-n", type=int, default=150_000)
    args = ap.parse_args()
    {"sweep": sweep, "fit": fit}[args.step](args)


if __name__ == "__main__":
    main()