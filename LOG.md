# Project log: Why Do Gamers Game?

Running record of what was done, what was decided and why, and the numbers the report needs.
Report due **2026-12-14, 11:59 pm** (Canvas).

## Status

| Step | State |
|---|---|
| Data collection (`collect.py`) | Done |
| Cleaning (`clean.py`) | Done |
| Embeddings (`embed.py`) | Done (mpnet main, MiniLM robustness) |
| Themes (`themes.py`) | Done: K = 20, labeled, grouped into 8 families |
| Analysis (`analyze.py`) | Done: 20 themes, 8 families (main), strict robustness |
| Validation | Done: 100 hand labels + LLM second annotator |
| Report | Not started |

---

## 1. Data collection (`collect.py`)

### Settings used

| Setting | Value |
|---|---|
| Study window | review created 2014-01-01 to 2026-11-01 (exclusive) |
| Language / purchases | English only; all purchase types |
| Off-topic (review bomb) periods | included (`filter_offtopic_activity = false`) |
| Minimum reviews | 50 English reviews in window |
| Prefilter | 30 all-time reviews (Steam store summary) |
| Popularity tiers | 50-499, 500-4,999, 5,000-49,999, 50,000+ |
| Games per (release year, tier) | n = 25 |
| Strata | `legacy` (store release before 2014), 2014 ... 2026 |
| Review caps per game, by tier | 200 / 400 / 700 / 1,000 |
| Launch window | first 90 days after release |
| Sampling seed | 6140 |
| Forced include | Big Walk |

### Endpoints

| Purpose | Endpoint |
|---|---|
| Game list | `IStoreService/GetAppList` (games only; needs API key) |
| Prefilter | `IStoreBrowseService/GetItems` with `include_reviews` (100 apps per request) |
| Studio info (developers, publishers, franchises, release dates) | `IStoreBrowseService/GetItems` with `include_basic_info`, `include_release` |
| English review counts + review text | `IUserReviewsService/GetAppReviews` |
| Release date, type | store `api/appdetails` |
| User tags | SteamSpy `appdetails` |

### Run

| Step | Time | Result |
|---|---|---|
| probe | seconds | all 5 endpoints OK |
| applist | ~1 min | 205,711 games |
| summary | 27 min | 2,058 batches; some HTTP 429s, retried automatically |
| counts | 3 h 33 min | 51,037 games at 4.0/s |
| details | ~1 h | 2,268 appdetails lookups |
| sample | instant | 1,302 games |
| reviews | 51 min | 8,982 slices, 653,703 reviews |
| tags | ~22 min | 1,302 / 1,302 |
| studio | 28 min | 205,711 looked up; 205,231 with a developer; 25,497 in a Steam franchise |

No requests were left failed at the end.

### Filter funnel

| Stage | Games |
|---|---:|
| Steam apps listed as games | 205,711 |
| dropped: not on the store (hidden/removed) | 220 |
| dropped: < 30 all-time reviews (store summary) | 154,454 |
| checked for English reviews in window | 51,037 |
| dropped: < 50 English reviews in window | 21,014 |
| **Eligible pool (>= 50 English reviews in window)** | **30,023** |

Pool by tier: 50-499: 21,225 · 500-4,999: 6,836 · 5k-49,999: 1,700 · 50k+: 262.

appdetails, among games looked up: 0 failed, 0 coming soon, 0 with release year > 2026, **5 with no release date** (dropped):

| appid | Name | Note |
|---|---|---|
| 214560 | Mark of the Ninja | original; replaced by the Remastered store page |
| 223630 | AirBuccaneers | old title, date missing on store page |
| 226700 | Infestation: The New Beginning | old title, date missing on store page |
| 250820 | SteamVR | software, not a game |
| 564310 | Serious Sam Fusion | launcher |

### Eligible games found, by stratum x tier

The two smallest tiers are partial by design (see Decisions: lookups stop once every year has 25).

