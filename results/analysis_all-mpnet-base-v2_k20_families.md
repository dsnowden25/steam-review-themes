# Analysis: all-mpnet-base-v2, K = 20 (theme families)

Main-sample reviews with text: 533,602 from 1,302 games; 82.7% positive.

## RQ2: themes

Share = average theme probability over main-sample reviews with text. % positive weights each review by its theme probability.

| Theme | Share | % positive |
|---|---:|---:|
| Verdicts & style | 22.8% | 92.8% |
| Critique & comparison | 20.9% | 79.3% |
| Gameplay | 15.8% | 78.9% |
| Narrative & art | 12.3% | 92.2% |
| Problems | 10.5% | 50.8% |
| Genre-specific | 10.0% | 89.6% |
| Value | 4.0% | 81.5% |
| Social | 3.6% | 97.4% |

Figures: `prevalence_year_all-mpnet-base-v2_k20_families.png`, `prevalence_genre_all-mpnet-base-v2_k20_families.png`. Tables: `prevalence_year/genre/tier_all-mpnet-base-v2_k20_families.csv`.

## RQ3: themes and positive reviews

L2 logistic regression, C = 0.1 (3-fold CV grouped by game; log loss by C: 0.01: 0.3802, 0.1: 0.3801, 1.0: 0.3801, 10.0: 0.3802). Test set: 109,135 reviews from 261 held-out games.

| Model | Accuracy | AUC | Log loss |
|---|---:|---:|---:|
| L2 logistic: controls only | 0.827 | 0.719 | 0.4142 |
| L2 logistic: themes only | 0.835 | 0.740 | 0.4010 |
| L2 logistic: themes + controls | 0.841 | 0.791 | 0.3742 |
| neural net (64-32) on themes + controls | 0.837 | 0.800 | 0.3784 |
| always predict majority class | 0.831 | 0.500 | 0.4545 |

**Theme coefficients** (log-odds vs. the average theme; 95% CI from 30 game-bootstrap refits; full data):

| Theme | Coef | 95% CI | Odds ratio |
|---|---:|---|---:|
| Social | +1.98 | [+1.89, +2.13] | 7.23 |
| Narrative & art | +0.97 | [+0.92, +1.02] | 2.65 |
| Genre-specific | +0.67 | [+0.56, +0.72] | 1.95 |
| Verdicts & style | +0.50 | [+0.45, +0.54] | 1.65 |
| Critique & comparison | -0.06 | [-0.12, -0.01] | 0.95 |
| Gameplay | -0.29 | [-0.36, -0.27] | 0.74 |
| Value | -0.48 | [-0.52, -0.42] | 0.62 |
| Problems | -1.76 | [-1.81, -1.73] | 0.17 |

**Controls** (continuous ones standardized: coefficient per 1 SD):

| Feature | Coef | 95% CI |
|---|---:|---|
| early_access | -0.919 | [-1.302, -0.653] |
| words_log | -0.440 | [-0.455, -0.426] |
| genre_free_to_play | -0.416 | [-0.807, +0.069] |
| genre_massively_multiplayer | -0.333 | [-0.570, -0.084] |
| multiplayer | -0.319 | [-0.426, -0.240] |
| genre_rpg | -0.215 | [-0.320, -0.133] |
| genre_adventure | -0.163 | [-0.304, -0.068] |
| genre_simulation | -0.161 | [-0.257, -0.102] |
| is_free | -0.157 | [-0.723, +0.407] |
| author_reviews_log | -0.145 | [-0.159, -0.132] |
| price_log | -0.121 | [-0.213, -0.028] |
| genre_sports | -0.116 | [-0.331, +0.100] |
| is_sequel | -0.066 | [-0.176, +0.065] |
| genre_strategy | -0.057 | [-0.150, +0.050] |
| languages_log | -0.046 | [-0.104, -0.005] |
| publisher_titles_log | -0.036 | [-0.112, +0.030] |
| dev_prior_log | -0.020 | [-0.075, +0.046] |
| genre_violent | +0.006 | [-0.003, +0.039] |
| genre_racing | +0.013 | [-0.147, +0.200] |
| genre_gore | +0.018 | [-0.230, +0.296] |
| genre_action | +0.059 | [-0.048, +0.152] |
| self_published | +0.072 | [-0.030, +0.198] |
| genre_casual | +0.100 | [-0.002, +0.181] |
| free_copy | +0.108 | [-0.058, +0.214] |
| popularity_log | +0.123 | [+0.075, +0.164] |
| genre_indie | +0.203 | [+0.094, +0.280] |
| playtime_log | +0.477 | [+0.421, +0.542] |
| single_player | +0.496 | [+0.378, +0.695] |
| ea_review | +0.741 | [+0.493, +1.001] |

**By review period** (separate model per period, same features and C):

| Theme | 2014-2016 | 2017-2019 | 2020-2022 | 2023-2026 |
|---|---:|---:|---:|---:|
| Social | +1.22 | +1.62 | +1.98 | +2.01 |
| Narrative & art | +0.94 | +0.88 | +0.89 | +0.98 |
| Genre-specific | +0.48 | +0.65 | +0.63 | +0.66 |
| Verdicts & style | +0.42 | +0.36 | +0.41 | +0.52 |
| Critique & comparison | -0.14 | -0.04 | -0.08 | -0.08 |
| Gameplay | +0.10 | -0.18 | -0.32 | -0.39 |
| Value | -0.51 | -0.56 | -0.47 | -0.48 |
| Problems | -1.75 | -1.71 | -1.80 | -1.78 |

Figures: `coef_all-mpnet-base-v2_k20_families.png`, `coef_period_all-mpnet-base-v2_k20_families.png`.

## Rankings

Prior Beta(6.83, 1.41), mean 82.9%. Per-year top/bottom 5 in `rankings_all-mpnet-base-v2_k20_families.md`; full list in `rankings_all-mpnet-base-v2_k20_families.csv`; figure `rankings_shrinkage_all-mpnet-base-v2_k20_families.png`.

## Big Walk case study

46,719 English reviews (33,528 before 2026-11-09, 13,191 on or after). % positive before: 95.9%; first 3 weeks after: 92.7%. Reviews mentioning AI: 3.0% before, 15.5% after.

Theme with the highest AI-mention rate: **Gameplay**.

Theme shares before vs. the first 3 weeks after (reviews with text):

| Theme | Before | After | Change |
|---|---:|---:|---:|
| Gameplay | 7.2% | 12.3% | +5.1% |
| Problems | 6.0% | 7.6% | +1.6% |
| Social | 12.0% | 13.2% | +1.2% |
| Critique & comparison | 2.8% | 3.1% | +0.3% |
| Value | 1.8% | 1.8% | -0.0% |
| Genre-specific | 9.2% | 7.6% | -1.6% |
| Verdicts & style | 34.4% | 32.0% | -2.4% |
| Narrative & art | 26.7% | 22.3% | -4.3% |

Most negative reviews in one day: 503 on 2026-12-11. Figure `bigwalk_all-mpnet-base-v2_k20_families.png`; daily table `bigwalk_daily_all-mpnet-base-v2_k20_families.csv`.
