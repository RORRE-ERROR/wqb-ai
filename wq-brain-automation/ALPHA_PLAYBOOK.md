# Alpha Playbook — how to make a submittable WorldQuant BRAIN alpha

A living record of what actually works, built from (a) our own simulations on this
account and (b) internet/quant-community advice that we verified. Tags:
**[SIM]** = learned from our simulations · **[WEB]** = community advice we confirmed.
Account context: **USA only**, delay 0/1, universes TOP3000/1000/500/200.

Refresh the empirical section anytime with: `python3 playbook_stats.py`.

---

## 1. The bar — "submittable" = passes BRAIN's benchmarks  [SIM, verified live]
An alpha is submittable only if ALL of these checks PASS (USA, delay 1):
- **LOW_SHARPE**: Sharpe ≥ **1.25**
- **LOW_FITNESS**: fitness ≥ **1.0**
- **HIGH_TURNOVER**: turnover ≤ **0.70**  (and LOW_TURNOVER ≥ 0.01)
- **LOW_SUB_UNIVERSE_SHARPE**: sub-universe Sharpe ≥ ~0.6–0.8
- **SELF_CORRELATION**: < 0.7 vs your own *live* alphas
- **CONCENTRATED_WEIGHT**, **MATCHES_COMPETITION**: pass
Grade (AVERAGE/GOOD/…) does NOT gate submission — only the checks do.

## 2. The fitness formula is the whole game  [WEB, confirmed]
```
fitness = Sharpe × sqrt( |returns| / max(turnover, 0.125) )
```
Consequences we verified [SIM]:
- **Low-return signals can NOT reach fitness 1.0**, no matter the decay. Pure
  price/volume *correlation* alphas (returns ~0.04) topped out at fitness ~0.3.
- **Turnover is the master lever.** Pushing turnover down (via `decay`) raises
  fitness *and* clears HIGH_TURNOVER at the same time. Sweet spot ≈ 0.10–0.30
  (below 0.125 fitness stops improving from turnover).
- You need **real returns** (≈0.10+) → favour high-return structures (mean
  reversion, fundamental ratios with low truncation), not weak correlations.

## 3. Settings wisdom (sweep these — they move the metrics, expression fixed)
- **Truncation = 0.01** is the diversity/fitness sweet spot for TOP3000. [WEB,
  high impact] Using 0.08 was our biggest early mistake — it capped fitness. Use
  0.01 for liquid universes; 0.05–0.10 for smaller/illiquid.
- **Neutralization is a major fitness lever.** [WEB+SIM] Sweep
  MARKET / SECTOR / SUBINDUSTRY / INDUSTRY / NONE. **MARKET often maximizes
  fitness** (it strips beta and balances long/short on pure edge); SUBINDUSTRY is
  a solid default. Example [SIM]: #32 went from fitness 1.03 (INDUSTRY) to 1.50
  (MARKET) on the same expression.
- **Decay** controls turnover: 0–5 for fundamentals/model data; 10–20 for
  news/sentiment or any high-turnover price signal. [WEB+SIM]
- **Delay**: 1 is default; **delay 0** is a *separate* space (often higher Sharpe)
  for price/volume — use it as extra capacity.
- **Universe**: each (region, universe, delay) is its OWN correlation pool, so the
  same structure can submit once per space. This account → 6 USA spaces. [SIM]
- **Test period**: leave default (`P0Y`); not a submittability lever here.

## 4. What kinds of alphas actually clear the bar
- ⚠️ **CORRECTION [SIM, 2026-06-06]: fundamental ratios do NOT transfer to this
  account.** The reference list's `-rank(ebit/capex)` etc. (reported fitness
  1.5–2.3) gave only **Sharpe 0.08–0.36, fitness 0.03–0.22, mean Sharpe −0.13**
  across 60 sims here — regardless of truncation/neutralization. Likely different
  era/field conventions (e.g. capex sign). **Do NOT prioritize fundamentals on
  this account.** Truncation 0.01 still helps turnover, but it can't create signal
  that isn't there. Keep fundamentals LAST in the pool.