| Stratum | 50-499 | 500-4,999 | 5k-49,999 | 50k+ | Total |
|---|---:|---:|---:|---:|---:|
| legacy | 25 | 66 | 82 | 29 | 202 |
| 2014 | 27 | 25 | 40 | 5 | 97 |
| 2015 | 32 | 51 | 40 | 18 | 141 |
| 2016 | 41 | 53 | 25 | 17 | 136 |
| 2017 | 37 | 34 | 45 | 19 | 135 |
| 2018 | 46 | 45 | 30 | 22 | 143 |
| 2019 | 40 | 51 | 33 | 18 | 142 |
| 2020 | 40 | 40 | 32 | 31 | 143 |
| 2021 | 43 | 59 | 46 | 15 | 163 |
| 2022 | 52 | 50 | 42 | 16 | 160 |
| 2023 | 77 | 61 | 56 | 17 | 211 |
| 2024 | 71 | 80 | 52 | 23 | 226 |
| 2025 | 63 | 77 | 48 | 21 | 209 |
| 2026 | 54 | 65 | 26 | 10 | 155 |

### Sample

- **1,302 games**: 1,301 from the stratified random draw plus Big Walk (`forced = 1`), which the random draw did not pick.
- Below the 1,400 maximum (14 strata x 4 tiers x 25) because most 50k+ cells hold fewer than 25 games; those cells take every game.
- **653,703 English reviews**, all 1,302 games complete. All 1,302 have SteamSpy tags.

### Decisions and why

1. **`GetAppReviews` instead of `/appreviews`.** Valve deprecated `store.steampowered.com/appreviews`. The replacement supports `date_range_start/end` and returns `total_matching`. The probe confirmed the date filter (TF2: 691,639 English reviews 2014-2026 vs 65,755 in 2014 alone) and cursor paging.
2. **Prefilter from Steam's own store summary.** Counting 205,711 games one request at a time was too slow, so a cheap upper bound was used first. SteamSpy's bulk list returned only ~2,300 apps, so it was replaced with `IStoreBrowseService/GetItems`, which gives an all-time review count for 100 apps per request. That count is all languages, but only Steam purchases and excludes off-topic periods, while our count includes both. The cutoff is therefore 30 rather than 50, to leave a margin.
3. **appdetails only where needed.** In each tier, candidates are put in a fixed random order (`sha256("6140:appid")`). The store page is looked up along that order until every stratum has 25 eligible games, or the tier runs out. Taking the first 25 eligible games per year in a random order is a uniform random sample of that cell. This took 2,268 lookups instead of ~30,000, at 1.6 s each under the store's rate limit. The hash order means retries never reshuffle other games.
4. **Review slices.** A game with no more reviews than its cap gets one slice for the whole window. Otherwise the cap is split evenly across one slice per calendar year (from 2014 or the release year), plus a 90-day launch slice for games released in 2014 or later. All slices are clamped to the window. This avoids getting only the newest reviews from the newest-first API.
5. **Big Walk** is always included and flagged `forced = 1`. Leave it out of anything that should reflect the random sample (per-year rankings, prevalence estimates); use it for the case study.
6. **Studio features from Steam's batch lookup.** Publisher size and developer experience need every game on Steam, not just the ~2k store pages we fetched. A probe (TF2, Portal 2, Hollow Knight, Hades, Stardew Valley) confirmed `GetItems` returns `developers` and `publishers` (name + stable studio ID), `franchises` (only when Steam has a franchise page: Portal 2, Hollow Knight and Hades do, Stardew Valley and TF2 don't) and release dates. The `studio` step stores these for all 205,711 games.
7. **Short reviews.** Every review is kept with its word count; `text_ok` = 3+ words and at least half the non-space characters are letters (keeps ASCII art out), and only those go into the theme model. Checkbox-template reviews ("☑ Good ☐ Bad") are flagged `is_template` but stay in. The regression and rankings use every recommendation. Review length is kept as a feature.
8. **Failures** are logged and skipped so an unattended run keeps going; rerunning a step retries them. None were left.

