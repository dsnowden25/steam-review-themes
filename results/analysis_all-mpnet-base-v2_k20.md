# Analysis: all-mpnet-base-v2, K = 20

Main-sample reviews with text: 533,602 from 1,302 games; 82.7% positive.

## RQ2: themes

Share = average theme probability over main-sample reviews with text. % positive weights each review by its theme probability.

| Theme | Share | % positive |
|---|---:|---:|
| Mechanics, difficulty & grind (T8) | 9.3% | 70.2% |
| Long critique: pros/cons & value (T16) | 8.6% | 58.7% |
| Jokes & absurd anecdotes (T9) | 7.4% | 93.7% |
| Narrative experience: story, horror, visual novels (T19) | 7.0% | 92.2% |
| Comparisons: sequels & similar games (T5) | 6.8% | 95.4% |
| Gameplay depth: strategy, tactics, shooters (T18) | 6.5% | 91.4% |
| Multiplayer, servers & developer support (T15) | 5.8% | 57.1% |
| Scored verdicts: story, gameplay, graphics (x/10) (T2) | 5.6% | 91.2% |
| Story, art, music & nostalgia (T7) | 5.3% | 92.2% |
| Racing, driving & VR (T14) | 5.2% | 85.3% |
| Puzzles & short games (T10) | 4.8% | 94.3% |
| Technical problems: crashes, performance, controls (T11) | 4.7% | 43.0% |
| Hyperbole: best/worst game ever (T13) | 4.3% | 88.8% |
| Non-English & filler text (T17) | 4.1% | 92.0% |
| Price, value & playtime (T0) | 4.0% | 81.5% |
| Short reactions: fun, hard, addictive (T6) | 3.9% | 91.7% |
| Fun with friends (T12) | 3.6% | 97.4% |
| Generic praise: good game (T3) | 1.3% | 99.8% |
| Lukewarm one-liners: it's okay (T4) | 1.1% | 96.0% |
| Superlative: best game I've played (T1) | 0.8% | 99.6% |

Figures: `prevalence_year_all-mpnet-base-v2_k20.png`, `prevalence_genre_all-mpnet-base-v2_k20.png`. Tables: `prevalence_year/genre/tier_all-mpnet-base-v2_k20.csv`.

## RQ3: themes and positive reviews

L2 logistic regression, C = 1.0 (3-fold CV grouped by game; log loss by C: 0.01: 0.3515, 0.1: 0.3503, 1.0: 0.3502, 10.0: 0.3502). Test set: 109,135 reviews from 261 held-out games.

| Model | Accuracy | AUC | Log loss |
|---|---:|---:|---:|
| L2 logistic: controls only | 0.827 | 0.719 | 0.4142 |
| L2 logistic: themes only | 0.839 | 0.800 | 0.3676 |
| L2 logistic: themes + controls | 0.849 | 0.832 | 0.3453 |
| neural net (64-32) on themes + controls | 0.849 | 0.840 | 0.3433 |
| always predict majority class | 0.831 | 0.500 | 0.4545 |

**Theme coefficients** (log-odds vs. the average theme; 95% CI from 30 game-bootstrap refits; full data):

