# Submitted alphas (BRAIN account)

Total submitted: **4** / 20  ·  updated 2026-06-06 04:58:40

| # | name | alpha_id | Sharpe | fitness | turnover | settings | expression |
|---|------|----------|--------|---------|----------|----------|------------|
| 1 | TOP3000-ensemble-ens_dualcore_m16 | JjdYGjpm | +2.22 | +1.48 | 0.323 | decay=8 neut=SUBINDUSTRY trunc=0.005 | `0.35 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20)) * (1 - ts_rank(returns, 60))) + 0.35 * rank(ts_rank(volume, 20) * (1 - ts_rank((close + high) - low, 10)) * (1 - ts_rank(returns, 20))) + 0.3 * rank(-1 * composite_factor_score_derivative)` |
| 2 | TOP3000-ensemble-ens_LW_m16x2 | O09qG08R | +1.83 | +1.55 | 0.155 | decay=8 neut=SUBINDUSTRY trunc=0.005 | `0.4 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20)) * (1 - ts_rank(returns, 60))) + 0.3 * rank(-1 * composite_factor_score_derivative) + 0.3 * rank(-1 * analyst_revision_rank_derivative)` |
| 3 | TOP3000-ensemble-ens_multidiluter | bl9VWR3Z | +1.89 | +1.07 | 0.335 | decay=8 neut=SUBINDUSTRY trunc=0.005 | `0.5 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20)) * (1 - ts_rank(returns, 60))) + 0.25 * rank(change_in_eps_surprise) + 0.25 * rank(-1 * ts_zscore(abnormal_return_earnings_release, 22))` |
| 4 | 01-pv_revert-mean_reversion_vwap | KPLYaLAk | +1.45 | +1.23 | 0.271 | decay=0 neut=MARKET trunc=0.1 | `scale((ts_sum(close, 7) / 7) - close) + 20 * scale(ts_corr(vwap, ts_delay(close, 5), 230))` |