### Review length (all 653,703 reviews)

| Words | Share |
|---|---:|
| 0 (empty) | 0.3% |
| under 3 (excluded from theme model) | 17.7% |
| under 5 | 27.2% |
| under 10 | 41.9% |

Median 14 words; 90th percentile 118.

### Known limitations (for the report)

- **Prefilter mismatch:** a game with >= 50 English reviews in the window but < 30 in the store summary (heavy key activations or review bombs) would be missed. Expected to be rare.
- **Off-topic periods not flagged per review.** The proposal says they would be recorded; not done yet (see TODO).
- **Equal per-tier sampling** over-represents small games relative to Steam as a whole; platform-wide estimates would need re-weighting.
- **2026 is a partial year**, and recent releases have had less time to collect reviews, so they may sit in lower tiers than they eventually will.
- **Release year comes from the store page**, so re-releases with their own page count as their re-release year.
- **Some per-year slices hold fewer reviews than their quota**, so some games end up below their cap.
- **Counts are a snapshot** of Steam as of December 2026.
- **Franchise flag** only marks games Steam has grouped into a franchise; many sequels without a franchise page will read as non-franchise.
- **Studio info is current store data**, so a game whose publisher changed shows the new publisher.
- **Some non-English reviews pass Steam's "English" filter** (a whole theme, T17, is mostly other languages and filler text).
- **Themes mix content and style**, and BIC-selected K = 20 exceeds what people can reliably distinguish (two annotators: kappa 0.42). The main analysis uses 8 theme families.
- **Validation:** 100 hand-labeled reviews (planned 150-200); the second annotator is an LLM (Claude), reported as such.
- **No dedicated AI theme** for the Big Walk case study; AI talk is detected with a keyword measure and through shifts in existing themes.
- **Steam's "game" type includes some non-games** (e.g. SteamVR, Serious Sam Fusion). Worth a skim of the sample for others.

---

## 2. Cleaning (`clean.py`)

Writes three parquet tables to `data/processed/`:

| Table | One row per | Contents |
|---|---|---|
| `reviews.parquet` | review | cleaned text (BBCode and URLs removed), `n_words`, `n_chars`, `alpha_ratio`, `is_template`, `text_ok`, recommendation, playtime (hours), early access / refunded / free flags, votes, created year, days since release, `in_launch90`, stratum, tier, `forced` |
| `games.parquet` | sampled game | release, tier, window review count; store features (genres multi-hot, categories, price, free, early access, single/multi/co-op/PvP, languages, DLC, achievements, Metacritic, age rating, controller, Mac/Linux); top 20 SteamSpy tags; studio features; sample review counts and positive rate |
| `cells.parquet` | (stratum, tier) | estimated pool size, games sampled, re-weighting factor |

Studio features, computed over every game on Steam (primary developer/publisher, matched by Steam creator ID, else name):

- `publisher_titles`: released games on Steam from the same publisher
- `dev_prior_releases`: the developer's games released on Steam before this one
- `self_published`: developer = publisher
- `in_franchise`, `franchise_prior`, `is_sequel` (an earlier game in the same Steam franchise exists)

### Results of the cleaning run

| Reviews (main sample) | |
|---|---:|
| rows | 653,703 |
| `text_ok` (into theme model) | 533,602 (81.6%) |
| under 3 words | 115,837 |
| 3+ words but mostly symbols | 4,264 |
| checkbox templates | 1,554 (0.2%) |
| positive | 84.6% |
| **median words: positive / negative** | **12 / 33** |
| written in early access | 7.2% |
| refunded | 0.6% |