| Theme | Coef | 95% CI | Odds ratio |
|---|---:|---|---:|
| Generic praise: good game (T3) | +2.68 | [+2.43, +3.05] | 14.65 |
| Superlative: best game I've played (T1) | +1.93 | [+1.74, +2.30] | 6.88 |
| Fun with friends (T12) | +1.46 | [+1.35, +1.60] | 4.31 |
| Comparisons: sequels & similar games (T5) | +1.29 | [+1.18, +1.38] | 3.64 |
| Gameplay depth: strategy, tactics, shooters (T18) | +0.84 | [+0.77, +0.88] | 2.31 |
| Puzzles & short games (T10) | +0.77 | [+0.63, +0.87] | 2.15 |
| Scored verdicts: story, gameplay, graphics (x/10) (T2) | +0.73 | [+0.65, +0.79] | 2.07 |
| Narrative experience: story, horror, visual novels (T19) | +0.67 | [+0.58, +0.73] | 1.95 |
| Lukewarm one-liners: it's okay (T4) | +0.48 | [+0.29, +0.66] | 1.61 |
| Jokes & absurd anecdotes (T9) | +0.47 | [+0.39, +0.53] | 1.61 |
| Story, art, music & nostalgia (T7) | +0.19 | [+0.14, +0.26] | 1.21 |
| Non-English & filler text (T17) | -0.10 | [-0.19, -0.02] | 0.90 |
| Racing, driving & VR (T14) | -0.20 | [-0.30, -0.09] | 0.82 |
| Short reactions: fun, hard, addictive (T6) | -0.23 | [-0.30, -0.17] | 0.79 |
| Hyperbole: best/worst game ever (T13) | -0.53 | [-0.60, -0.46] | 0.59 |
| Price, value & playtime (T0) | -0.91 | [-0.98, -0.85] | 0.40 |
| Mechanics, difficulty & grind (T8) | -1.53 | [-1.59, -1.48] | 0.22 |
| Long critique: pros/cons & value (T16) | -1.53 | [-1.62, -1.47] | 0.22 |
| Multiplayer, servers & developer support (T15) | -1.98 | [-2.07, -1.93] | 0.14 |
| Technical problems: crashes, performance, controls (T11) | -2.45 | [-2.51, -2.39] | 0.09 |

**Controls** (continuous ones standardized: coefficient per 1 SD):

| Feature | Coef | 95% CI |
|---|---:|---|
| early_access | -1.009 | [-1.463, -0.755] |
| genre_free_to_play | -0.469 | [-0.852, -0.046] |
| words_log | -0.429 | [-0.446, -0.415] |
| genre_massively_multiplayer | -0.345 | [-0.571, -0.078] |
| multiplayer | -0.317 | [-0.422, -0.252] |
| genre_rpg | -0.242 | [-0.357, -0.169] |
| genre_adventure | -0.167 | [-0.297, -0.071] |
| author_reviews_log | -0.158 | [-0.172, -0.146] |
| genre_strategy | -0.133 | [-0.226, -0.038] |
| price_log | -0.122 | [-0.212, -0.022] |
| is_free | -0.081 | [-0.572, +0.484] |
| publisher_titles_log | -0.048 | [-0.120, +0.011] |
| genre_sports | -0.046 | [-0.269, +0.173] |
| languages_log | -0.046 | [-0.106, -0.000] |
| is_sequel | -0.042 | [-0.155, +0.069] |
| genre_simulation | -0.037 | [-0.145, +0.016] |
| dev_prior_log | -0.006 | [-0.054, +0.058] |
| genre_violent | +0.046 | [+0.000, +0.191] |
| self_published | +0.061 | [-0.039, +0.203] |
| genre_action | +0.072 | [-0.033, +0.154] |
| free_copy | +0.090 | [-0.062, +0.203] |
| genre_racing | +0.101 | [-0.043, +0.284] |
| genre_gore | +0.102 | [-0.271, +0.530] |
| genre_indie | +0.149 | [+0.052, +0.217] |
| popularity_log | +0.153 | [+0.106, +0.189] |
| genre_casual | +0.167 | [+0.057, +0.251] |
| playtime_log | +0.444 | [+0.392, +0.504] |
| single_player | +0.514 | [+0.400, +0.700] |
| ea_review | +0.934 | [+0.685, +1.283] |

**By review period** (separate model per period, same features and C):

