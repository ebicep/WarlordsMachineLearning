# Balance win probability

Offline pipeline: export labeled experimental balances from Balancer Postgres, then train a baseline logistic model for **pre-game** P(team 0 wins).

## Setup

```powershell
cd balance-win-probability
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

Copy `.env.example` to `.env` and set `BALANCER_DATABASE_URL` (same DB as BalancerAPI `ConnectionStrings:DefaultConnection`):

```text
postgresql://USER:PASSWORD@HOST:5432/DATABASE
```

You can also pass a libpq-style string (Npgsql / `ConnectionStrings:DefaultConnection`):

```text
BALANCER_DATABASE_URL=Host=HOST;Port=5432;Database=balancer;Username=USER;Password=SECRET
```

## Export (Postgres → `data/`)

```powershell
python scripts/export_balances.py --out data
```

Holdout slice (UTC calendar day on `created_at`):

```powershell
python scripts/export_balances.py --out data/holdout/2026-11-08 --created-on 2026-11-08
```

Dry run (row count only):

```powershell
python scripts/export_balances.py --dry-run
```

**Outputs**

| File | Purpose |
|------|---------|
| `data/balances.jsonl` | One JSON record per counted balance (`export_valid` flag per row) |
| `data/export_manifest.json` | Row counts, date range, DB host/name (no password) |

**SQL filter:** `posted`, `input` set, `counted = true`, not on uncount track. Query lives in `src/balance_win_probability/export_query.sql`.

## Train (reads only `data/`, no DB)

```powershell
python -m balance_win_probability.train
```

Writes `reports/metrics.json` (accuracy, Brier score, calibration bins, top coefficients).

## Independent analyses (ablations)

Several **minimal** feature families share the same time-based train/test split and logistic baseline. Results land under `reports/<analysis_id>/metrics.json`; `--all` also writes `reports/compare.json`.

“Independent” here means each family is trained **alone** as an ablation—not that columns are uncorrelated (`weight_only` overlaps `form_totals`; H2H families share rolling state).

**Combinations** (all 127 non-empty subsets, same evaluator):

```powershell
python -m balance_win_probability.combinations
python -m balance_win_probability.combinations --top-k 20 --write-all-metrics
```

Writes `reports/combinations/compare.json` (ranked by test Brier) and full `metrics.json` for the top K combos (default 10).

| ID | What it tests |
|----|----------------|
| `weight_only` | Team weight gap |
| `form_totals` | Weight + win/loss + KD deltas |
| `matchup_history` | Rolling player H2H (no leakage) |
| `h2h_weighted` | H2H weighted by repeat games, max edge, favor fraction |
| `star_form` | Star/depth deltas (max/mean weight, daily W/L, K/D) |
| `requested_specs` | Player-requested spec count per team (not off/talkers) |
| `spec_synergy` | Rolling same-team spec-pair win rates |

Experimental balances mirror class counts per team, so `delta_spec_*` is always zero — no separate composition analysis.

```powershell
python -m balance_win_probability.analyze --all
python -m balance_win_probability.analyze --analysis h2h_weighted
python -m balance_win_probability.analyze --all --data tests/fixtures/smoke_balances.jsonl
```

**Diagnostics** (univariate AUC, bootstrap CIs, H2H slice when `h2h_max_games_support ≥ 3`):

```powershell
python -m balance_win_probability.diagnostics
```

Writes `reports/diagnostics/univariate_auc.json`, `bootstrap_analyses.json`, `h2h_slices.json`.

The wide `train` baseline (~60 columns from `features.row_features`) is unchanged and is **not** included in `compare.json`.

## Tests

```powershell
pip install -e ".[dev]"
pytest
```

## Package layout

- `scripts/export_balances.py` — CLI export
- `src/balance_win_probability/` — validate, features, dataset, train, analyze, combinations, history, feature_sets, evaluate

Training uses **pre-game** fields from `balance` and `meta` only. Labels come from `input` winners/losers (team index 0 = reference team).

## Smoke test (no database)

```powershell
python -m balance_win_probability.train --data tests/fixtures/smoke_balances.jsonl
```