- ✅ **What DID clear on this account [SIM]:** high-return PRICE/VOLUME structures.
  - **Mean reversion + lead-lag (Kakushadze #32)** — the proven winner here,
    fitness up to 1.50 (decay0/MARKET): `scale(ts_sum(close,7)/7 - close) +
    20*scale(ts_corr(vwap, ts_delay(close,5),230))`. Our one live alpha.
  - `#35` composite (Sharpe 1.82, fit 0.71), `#43` rev×liquidity (1.64/0.56) —
    close; need turnover trimmed via decay.
  - (Original WEB advice retained below for other accounts/eras, but unverified here:
    `zscore(cash_st/debt_st)`, gross profit, `-ts_zscore(ebitda/assets,63)`, etc.)
- **Mean reversion of price vs its MA + a long-horizon lead-lag** (Kakushadze #32):
  `scale(ts_sum(close,7)/7 - close) + 20*scale(ts_corr(vwap, ts_delay(close,5),230))`
  → fitness up to 1.5 at decay0/MARKET. Our first live alpha. [SIM]
- **Reversal × volume, sign-compressed** (the team's structure):
  `signed_power(rank(reversal) * rank(volume_measure), 0.0027)` — the tiny exponent
  pushes positions toward their sign, lifting fitness/lowering turnover. [WEB/team]
- **Simple smoothed price/volume**: `-ts_delta(close,5)` at decay20/MARKET/0.01 →
  1.25/1.10; `(high+low)/2 - close` at decay10/MARKET → 1.80/1.03. [WEB]

## 4b. Refinement protocol — nudging a CLOSE alpha over the bar  [SIM]
When a base lands close (Sharpe ≥ 1.15, fitness 0.55–1.0 but blocked by
fitness/turnover), the runner auto-tries ~13 targeted variations before moving on
(if none work in ~13 sims, switch to another alpha — don't over-fit one):
- **Fitness/turnover too high → raise decay** (12/16/20/25). Lower turnover lifts
  fitness directly (fitness ∝ 1/√turnover) and clears HIGH_TURNOVER.
- **Correlation is the blocker → change neutralization** (MARKET/SECTOR/
  SUBINDUSTRY/NONE) so the *residual* signal (after stripping that risk factor) is
  decorrelated enough to clear; MARKET also tends to raise fitness.
- **Try different transforms** of the same idea: `zscore(E)`, `rank(E)`,
  `winsorize(E, std=4)`, `ts_zscore(E, 22)` — sometimes a transform stabilizes the
  signal and lifts fitness.
- **Vary look-back periods** of the input features (different MA/ts windows) to find
  a sweeter horizon. (Implemented per-structure in the pool via multiple windows.)
Implemented in `overnight.py` (`_is_close`, `_refinements`, `process_base`).

## 5. Correlation & diversity (the real ceiling once metrics pass)
> ⚠️ **DEFINITIVE FINDING [SIM 2026-06-06]: on this single USA account, this is the
> hard wall.** The ONLY family that clears fitness ≥ 1.0 here is #32 mean-reversion;
> a 2nd variant tested at Sharpe 1.35 / fitness 1.50 / turnover 0.15 — all metric
> checks PASS — but **SELF_CORRELATION = 0.98 vs limit 0.7 → REJECTED.** Every
> mean-reversion variant is ~98% correlated with the live one. Decorrelated
> families (corr, momentum, fundamentals) cap at fitness ~0.7 and don't clear.
> **Implication: a large submitted count (e.g. 50) is NOT achievable on one account
> — the team's 20 were spread across MULTIPLE accounts (no shared self-correlation).**
> To scale on one account you need genuinely NEW decorrelated signals that ALSO
> reach fitness 1.0 (hard), more datasets, or more regions/accounts.

- **SELF_CORRELATION at submit only counts your LIVE alphas** — not your unsubmitted
  ones. [SIM, important] BRAIN's `/check` endpoint reports correlation vs your own
  *unsubmitted* copies too, which is a FALSE POSITIVE: the fine-tune sweep creates
  ~27 near-identical copies, so each reads ~1.0 self-correlated with its siblings.
  Fix: let the real `submit()` be the arbiter (catch the 403); don't bail on
  `/check`'s SELF_CORRELATION. This cost us submissions before we caught it.
- **Submit only ONE setting per base structure** (siblings self-correlate). Get
  more submissions from DIFFERENT structures and from the SAME structure across
  DIFFERENT spaces (separate pools).
- Diversify economic theses (value / quality / leverage / reversal / momentum /
  liquidity) so alphas decorrelate within a space.

## 5c. Ceiling confirmed + a self-inflicted-429 lesson  [SIM 2026-06-06]
After ~160 sims across mean-reversion, correlation, momentum, intraday, volatility,
liquidity, and fundamental families: **only the #32 mean-reversion family clears
fitness ≥ 1.0, and it's correlation-capped at 1.** Best DECORRELATED candidate was
`comp35` at fitness 0.95 (still short). So on this single USA account the realistic
submittable count is **~1–few, not 50.** 50 requires multiple accounts/regions (how
the team got 20) or genuinely new datasets (news/sentiment/options/`mdf_*`).
**Concurrency cap is ~3** (tested: 1 of 5 concurrent started, 4×429).
**LESSON: stop restarting the runner.** Each kill orphans the in-flight sims, which
keep holding the ~3 BRAIN slots server-side → the relaunched run gets stuck in
escalating 429 backoff and makes ~zero progress until they drain (minutes). Edit +
ONE restart, then leave it alone. Churn = self-inflicted denial-of-service.

## 5d. BREAKTHROUGH — multi-diluter ensembles beat the correlation wall  [SIM 2026-06-06]
The "ceiling = 1" conclusion was WRONG. Submission #2 (`bl9VWR3Z`, fitness 1.07,
Sharpe 1.89) came from an ENSEMBLE that dilutes a strong reversal core with TWO
orthogonal factors:
```
0.5*rank(<strong reversal core>) + 0.25*rank(<orthogonal A>) + 0.25*rank(<orthogonal B>)
```
e.g. core = longwin #35 `ts_rank(volume,60)*(1-ts_rank((close+high)-low,20))*(1-ts_rank(returns,60))`,
A = `change_in_eps_surprise`, B = `-ts_zscore(abnormal_return_earnings_release,22)` (flipped PEAD),
at decay 8 / SUBINDUSTRY / trunc 0.005.
WHY it works: the reversal core supplies fitness (≥1.0) but correlates ~0.82 with
the live #32; each orthogonal diluter pulls the blend's PnL away from pure reversal.
- Single weak diluter (EPS only): corr 0.82 → 0.78 (not enough).
- Single "strong" diluter (flipped PEAD only): corr WORSE (0.92-0.96) — that factor
  shared reversal DNA. Diluter choice matters; test it.
- TWO different orthogonal diluters at 0.25 each: corr dropped under 0.7 → SUBMITTED.
**Recipe to mint more (each must stay <0.7 vs ALL live alphas):** vary the core
(#35 windows, #43, mr-ma) AND the orthogonal diluter PAIR (model77 factors:
change_in_eps_surprise, distress_risk_measure, cash_flow_return_on_invested_capital,
consensus_analyst_rating, coefficient_variation_fy1_eps, abnormal_return_earnings_release).
Diversity across cores+diluters = decorrelated submissions. model77 (3256 fields)
is the orthogonal-factor source; news12/news18/option9 also available (vector-typed).

## 5e. Session tally + remaining frontier  [SIM 2026-06-06]
LIVE = 2: `KPLYaLAk` (#32 mean-reversion, fit 1.23) + `bl9VWR3Z` (multi-diluter
ensemble, fit 1.07). Doubled from 1 this session via the ensemble breakthrough.
What's been EXHAUSTED (won't yield #3 on their own): reversal/#32 (corr-capped),
#35 family across windows/spaces (correlate with #2 or sub-1.0 fitness), correlation/
momentum/intraday/vol families (sub-1.0 fitness), fundamentals & model77 single
factors (weak/negative), news18 sentiment (noisy, high turnover, sub-universe fail).
BLOCKER for #3: only ONE strong fitness core exists (longwin #35); every submittable
ensemble leans on it → mutually correlated → ~2 is the practical cap from this core.
#3 needs a genuinely DIFFERENT strong decorrelated core. Untried: option9 (74 MATRIX?
fields), news12 buzz vectors via vec_*, combining two reversal cores, longer test
period (consultant) for stability. REALISTIC: ~2-3 on this single USA account; 50
needs multiple accounts/regions (the team's method) or richer orthogonal datasets.

## 5f. SCALING ENGINE — model16-flip diluters (2 -> 4 live)  [SIM 2026-06-06]
The diluter quality is everything. `model16` composites (24 MATRIX fields) are
NEGATIVE-Sharpe with rank() but very low turnover → **sign-flipped they are strong
(+0.8-0.9 Sharpe), orthogonal, low-turnover diluters** — far better than EPS/PEAD.
Using them in the ensemble recipe raised fitness AND dropped correlation:
- `O09qG08R` fit 1.55 / Sharpe 1.83 / GOOD / SELF_CORR 0.66:
  `0.4*rank(longwin35) + 0.3*rank(-composite_factor_score_derivative) + 0.3*rank(-analyst_revision_rank_derivative)`
- `JjdYGjpm` fit 1.48 / Sharpe 2.22 (dual-core):
  `0.35*rank(longwin35) + 0.35*rank(comp35_w20) + 0.3*rank(-composite_factor_score_derivative)`
**Recipe to mass-produce decorrelated submittables:** ensemble = 0.4*core + 0.3*D1 + 0.3*D2
(or 0.35*coreA + 0.35*coreB + 0.3*D) at decay8/SUBINDUSTRY/trunc0.005, TOP3000/d1.
- cores: longwin35, comp35_w20, comp35_w32 (vol×range×reversal at different windows)
- diluters D (use `-1 * <field>`): composite_factor_score_derivative,
  analyst_revision_rank_derivative, fscore_bfl_momentum, fscore_bfl_quality,
  earnings_certainty_rank_derivative, cashflow_efficiency_rank_derivative (model16);
  plus change_in_eps_surprise, -ts_zscore(abnormal_return_earnings_release,22) (model77).
Each distinct (core, diluter-pair) = a different PnL → many pass SELF_CORRELATION<0.7
vs the live set. Vary the pair each batch; push.py auto-submits + names winners.
The single-core ceiling is BROKEN — diversity now comes from the diluter combinatorics.

## 5g. Saturation at 4 — factor-family correlation  [SIM 2026-06-06]
After the engine reached 4 live, #5 stalled. Root cause: the 4 live cover the only
strong CORE (longwin35; 3 of 4 use it) AND the only strong DILUTER FAMILY
(analyst/valuation/momentum composites). New diluters tried for #5
(relative_valuation, momentum_analyst, price_momentum) are in that SAME family, so
ensembles correlate via BOTH core and diluters (best #5 attempt: fit 1.26 but
SELF_CORR 0.77; lowering core weight to 0.30 still rejected). Pure-composite cores
don't reach fitness 1.0. So **~4-5 is the practical ceiling on this single USA
account** with the data available. To go beyond needs a genuinely NEW orthogonal
strong factor family (none found across pv-structures, fundamentals, model16/77,
news, options) OR — the real unlock — MULTIPLE ACCOUNTS / REGIONS (each its own
SELF_CORRELATION pool; how the team reached 20). FINAL this run: 4 live
(KPLYaLAk #32; bl9VWR3Z, O09qG08R, JjdYGjpm ensembles), up 4x from 1.

## 5h. FINAL — option9 fails too; ceiling = 4 on this account  [SIM 2026-06-06]
option9 (put-call ratios pcr_oi_*/pcr_vol_*) was the last untapped orthogonal
family: weak (best Sharpe 0.64) + HIGH_TURNOVER + CONCENTRATED_WEIGHT +
LOW_SUB_UNIVERSE_SHARPE (options data too sparse on this account). EXHAUSTIVE
SEARCH COMPLETE — no further strong orthogonal family exists here. **FINAL: 4 live
submittable alphas on this single USA account (4x from 1).** To go beyond 4-5 the
ONLY real levers are: (a) more BRAIN accounts (each a separate SELF_CORRELATION
pool — the team's path to 20), (b) more regions (this account is USA-only), or
(c) richer/denser orthogonal datasets than this tier exposes. Further compute on
THIS account is not productive — stopped grinding. Re-engage the engine
(ALPHA_PLAYBOOK 5d/5f) when a new account/region/dataset is available.

## 6. Operational gotchas  [SIM]
- **`ts_min` / `ts_max` are NOT accessible on this tier** — any 101-alpha using
  them errors. (`ts_arg_max`/`ts_arg_min`, and element-wise `min`/`max` are fine.)
- **`adv30/40/50/60` don't exist — only `adv20`.** `cap`, `vwap`, `returns`,
  `open/high/low/close/volume` all work.
- **Low concurrency cap.** Keep `workers ≤ 2`. **Never kill the runner mid-sim** —
  killing orphans the sims already sent to BRAIN; they keep running server-side and
  hold your slots → `429 CONCURRENT_SIMULATION_LIMIT_EXCEEDED` for everything until
  they drain (minutes). Repeated restarts compound this.
- **Name every submission** (`PATCH /alphas/{id} {"name":...}`) so each is distinct.

## 7. The automation (this folder)
- `overnight.py` — pool of structures × valid spaces × settings grid; submits best
  qualifier per (structure, space), names + logs it. Resumable, crash-restarting.
- `run_forever.sh` — keeps `overnight.py` alive until target/deadline.
- `ledger.py` / `ledger.jsonl` — every simulation (the long-term memory).
- `submitted_alphas.md` — the live list of what passed BRAIN's benchmarks.
- `literature_alphas.py`, `refinements.py` — sourced structure libraries.
- To add structures when the pool runs dry: extend `overnight.build_pool()` with
  HIGH-RETURN forms (favour fundamental ratios @ trunc 0.01, mean-reversion,
  reversal×volume). Re-translate more from the 101 paper (avoid ts_min/ts_max).

## 8. Sources that paid off
- Kakushadze, "101 Formulaic Alphas" (arXiv:1601.00991) — WorldQuant's own.
- jglazar/notes (submitted_alphas.md, worldquant_seminar.md) — a real quant's
  submitted alphas + settings; source of the trunc-0.01 and fundamental-ratio wins.
- BRAIN community guides/seminar notes (neutralization & decay rules of thumb).
- Classic factors: Novy-Marx (gross profitability), Sloan (accruals),
  Cooper-Gulen-Schill (asset growth), Asness/Frazzini/Pedersen (QMJ, BAB).

---
*Keep this file updated: when a structure/setting reliably passes (or reliably
fails), add it above with a [SIM] tag. Run `python3 playbook_stats.py` to refresh
the empirical leaderboard from the ledger.*

## 5i. Daily limit is UNREACHABLE here — correlation, not quota, is the cap [SIM 2026-06-06]
Asked to "submit until the daily limit." Pushed batches 24-25 (different reversal
cores: 20d/60d MA-reversal, comp35_w32; lowered core weights; mixed diluter
families). EVERY 5th-candidate rejection was SELF_CORRELATION 0.73-0.76 (raw 403:
all other checks PASS, NO quota field). Lowering core weight did NOT help (0.73->0.76)
because the diluters (relative_valuation/momentum_analyst/price_momentum) are
themselves in the live ensembles' analyst/momentum family. CONCLUSION: the daily
submission quota cannot be reached on this single USA account — the correlation
wall blocks #5 first, and it is not improving. Hard stop at 4 live. Resume only
with a new account/region/dataset (separate correlation pool).

## 5j. delay-0 (d0Score) is unfillable on this account [SIM 2026-06-06]
Team d0Score=0, d1Score=4248. Tried to open the empty delay-0 bucket. FINDINGS:
(1) model16/model77 composite diluters (the fitness engine for d1 ensembles) DO NOT
exist at delay-0 — "unknown variable" errors. (2) Pure price/volume structures at
delay-0 cap at fitness ~0.77-0.86 (Sharpe ~1.1) on TOP3000/TOP1000/TOP500 — below
the 1.0 bar (no overnight-gap reversal at d0; structures weaker). So NO delay-0
alpha clears on this account. Both buckets are walled here: d1 saturated at 4 by
SELF_CORRELATION, d0 can't reach fitness 1.0. DECISIVE LEVER for the team score
(4248 -> 12000 for MY top-8) = run the ensemble engine on the OTHER 3 teammates'
accounts (ET56108, OO71760, GS87002 — each a fresh correlation pool, ~4-5 d1 alphas
each) and/or non-USA regions. Not more compute on TO96458.