| Games (1,302) | |
|---|---:|
| free to play | 14.7% |
| early access (now) | 7.0% |
| self-published | 57.5% |
| in a Steam franchise / sequel | 32.2% / 17.6% |
| median publisher titles on Steam | 6 |
| median developer prior releases | 0 (half are the developer's first Steam game) |
| official genres | 14 |
| missing: price 13, Metacritic 903, publisher titles 4, dev prior releases 2 | |

Findings that change the analysis:

- **Negative reviews are much longer** (median 33 words vs 12). Word count goes into the analysis as a feature and a result.
- **Steam's positive/negative counts are for the study window** (positive + negative = window total for 100% of games). The Beta-Bernoulli rankings use these full counts, not the capped sample.
- **Metacritic is missing for 69% of games**; leave it out of the models.
- **No AI-disclosure field in appdetails** (fields seen include `content_descriptors`, `ratings`, `recommendations`, but nothing for AI). AI annotation stays a manual stretch goal.
- **Big Walk** is in tier 5k-49,999 with only 350 reviews in the sample (the cap split between its launch window and 2026), too sparse for a before/after timeline. Added `collect.py case`: every English review in the window for Big Walk, stored as slice `case` and marked `in_sample = False` in `reviews.parquet`. Use those rows only for the case study.

**Big Walk timing fix.** Big Walk launched 2026-08-04. House House added the AI disclosure to the game's FAQ on 2026-11-09; the negative Steam reviews came on 2026-11-10 and 11-11. All of that is **after** the study window closes (2026-11-01). The `case` step therefore also pulls every Big Walk review from 2026-11-01 to the collection date (slice `case_post`). These rows are used only for the case study; the main analysis keeps the 2014-01-01 to 2026-11-01 window. `clean.py` applies the window filter only to the main sample.

Pool sizes per cell: exact for tiers that were looked up in full; otherwise tier size x the stratum's share among the games looked up (a uniform random prefix of the tier).

---

## 3. Embeddings (`embed.py`)

- Model: `all-MiniLM-L6-v2` (384-d) by default; `--model all-mpnet-base-v2` for 768-d.
- Input: every `text_ok` review, main sample and Big Walk case-study rows, sorted by `recommendationid`.
- Output: `data/processed/embeddings/<model>/emb.npy` (L2-normalized float32) and `ids.parquet` (row order).
- Saved in chunks of 50,000, so it can be stopped and resumed.
- Row order is fixed by `ids.parquet`. Reviews added to `reviews.parquet` later (the post-window Big Walk reviews) are embedded on the next run and appended; `themes.py` projects appended rows with the saved PCA.
- 561,178 reviews embedded (533,602 main sample + 27,576 Big Walk case-study rows). MiniLM: ~8 min on the RX 9070 XT (~1,150 reviews/s).

**Model choice.** Cosine similarity on review-like pairs (a good model scores the matching pair well above the mismatched one):

| Pair | MiniLM | mpnet |
|---|---:|---:|
| runs like garbage ~ terrible optimization | 0.19 | 0.38 |
| runs like garbage ~ great story | 0.15 | 0.07 |
| constant crashes and stuttering ~ the game runs terribly on my pc | 0.41 | 0.37 |
| constant crashes and stuttering ~ the story made me cry | 0.11 | 0.08 |
| way too grindy ~ progression is a slog | 0.25 | 0.31 |
| way too grindy ~ beautiful art style | 0.16 | 0.05 |
| overpriced for what it is ~ not worth the money | 0.41 | 0.46 |
| overpriced for what it is ~ fun with friends | 0.15 | 0.08 |
| the devs used AI ~ generative AI art in the game | 0.49 | 0.51 |
| the devs used AI ~ the soundtrack is amazing | 0.08 | 0.15 |
| **average gap (match - mismatch)** | **0.22** | **0.32** |

mpnet separates better on every pair but one, most on gaming slang, so **`all-mpnet-base-v2` is the main model**. MiniLM embeddings are kept for a robustness check (do the themes hold up with a different model?).

## 3a. Themes (`themes.py`)

1. **PCA** to 50 dimensions, fit on 100k main-sample reviews, applied to all.
2. **`sweep`:** GMMs (full covariance, EM) for K = 5 ... 40 on 60k reviews; BIC and held-out log-likelihood on 30k others. Pick K where the gains flatten and themes stay interpretable.
3. **`fit --k K`:** final GMM on 150k reviews (2 EM restarts); theme probabilities for every review; k-means with the same K as the baseline (agreement by ARI / NMI).
4. **Report** per theme: share, % positive, median length, distinctive words (class-based TF-IDF), most typical reviews. Labels go in `results/theme_labels_<model>_k<K>.csv`.
5. Big Walk case-study reviews are scored with the same models but never used to fit them.

### Theme results

**K selection.** BIC is lowest at **K = 20** for both embedding models (mpnet: -7,522,612; MiniLM: -7,207,749); held-out log-likelihood keeps rising with K but with shrinking gains after 20 (mpnet: +0.65 from 15 to 20, +0.38 from 20 to 25). PCA to 50 dims keeps 53.8% (mpnet) / 51.2% (MiniLM) of the variance. Final GMM (mpnet): 150k reviews, full covariance, converged in 58 EM iterations. k-means agreement with the GMM: ARI 0.187, NMI 0.368 (MiniLM: 0.164 / 0.341).

**Themes (mpnet, K = 20)**, grouped into families. Share = average theme probability over 533,602 main-sample reviews with text.

| Family | Theme | Share | % positive |
|---|---|---:|---:|
| Problems | T11 Technical problems: crashes, performance, controls | 4.7% | 43% |
| Problems | T15 Multiplayer, servers & developer support | 5.8% | 57% |
| Gameplay | T8 Mechanics, difficulty & grind | 9.3% | 70% |
| Gameplay | T18 Gameplay depth: strategy, tactics, shooters | 6.5% | 91% |
| Value | T0 Price, value & playtime | 4.0% | 82% |
| Narrative & art | T19 Narrative experience: story, horror, visual novels | 7.0% | 92% |
| Narrative & art | T7 Story, art, music & nostalgia | 5.3% | 92% |
| Genre-specific | T10 Puzzles & short games | 4.8% | 94% |
| Genre-specific | T14 Racing, driving & VR | 5.2% | 85% |
| Social | T12 Fun with friends | 3.6% | 97% |
| Critique & comparison | T16 Long critique: pros/cons & value | 8.6% | 59% |
| Critique & comparison | T2 Scored verdicts (x/10) | 5.6% | 91% |
| Critique & comparison | T5 Comparisons: sequels & similar games | 6.8% | 95% |
| Verdicts & style | T1 Superlative: best game I've played | 0.8% | 100% |
| Verdicts & style | T3 Generic praise: good game | 1.3% | 100% |
| Verdicts & style | T4 Lukewarm one-liners: it's okay | 1.1% | 96% |
| Verdicts & style | T6 Short reactions: fun, hard, addictive | 3.9% | 92% |
| Verdicts & style | T9 Jokes & absurd anecdotes | 7.4% | 94% |
| Verdicts & style | T13 Hyperbole: best/worst game ever | 4.3% | 89% |
| Verdicts & style | T17 Non-English & filler text | 4.1% | 92% |

**Content vs style.** About half the themes are about *what* players discuss (problems, gameplay, value, narrative, genre) and the rest about *how* they write (one-liners, jokes, hyperbole, scores, non-English). Expected for short informal text: half of reviews are 14 words or fewer, 42% under 10, and many carry a verdict but no topic. Sentence-level embedding was considered and rejected: most reviews are already one sentence, so it would only change the long tail.

**Validation** (same 100 random reviews, 5-80 words):

| Comparison | 20 themes | 8 families |
|---|---|---|
| Author vs model | 24% agree (top-2: 37%), kappa 0.20 | 40%, kappa 0.26 |
| Claude (LLM) vs model | 38% (top-2: 56%), kappa 0.34 | 52%, kappa 0.42 |
| Author vs Claude | 46%, kappa 0.42 | 61%, kappa 0.48 |

The author's 100 labels are the human validation (the proposal planned 150-200; labeling stopped at 100 because the task proved ambiguous). Claude labeled the same 100 from the review text alone, as a second annotator to estimate inter-annotator agreement, not as ground truth. Two careful annotators agree only at kappa 0.42 on 20 themes: the themes overlap and short reviews often fit several. Claude's agreement with the model was the same with or without the first 25 reviews, whose model labels it had seen while checking the file (37% vs 38%). File: `results/validation_human_vs_claude.csv`.

**Decision: theme families.** BIC picks more components than people can reliably tell apart. The main analysis uses **8 families** (`results/theme_families_all-mpnet-base-v2_k20.csv`; family probability = sum of its themes' probabilities). The 20-theme results stay as supporting detail. Refitting with a smaller K was rejected for time (it would mean relabeling, revalidating and rerunning everything).

## 3c. Analysis (`analyze.py`)

`python analyze.py run --k K` (main-sample reviews with text only, except the Big Walk part):

- **RQ2 prevalence:** average theme probability by review year, official genre and tier; heatmaps of log2(share / overall share); % positive per theme.
- **RQ3 regression:** L2 logistic regression (MAP with a Gaussian prior), C by 3-fold CV grouped by game. Features: all K theme probabilities (unpenalized intercept, so each coefficient is relative to the average theme) plus controls: playtime at review, review length, reviewer's review count, early-access review, free copy, game popularity, price, publisher titles, developer prior releases, languages, free-to-play, early access, single/multiplayer, self-published, sequel, genres.
- **Evaluation:** 20% of games held out entirely; accuracy, AUC, log loss for controls only, themes only, themes + controls, a small neural network (64-32) on themes + controls, and the majority-class baseline.
- **CIs:** game-level (cluster) bootstrap, 30 refits.
- **Over time:** separate model per review period (2014-16, 2017-19, 2020-22, 2023-26), same features and C.
- **Rankings:** beta-binomial empirical Bayes (prior fit by maximum marginal likelihood over the randomly sampled games, full window counts); top / bottom 5 per release year by posterior mean.
- **Big Walk:** daily positive / negative reviews and AI-mention rate (keyword regex), weekly theme shares, theme shares before vs. the first 3 weeks after 2026-11-09.
- **Validation:** `validate-sample` writes 200 random reviews (5-80 words) to hand-label; `validate-score` gives agreement, top-2 agreement and Cohen's kappa.

### Analysis results (20 themes; families run pending)

**Prediction** (L2 logistic, C = 1.0 by grouped CV; 109,135 test reviews from 261 held-out games):

| Model | Accuracy | AUC | Log loss |
|---|---:|---:|---:|
| Controls only | 0.827 | 0.719 | 0.414 |
| Themes only | 0.839 | 0.800 | 0.368 |
| Themes + controls | 0.849 | 0.832 | 0.345 |
| Neural net (64-32), themes + controls | 0.849 | 0.840 | 0.343 |
| Majority class | 0.831 | 0.500 | 0.455 |

Themes add a lot over game/review features (AUC 0.72 to 0.83); the neural net adds little over the linear model.

**Theme associations** (log-odds vs the average theme, 95% game-bootstrap CI): most negative: technical problems -2.45 (OR 0.09), multiplayer/servers/devs -1.98 (0.14), long critique -1.53, mechanics/grind -1.53 (0.22), price/value -0.91 (0.40), hyperbole -0.53. Most positive: generic praise +2.68, superlative +1.93, fun with friends +1.46, comparisons +1.29, gameplay depth +0.84, puzzles +0.77.

**Over time** (separate model per review period): negative themes became more negative: technical problems -2.21 (2014-16) to -2.48 (2023-26); servers/devs -1.85 to -2.04; mechanics/grind -1.17 to -1.57 (non-overlapping CIs); long critique -1.31 to -1.60.

**Prevalence over time:** long critiques, gameplay depth and scored verdicts were more common 2014-2018; short reactions and non-English text became common from 2019 (possible contributors: changing reviewer population, sampling design).

**By genre:** early access and MMO games lean to multiplayer/servers/devs; racing and sports to technical problems; strategy to gameplay depth; casual to short reactions, fun with friends and narrative.

**Controls** (per SD for continuous): game currently in early access -1.01, but reviews written during early access +0.93; review length -0.43; playtime at review +0.44; single-player +0.51; multiplayer -0.32; free-to-play genre -0.47; MMO genre -0.35; popularity +0.15; price -0.12. **Studio features (publisher titles, developer prior releases, sequel, self-published) show no clear association**: a null result.

**Rankings:** prior Beta(6.83, 1.41), mean 82.9%, worth about 8 reviews. Every game has 50+ reviews, so shrinkage mostly moves the smallest games.

**Big Walk case study** (46,719 English reviews to the collection date):

- AI-mention rate (keyword regex) 3.0% before 2026-11-09, ~60% on Nov 10, 15.5% average over the following 3 weeks; % positive 95.9% before, 92.7% after.
- Our count of ~370 negative reviews on Nov 10 matches the 366 reported from Steam's review history (Dexerto).
- No dedicated "AI" theme: the pooled model learned themes from 533k reviews where AI talk is rare, so AI complaints landed in mechanics/grind (+5.5 points) and multiplayer/servers/devs (+2.1); gameplay themes stayed roughly flat. The shift is detectable, but a pooled model cannot create a new theme for a rare topic.
- **Second, separate event:** 503 negative reviews on 2026-12-11, after a House House co-founder's acceptance speech at The Game Awards (Dec 10) called for an Xbox boycott (reported by Game Informer, Kotaku). Sampled reviews cite politics and the speech, not AI; AI mentions stay around 9%. Both events are reactions to the developer rather than the game.

### Robustness: strict subset (`--strict`)

Regression refit on reviews with 1+ hour played at review time, bought on Steam, not received for free, and not mainly "Verdicts & style": 315,039 of 533,602 reviews (59%). Dropped (overlapping): under 1 hour 46,796; not a Steam purchase 82,457; free copy 14,081; mainly style 122,247.

| | Families | 20 themes |
|---|---|---|
| Rank correlation of theme coefficients, strict vs main (Spearman) | **1.00** | 0.70 |
| Same sign | **8 of 8** | 16 of 20 |
| Held-out AUC, themes + controls (strict) | 0.775 | 0.828 |

The family results are fully robust. With 20 themes, every flip is a style theme (generic praise, superlative, lukewarm, hyperbole, short reactions) or racing/VR. That is expected: removing reviews dominated by style themes leaves those themes with almost no variation, so their coefficients shrink to ~0. Content-theme coefficients keep their signs and order (technical problems -2.45 to -2.19; servers/devs -1.98 to -1.83; grind -1.53 to -1.34; long critique -1.53 to -1.25; price -0.91 to -0.66). The 8 families predict less well than the 20 themes (AUC 0.775 vs 0.828 on the strict subset): interpretability costs some predictive power.

**Families over time (strict):** Social +0.98 (2014-16, CI [0.77, 1.22]) to +1.99 (2023-26, [1.82, 2.13]), so playing with friends has become a much stronger sign of a positive review. Gameplay flips from +0.19 ([0.02, 0.29]) to -0.35 ([-0.43, -0.31]), so gameplay talk has turned from mildly positive to negative. Problems stays strongly negative (-1.68 to -1.77). Value stays negative (-0.41 to -0.44).

---

## 3b. Environment

| | Path | Python | Use |
|---|---|---|---|
| Collection venv | `.venv` (in project) | 3.13 | `collect.py` |
| GPU venv | `C:\venvs\steam-gpu` | 3.12 | analysis; AMD PyTorch 2.9.1 + ROCm 7.2.1, RX 9070 XT confirmed |

- Activate the GPU venv with `C:\venvs\steam-gpu\Scripts\Activate.ps1`. AMD's build still uses the `torch.cuda` name.
- The GPU venv must live in a path without spaces: AMD's `offload-arch.exe` call breaks on `Machine Learning`.
- Database: `data/raw/cache.db` (gitignored).
- Machine: Ryzen 7 7800X3D, 32 GB RAM, RX 9070 XT (16 GB).

---

## 4. TODO

- [ ] Back up `data/raw/cache.db` to the second drive
- [x] Embeddings: MiniLM and mpnet (+ post-window Big Walk reviews appended)
- [x] `themes.py sweep` (both models) and `fit --k 20` (both models); themes labeled
- [x] `analyze.py run --k 20`
- [x] Validation: 100 hand labels, LLM second annotator, `validate-score`
- [x] `analyze.py run --k 20 --families` (main analysis)
- [x] Cross-model agreement: mpnet vs MiniLM themes ARI 0.173, NMI 0.345 (similar to GMM vs k-means, NMI 0.368)
- [x] Strict robustness check (families: Spearman 1.00, 8/8 signs)
- [ ] Report
- [ ] Update README (endpoints, run steps)
- [ ] Optional: flag reviews in off-topic periods

---

## 5. Changes, in order

- Probe of the new review API passed (date filter and fields confirmed).
- First full run: SteamSpy's bulk list stopped after ~2,300 apps, so the SteamSpy prefilter was replaced with Steam `GetItems`.
- Full collection run completed: 1,302 games, 653,703 reviews.
- GPU PyTorch set up in `C:\venvs\steam-gpu` (RX 9070 XT confirmed).
- Checked the 5 games dropped for missing release dates; all correctly dropped.
- Probe confirmed Steam's batch lookup returns developers, publishers, franchises and release dates; added the `studio` step. Review length checked; `text_ok` set at 3+ words.
- Studio step completed. Wrote `clean.py`: three tables, studio features, pool-size estimates for re-weighting; text_ok also requires mostly-letter text.
- Cleaning run done. Steam's window counts confirmed for rankings; negative reviews ~3x longer. Added the Big Walk full-review pull (`case`).
- Pulled every Big Walk review (32,935). GPU venv has sentence-transformers. Wrote `embed.py`.
- MiniLM embeddings done; pair test favors mpnet, so mpnet is the main model. Wrote `themes.py` (PCA, GMM K sweep with BIC + held-out LL, k-means baseline, theme report).
- Big Walk's disclosure (Nov 9-11, 2026) falls after the study window, so the case pull now extends to the collection date. `embed.py` can append new reviews; `themes.py` projects them with the saved PCA.
- Wrote `analyze.py` (prevalence, L2 logistic regression with game-split evaluation and bootstrap CIs, per-period models, neural-net comparison, beta-binomial rankings, Big Walk timeline, validation sample).

- mpnet embeddings finished on the GPU (~173-193 reviews/s). Post-window Big Walk reviews pulled (13,784) and appended.
- K sweep: BIC minimum at K = 20 for both models. Themes fit, labeled; they split into content and style themes.
- Analysis on 20 themes; Dec 11 Big Walk spike traced to The Game Awards speech.
- Validation: 100 hand labels (24% agreement, kappa 0.20), Claude as second annotator (author vs Claude kappa 0.42). Decision: main analysis on 8 theme families.
- Families analysis run. Cross-model agreement ARI 0.173 / NMI 0.345. Strict robustness check: family coefficients unchanged in order and sign.