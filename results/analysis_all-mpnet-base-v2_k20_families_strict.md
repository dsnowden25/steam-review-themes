# Analysis: all-mpnet-base-v2, K = 20 (theme families)

Main-sample reviews with text: 533,602 from 1,302 games; 82.7% positive.

## Strict subset (robustness)

Kept 315,039 of 533,602 reviews (59%). Dropped (overlapping): under 1 hour played 46,796; not a Steam purchase 82,457; received for free 14,081; mainly Verdicts & style 122,247.

## RQ3: themes and positive reviews

L2 logistic regression, C = 0.1 (3-fold CV grouped by game; log loss by C: 0.01: 0.3956, 0.1: 0.3956, 1.0: 0.3957, 10.0: 0.3957). Test set: 63,932 reviews from 261 held-out games.

| Model | Accuracy | AUC | Log loss |
|---|---:|---:|---:|
| L2 logistic: controls only | 0.826 | 0.687 | 0.4283 |
| L2 logistic: themes only | 0.830 | 0.730 | 0.4082 |
| L2 logistic: themes + controls | 0.834 | 0.775 | 0.3861 |
| neural net (64-32) on themes + controls | 0.827 | 0.777 | 0.3967 |
| always predict majority class | 0.830 | 0.500 | 0.4562 |

**Theme coefficients** (log-odds vs. the average theme; 95% CI from 30 game-bootstrap refits; full data):

| Theme | Coef | 95% CI | Odds ratio |
|---|---:|---|---:|
| Social | +1.99 | [+1.86, +2.12] | 7.34 |
| Narrative & art | +0.99 | [+0.93, +1.04] | 2.70 |
| Genre-specific | +0.76 | [+0.68, +0.84] | 2.14 |
| Verdicts & style | +0.18 | [-0.03, +0.41] | 1.20 |
| Critique & comparison | -0.04 | [-0.12, +0.01] | 0.96 |
| Gameplay | -0.24 | [-0.31, -0.19] | 0.79 |
| Value | -0.43 | [-0.47, -0.37] | 0.65 |
| Problems | -1.74 | [-1.80, -1.70] | 0.18 |

**Controls** (continuous ones standardized: coefficient per 1 SD):

| Feature | Coef | 95% CI |
|---|---:|---|
| early_access | -0.941 | [-1.221, -0.410] |
| is_free | -0.480 | [-1.239, +0.217] |
| words_log | -0.475 | [-0.493, -0.462] |
| genre_free_to_play | -0.303 | [-0.777, +0.273] |
| multiplayer | -0.297 | [-0.431, -0.220] |
| genre_massively_multiplayer | -0.289 | [-0.563, -0.049] |
| price_log | -0.190 | [-0.301, -0.088] |
| genre_rpg | -0.189 | [-0.311, -0.100] |
| genre_sports | -0.173 | [-0.359, +0.042] |
| genre_adventure | -0.169 | [-0.310, -0.072] |
| genre_simulation | -0.169 | [-0.262, -0.108] |
| author_reviews_log | -0.117 | [-0.131, -0.102] |
| languages_log | -0.073 | [-0.140, -0.030] |
| is_sequel | -0.059 | [-0.176, +0.082] |
| genre_strategy | -0.049 | [-0.141, +0.064] |
| publisher_titles_log | -0.030 | [-0.105, +0.032] |
| dev_prior_log | -0.023 | [-0.081, +0.044] |
| genre_violent | -0.010 | [-0.033, +0.000] |
| free_copy | +0.000 | [+0.000, +0.000] |
| genre_gore | +0.039 | [-0.086, +0.172] |
| genre_racing | +0.039 | [-0.158, +0.254] |
| genre_casual | +0.066 | [-0.059, +0.141] |
| self_published | +0.075 | [-0.028, +0.216] |
| genre_action | +0.102 | [+0.017, +0.206] |
| popularity_log | +0.110 | [+0.051, +0.151] |
| genre_indie | +0.189 | [+0.074, +0.270] |
| playtime_log | +0.279 | [+0.230, +0.339] |
| single_player | +0.457 | [+0.315, +0.640] |
| ea_review | +0.744 | [+0.269, +0.980] |

**By review period** (separate model per period, same features and C):

| Theme | 2014-2016 | 2017-2019 | 2020-2022 | 2023-2026 |
|---|---:|---:|---:|---:|
| Social | +0.98 | +1.43 | +1.81 | +1.99 |
| Narrative & art | +0.93 | +0.90 | +0.87 | +0.98 |
| Genre-specific | +0.48 | +0.74 | +0.76 | +0.74 |
| Verdicts & style | -0.10 | -0.04 | +0.04 | +0.32 |
| Critique & comparison | -0.12 | -0.04 | -0.06 | -0.07 |
| Gameplay | +0.19 | -0.09 | -0.24 | -0.35 |
| Value | -0.41 | -0.54 | -0.45 | -0.44 |
| Problems | -1.68 | -1.69 | -1.79 | -1.77 |

Figures: `coef_all-mpnet-base-v2_k20_families_strict.png`, `coef_period_all-mpnet-base-v2_k20_families_strict.png`.

**Compared with the main run:** theme coefficients rank correlation (Spearman) 1.00; same sign for 8 of 8 themes.

| Theme | Main | Strict |
|---|---:|---:|
| Social | +1.98 | +1.99 |
| Narrative & art | +0.97 | +0.99 |
| Genre-specific | +0.67 | +0.76 |
| Verdicts & style | +0.50 | +0.18 |
| Critique & comparison | -0.06 | -0.04 |
| Gameplay | -0.29 | -0.24 |
| Value | -0.48 | -0.43 |
| Problems | -1.76 | -1.74 |