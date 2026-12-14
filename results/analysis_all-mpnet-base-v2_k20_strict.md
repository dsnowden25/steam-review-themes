# Analysis: all-mpnet-base-v2, K = 20

Main-sample reviews with text: 533,602 from 1,302 games; 82.7% positive.

## Strict subset (robustness)

Kept 315,182 of 533,602 reviews (59%). Dropped (overlapping): under 1 hour played 46,796; not a Steam purchase 82,457; received for free 14,081; mainly Verdicts & style 122,044.

## RQ3: themes and positive reviews

L2 logistic regression, C = 1.0 (3-fold CV grouped by game; log loss by C: 0.01: 0.3627, 0.1: 0.3619, 1.0: 0.3618, 10.0: 0.3619). Test set: 63,964 reviews from 261 held-out games.

| Model | Accuracy | AUC | Log loss |
|---|---:|---:|---:|
| L2 logistic: controls only | 0.826 | 0.687 | 0.4283 |
| L2 logistic: themes only | 0.833 | 0.804 | 0.3698 |
| L2 logistic: themes + controls | 0.839 | 0.828 | 0.3523 |
| neural net (64-32) on themes + controls | 0.841 | 0.833 | 0.3501 |
| always predict majority class | 0.830 | 0.500 | 0.4562 |

**Theme coefficients** (log-odds vs. the average theme; 95% CI from 30 game-bootstrap refits; full data):

| Theme | Coef | 95% CI | Odds ratio |
|---|---:|---|---:|
| Fun with friends (T12) | +1.69 | [+1.51, +1.81] | 5.43 |
| Comparisons: sequels & similar games (T5) | +1.60 | [+1.49, +1.72] | 4.97 |
| Gameplay depth: strategy, tactics, shooters (T18) | +1.11 | [+1.01, +1.15] | 3.03 |
| Jokes & absurd anecdotes (T9) | +1.06 | [+0.87, +1.65] | 2.90 |
| Scored verdicts: story, gameplay, graphics (x/10) (T2) | +1.00 | [+0.92, +1.05] | 2.73 |
| Puzzles & short games (T10) | +0.99 | [+0.80, +1.11] | 2.70 |
| Narrative experience: story, horror, visual novels (T19) | +0.90 | [+0.79, +0.98] | 2.47 |
| Story, art, music & nostalgia (T7) | +0.38 | [+0.30, +0.45] | 1.47 |
| Hyperbole: best/worst game ever (T13) | +0.18 | [+0.05, +0.41] | 1.20 |
| Racing, driving & VR (T14) | +0.15 | [+0.05, +0.24] | 1.16 |
| Short reactions: fun, hard, addictive (T6) | +0.10 | [+0.03, +0.26] | 1.10 |
| Generic praise: good game (T3) | +0.01 | [+0.01, +0.01] | 1.01 |
| Superlative: best game I've played (T1) | +0.00 | [+0.00, +0.00] | 1.00 |
| Lukewarm one-liners: it's okay (T4) | -0.00 | [-0.03, +0.02] | 1.00 |
| Non-English & filler text (T17) | -0.02 | [-0.14, +0.07] | 0.98 |
| Price, value & playtime (T0) | -0.66 | [-0.74, -0.58] | 0.52 |
| Long critique: pros/cons & value (T16) | -1.25 | [-1.36, -1.20] | 0.29 |
| Mechanics, difficulty & grind (T8) | -1.34 | [-1.44, -1.29] | 0.26 |
| Multiplayer, servers & developer support (T15) | -1.83 | [-1.91, -1.78] | 0.16 |
| Technical problems: crashes, performance, controls (T11) | -2.19 | [-2.27, -2.14] | 0.11 |

**Controls** (continuous ones standardized: coefficient per 1 SD):

| Feature | Coef | 95% CI |
|---|---:|---|
| early_access | -1.042 | [-1.439, -0.534] |
| words_log | -0.476 | [-0.496, -0.458] |
| is_free | -0.390 | [-1.059, +0.349] |
| genre_free_to_play | -0.371 | [-0.852, +0.206] |
| genre_massively_multiplayer | -0.312 | [-0.564, -0.045] |
| multiplayer | -0.277 | [-0.421, -0.212] |
| genre_rpg | -0.218 | [-0.346, -0.142] |
| price_log | -0.195 | [-0.307, -0.093] |
| genre_adventure | -0.183 | [-0.313, -0.080] |
| genre_strategy | -0.140 | [-0.236, -0.036] |
| author_reviews_log | -0.125 | [-0.140, -0.110] |
| genre_sports | -0.104 | [-0.304, +0.149] |
| languages_log | -0.071 | [-0.141, -0.023] |
| publisher_titles_log | -0.043 | [-0.118, +0.020] |
| is_sequel | -0.030 | [-0.158, +0.084] |
| genre_simulation | -0.022 | [-0.130, +0.039] |
| dev_prior_log | -0.012 | [-0.070, +0.055] |
| free_copy | +0.000 | [+0.000, +0.000] |
| genre_violent | +0.017 | [-0.004, +0.065] |
| self_published | +0.074 | [-0.041, +0.211] |
| genre_racing | +0.112 | [-0.057, +0.342] |
| genre_action | +0.118 | [+0.036, +0.202] |
| genre_indie | +0.122 | [+0.021, +0.192] |
| popularity_log | +0.144 | [+0.085, +0.180] |
| genre_gore | +0.148 | [-0.050, +0.415] |
| genre_casual | +0.154 | [+0.039, +0.249] |
| playtime_log | +0.268 | [+0.224, +0.326] |
| single_player | +0.486 | [+0.354, +0.679] |
| ea_review | +0.967 | [+0.536, +1.274] |

