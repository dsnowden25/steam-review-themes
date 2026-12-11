# Project log: Why Do Gamers Game?

Running record of what was done, what was decided and why, and the numbers the report needs.
Report due **2026-12-14, 11:59 pm** (Canvas).

## Status

| Step | State |
|---|---|
| Data collection (`collect.py`) | Done (2026-12-11, 00:45) |
| Cleaning (`clean.py`) | Not started |
| Analysis (`analyze.py`) | Not started |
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

### Run (2026-12-10 18:22 to 2026-12-11 00:45)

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
7. **Short reviews.** Every review is kept with its word count; `text_ok` = 3+ words, and only those go into the theme model. The regression and rankings use every recommendation. Review length is kept as a feature.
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
- **Counts reflect collection on 2026-12-10/11.**
- **Franchise flag** only marks games Steam has grouped into a franchise; many sequels without a franchise page will read as non-franchise.
- **Studio info is current store data**, so a game whose publisher changed shows the new publisher.
- **Steam's "game" type includes some non-games** (e.g. SteamVR, Serious Sam Fusion). Worth a skim of the sample for others.

---

## 2. Environment

| | Path | Python | Use |
|---|---|---|---|
| Collection venv | `.venv` (in project) | 3.13 | `collect.py` |
| GPU venv | `C:\venvs\steam-gpu` | 3.12 | analysis; AMD PyTorch 2.9.1 + ROCm 7.2.1, RX 9070 XT confirmed |

- Activate the GPU venv with `C:\venvs\steam-gpu\Scripts\Activate.ps1`. AMD's build still uses the `torch.cuda` name.
- The GPU venv must live in a path without spaces: AMD's `offload-arch.exe` call breaks on `Machine Learning`.
- Database: `data/raw/cache.db` (gitignored).
- Machine: Ryzen 7 7800X3D, 32 GB RAM, RX 9070 XT (16 GB).

---

## 3. TODO

- [ ] Back up `data/raw/cache.db` to the second drive
- [ ] Install analysis packages in the GPU venv: `pip install sentence-transformers -r requirements.txt`
- [ ] Run `python collect.py studio` (~30 min)
- [ ] `clean.py`: filter empty/very short reviews; review-level table with game features joined; game-level table; write to `data/processed/`
- [ ] `analyze.py`: embeddings, PCA, GMM with EM (K by BIC / held-out log-likelihood), k-means baseline, L2 logistic regression, Beta-Bernoulli rankings, Big Walk case study, figures
- [ ] Hand-label 150-200 reviews to validate themes
- [ ] Update README (endpoints, run steps)
- [ ] Optional: flag reviews in off-topic periods

---

## 4. Log

- **2026-12-10 18:00** Probe of the new review API passed (date filter and fields confirmed).
- **18:11** First full run. SteamSpy's bulk list stopped after ~2,300 apps; run stopped.
- **18:20** Replaced the SteamSpy prefilter with Steam `GetItems`. Code pushed to GitHub (`fefe50f`).
- **18:22** Full run restarted.
- **18:58** Store summary done: 51,037 games pass the prefilter.
- **22:31** Counts done (3 h 33 min): 30,023 eligible games.
- **2026-12-11 ~00:45** Details, sample, reviews and tags done: 1,302 games, 653,703 reviews.
- **00:32** GPU PyTorch working in `C:\venvs\steam-gpu` (RX 9070 XT).
- **00:48** Checked the 5 games dropped for missing release dates; all correctly dropped.
- **00:57** Probe: Steam's batch lookup returns developers, publishers, franchises and release dates. Added the `studio` step. Review length checked; `text_ok` set at 3+ words.