| Theme | 2014-2016 | 2017-2019 | 2020-2022 | 2023-2026 |
|---|---:|---:|---:|---:|
| Generic praise: good game (T3) | +2.16 | +2.65 | +2.35 | +2.65 |
| Superlative: best game I've played (T1) | +1.28 | +1.77 | +1.72 | +1.99 |
| Fun with friends (T12) | +1.10 | +1.37 | +1.68 | +1.49 |
| Comparisons: sequels & similar games (T5) | +1.23 | +1.40 | +1.23 | +1.31 |
| Gameplay depth: strategy, tactics, shooters (T18) | +0.91 | +0.80 | +0.73 | +0.89 |
| Puzzles & short games (T10) | +0.55 | +0.76 | +0.84 | +0.77 |
| Scored verdicts: story, gameplay, graphics (x/10) (T2) | +0.77 | +0.70 | +0.71 | +0.75 |
| Narrative experience: story, horror, visual novels (T19) | +0.81 | +0.68 | +0.64 | +0.67 |
| Lukewarm one-liners: it's okay (T4) | +0.50 | +0.11 | +0.61 | +0.57 |
| Jokes & absurd anecdotes (T9) | +0.81 | +0.33 | +0.48 | +0.46 |
| Story, art, music & nostalgia (T7) | +0.34 | +0.22 | +0.26 | +0.15 |
| Non-English & filler text (T17) | -0.04 | -0.10 | -0.11 | -0.11 |
| Racing, driving & VR (T14) | -0.13 | -0.10 | -0.20 | -0.23 |
| Short reactions: fun, hard, addictive (T6) | -0.66 | -0.31 | -0.22 | -0.19 |
| Hyperbole: best/worst game ever (T13) | -0.60 | -0.54 | -0.49 | -0.52 |
| Price, value & playtime (T0) | -0.78 | -0.92 | -0.81 | -0.93 |
| Mechanics, difficulty & grind (T8) | -1.17 | -1.46 | -1.43 | -1.57 |
| Long critique: pros/cons & value (T16) | -1.31 | -1.36 | -1.52 | -1.60 |
| Multiplayer, servers & developer support (T15) | -1.85 | -1.85 | -1.87 | -2.04 |
| Technical problems: crashes, performance, controls (T11) | -2.21 | -2.31 | -2.46 | -2.48 |

Figures: `coef_all-mpnet-base-v2_k20.png`, `coef_period_all-mpnet-base-v2_k20.png`.

## Rankings

Prior Beta(6.83, 1.41), mean 82.9%. Per-year top/bottom 5 in `rankings_all-mpnet-base-v2_k20.md`; full list in `rankings_all-mpnet-base-v2_k20.csv`; figure `rankings_shrinkage_all-mpnet-base-v2_k20.png`.

## Big Walk case study

46,719 English reviews (33,528 before 2026-11-09, 13,191 on or after). % positive before: 95.9%; first 3 weeks after: 92.7%. Reviews mentioning AI: 3.0% before, 15.5% after.

Theme with the highest AI-mention rate: **Long critique: pros/cons & value (T16)**.

Theme shares before vs. the first 3 weeks after (reviews with text):

| Theme | Before | After | Change |
|---|---:|---:|---:|
| Mechanics, difficulty & grind (T8) | 5.7% | 11.2% | +5.5% |
| Multiplayer, servers & developer support (T15) | 5.0% | 7.1% | +2.1% |
| Fun with friends (T12) | 12.0% | 13.2% | +1.2% |
| Long critique: pros/cons & value (T16) | 0.6% | 1.4% | +0.7% |
| Comparisons: sequels & similar games (T5) | 0.8% | 0.9% | +0.2% |
| Non-English & filler text (T17) | 3.5% | 3.5% | +0.0% |
| Generic praise: good game (T3) | 0.6% | 0.7% | +0.0% |
| Price, value & playtime (T0) | 1.8% | 1.8% | -0.0% |
| Jokes & absurd anecdotes (T9) | 13.1% | 13.0% | -0.1% |
| Lukewarm one-liners: it's okay (T4) | 0.6% | 0.5% | -0.1% |
| Gameplay depth: strategy, tactics, shooters (T18) | 1.5% | 1.2% | -0.3% |
| Superlative: best game I've played (T1) | 1.4% | 0.9% | -0.5% |
| Technical problems: crashes, performance, controls (T11) | 1.0% | 0.5% | -0.5% |
| Story, art, music & nostalgia (T7) | 3.5% | 3.0% | -0.5% |
| Scored verdicts: story, gameplay, graphics (x/10) (T2) | 1.4% | 0.9% | -0.5% |
| Short reactions: fun, hard, addictive (T6) | 8.1% | 7.5% | -0.6% |
| Puzzles & short games (T10) | 5.4% | 4.6% | -0.8% |
| Racing, driving & VR (T14) | 3.8% | 3.0% | -0.8% |
| Hyperbole: best/worst game ever (T13) | 7.1% | 5.9% | -1.2% |
| Narrative experience: story, horror, visual novels (T19) | 23.1% | 19.3% | -3.8% |

Most negative reviews in one day: 503 on 2026-12-11. Figure `bigwalk_all-mpnet-base-v2_k20.png`; daily table `bigwalk_daily_all-mpnet-base-v2_k20.csv`.
