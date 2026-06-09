# WorldQuant BRAIN — alpha automation

Generates candidate FAST-expression alphas, simulates them against your BRAIN
account, ranks them, and fine-tunes the best by sweeping simulation settings.

## Setup

```bash
cd ~/wq-brain-automation
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python pipeline.py                       # 10 alphas, fine-tune top 3 (USA/TOP3000)
python pipeline.py --count 10 --tune 3 \
    --region USA --universe TOP3000 --delay 1 --dataset fundamental6
```

You'll be prompted for your BRAIN **email** and **password** at runtime
(`getpass` — the password is never echoed, logged, or written to disk).

### What it does
1. **Authenticate** — `POST /authentication` with your credentials.
2. **Generate** — pulls real data fields for your region/dataset and plugs them
   into classic alpha shapes (reversal, momentum, ranked ratios…). See
   `alpha_generator.py:TEMPLATES` to add your own.
3. **Simulate** — submits each alpha and polls until done (3 concurrent by
   default; BRAIN throttles concurrent sims, so don't raise this much).
4. **Rank** — by `fitness` (falls back to |sharpe|).
5. **Fine-tune** — for the top N, re-simulates the *same expression* across a
   grid of `decay × neutralization × truncation` and keeps the best combo.

## Overnight autonomous mode (`autorun.py`) — Claude-assisted

Runs hands-off until it has submitted the target number of **good, submittable**
alphas, or a wall-clock deadline (default 8 AM) passes. Claude
(`claude-opus-4-8`) proposes the alphas and fine-tunes the near-misses.

```bash
export ANTHROPIC_API_KEY=sk-ant-...          # or it prompts at runtime
python autorun.py --target 10 --until 08:00
```

### The "good alpha" bar (all must hold before it submits)
- **Sharpe ≥ 1.25**  (`--min-sharpe`)
- **Fitness ≥ 1.0**  (`--min-fitness`)
- **Low drawdown** — `|drawdown| ≤ 0.10` (`--max-drawdown`)
- **Low correlation** — passes BRAIN's self/prod correlation checks at submit time
- **Grade ≥ GOOD**  (`--min-grade`)

### What each round does
1. **Claude generates** ~10 alphas from your account's real **non-price/volume**
   datasets (fundamentals, analyst estimates, etc. — see `DEFAULT_DATASETS` in
   `claude_alphas.py`). Price/volume fields are explicitly excluded.
2. **Simulate** them (concurrent).
3. **Fine-tune** the strongest few via a settings sweep (decay × neutralization ×
   truncation) — often enough to push a near-miss over the bar.
4. **Auto-submit** any that clear the full bar above.
5. **Claude refines** the closest near-misses — it sees their Sharpe/fitness/
   turnover/drawdown and failed checks, diagnoses why, and proposes fixes. That
   becomes the next round. Loops until target met or `--until` time.

### Cost & caching
The big static reference (operator cheat-sheet + your data fields) is sent in a
**cached** system block, so the many overnight refine calls reuse it at ~0.1× cost.
Each round is a handful of Claude calls — running ~9 hours is on the order of a few
dollars of API usage, dominated by BRAIN simulation time, not Claude.

### Reality check (important)
An alpha with Sharpe > 1.25 **and** fitness > 1 **and** low drawdown **and** low
correlation that also passes all BRAIN checks is **genuinely hard** — many real
quant researchers don't find 10 of those in a night. This searches systematically
and honestly; it may submit fewer than 10 by morning. It will **never** submit
something below the bar to pad the count. BRAIN also caps daily submissions and
concurrent sims, which can throttle throughput. State is saved to
`autorun_state.json` — just re-run the next night to continue.

### Files this mode adds
- `claude_alphas.py` — Claude-powered generation + refinement (Anthropic SDK).
- `autorun.py` — the overnight loop, quality gate, and 8 AM deadline.

## Submitting (manual)

Submission is deliberately **not** automatic. Review an alpha's checks in the
BRAIN web UI, then if you're sure:

```bash
python submit.py <ALPHA_ID>      # refuses if any check is FAIL
```

## Notes / gotchas
- **Biometric accounts**: if your login requires biometric verification, the
  client raises with the URL to complete in a browser. Do that once, then re-run.
- **Concurrency limits**: free/consultant tiers cap concurrent simulations.
  If you see throttling, lower `--workers`.
- **Dataset/field availability** depends on your region, delay, and tier. If a
  dataset returns no MATRIX fields, the generator falls back to price/volume.
- Tune `TEMPLATES` and the fine-tune grid in `pipeline.py:fine_tune` to taste.

## Files
- `brain_client.py` — API client (auth, simulate, poll, metadata).
- `alpha_generator.py` — field selection + expression templates.
- `pipeline.py` — orchestration (generate → simulate → rank → tune).
- `submit.py` — optional, manual submission helper.