**By review period** (separate model per period, same features and C):

| Theme | 2014-2016 | 2017-2019 | 2020-2022 | 2023-2026 |
|---|---:|---:|---:|---:|
| Fun with friends (T12) | +1.12 | +1.40 | +1.85 | +1.71 |
| Comparisons: sequels & similar games (T5) | +1.54 | +1.68 | +1.51 | +1.63 |
| Gameplay depth: strategy, tactics, shooters (T18) | +1.05 | +1.05 | +1.05 | +1.12 |
| Jokes & absurd anecdotes (T9) | +0.66 | +0.73 | +0.93 | +1.19 |
| Scored verdicts: story, gameplay, graphics (x/10) (T2) | +0.95 | +0.94 | +0.96 | +1.02 |
| Puzzles & short games (T10) | +0.69 | +0.90 | +1.00 | +1.05 |
| Narrative experience: story, horror, visual novels (T19) | +1.09 | +0.90 | +0.83 | +0.90 |
| Story, art, music & nostalgia (T7) | +0.43 | +0.39 | +0.37 | +0.36 |
| Hyperbole: best/worst game ever (T13) | -0.04 | +0.22 | +0.28 | +0.17 |
| Racing, driving & VR (T14) | +0.12 | +0.26 | +0.21 | +0.09 |
| Short reactions: fun, hard, addictive (T6) | -0.32 | +0.21 | -0.03 | +0.14 |
| Generic praise: good game (T3) | +0.01 | +0.00 | +0.01 | +0.01 |
| Superlative: best game I've played (T1) | +0.00 | +0.00 | +0.00 | +0.00 |
| Lukewarm one-liners: it's okay (T4) | +0.01 | -0.06 | +0.02 | +0.01 |
| Non-English & filler text (T17) | -0.01 | -0.04 | -0.01 | -0.01 |
| Price, value & playtime (T0) | -0.52 | -0.74 | -0.62 | -0.69 |
| Long critique: pros/cons & value (T16) | -1.04 | -1.12 | -1.24 | -1.34 |
| Mechanics, difficulty & grind (T8) | -1.03 | -1.32 | -1.29 | -1.37 |
| Multiplayer, servers & developer support (T15) | -1.64 | -1.76 | -1.76 | -1.87 |
| Technical problems: crashes, performance, controls (T11) | -2.00 | -2.06 | -2.21 | -2.25 |

Figures: `coef_all-mpnet-base-v2_k20_strict.png`, `coef_period_all-mpnet-base-v2_k20_strict.png`.

**Compared with the main run:** theme coefficients rank correlation (Spearman) 0.70; same sign for 16 of 20 themes.

| Theme | Main | Strict |
|---|---:|---:|
| Generic praise: good game (T3) | +2.68 | +0.01 |
| Superlative: best game I've played (T1) | +1.93 | +0.00 |
| Fun with friends (T12) | +1.46 | +1.69 |
| Comparisons: sequels & similar games (T5) | +1.29 | +1.60 |
| Gameplay depth: strategy, tactics, shooters (T18) | +0.84 | +1.11 |
| Puzzles & short games (T10) | +0.77 | +0.99 |
| Scored verdicts: story, gameplay, graphics (x/10) (T2) | +0.73 | +1.00 |
| Narrative experience: story, horror, visual novels (T19) | +0.67 | +0.90 |
| Lukewarm one-liners: it's okay (T4) | +0.48 | -0.00 |
| Jokes & absurd anecdotes (T9) | +0.47 | +1.06 |
| Story, art, music & nostalgia (T7) | +0.19 | +0.38 |
| Non-English & filler text (T17) | -0.10 | -0.02 |
| Racing, driving & VR (T14) | -0.20 | +0.15 |
| Short reactions: fun, hard, addictive (T6) | -0.23 | +0.10 |
| Hyperbole: best/worst game ever (T13) | -0.53 | +0.18 |
| Price, value & playtime (T0) | -0.91 | -0.66 |
| Mechanics, difficulty & grind (T8) | -1.53 | -1.34 |
| Long critique: pros/cons & value (T16) | -1.53 | -1.25 |
| Multiplayer, servers & developer support (T15) | -1.98 | -1.83 |
| Technical problems: crashes, performance, controls (T11) | -2.45 | -2.19 |