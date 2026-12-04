# Postgame win factors

Offline pipeline: export private counted CTF games from MongoDB, then train game-level models that rank which **team stat gaps** (RED minus BLUE) correlate with a RED win.

Complements [balance-win-probability](../balance-win-probability) (pre-game balance) by analyzing **in-match** stats without legacy’s per-player win-rate confound.

Historical reference only: [legacy/warlords2-comp-game-features](../legacy/warlords2-comp-game-features).

## Setup

```powershell
cd postgame-win-factors
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

Copy `.env.example` to `.env` and set `MONGODB_URI`.

## Export (MongoDB → `data/`)

Default filters: `exact_date >= 2026-05-15`, `counted=true`, `game_mode=CAPTURE_THE_FLAG`, `game_addons` contains `PRIVATE_GAME`.

```powershell
python scripts/export_games.py --out data
python scripts/export_games.py --dry-run
```

By default, `x_locations` / `z_locations` are stripped (`--no-strip-traces` for full fidelity).

| File | Purpose |
|------|---------|
| `data/games.jsonl` | One export record per game (`export_valid`, normalized `game`) |
| `data/balance.json` | Posted balance input for `predict_matchup` (optional; not from export) |
| `data/export_manifest.json` | Counts, date range, filter summary |

## Train

```powershell
python -m postgame_win_factors.train
python -m postgame_win_factors.train --include-mercy
python -m postgame_win_factors.train --data tests/fixtures/smoke_games.jsonl
```

Writes `reports/metrics.json` and `reports/top_factors.md` (logistic coefficients + HGB permutation importance).

## Pre-game win % (heuristic)

Use career **per-game player averages** to build team derived stats, then apply the same logistic weights as an analysis (default: `derived_legacy_kda_dhp`). Each analyze run also writes `reports/<analysis>/model.json` (intercept, coef, scaler).

```powershell
# Save balance as data/balance.json. Accepted shapes:
#   - full API payload (balance_id, meta, balance, …)
#   - {"balance": [team0, team1]} only
#   - bare array [team0, team1]  — balance[0]=BLUE, balance[1]=RED
# Then:
python -m postgame_win_factors.predict_matchup
python -m postgame_win_factors.predict_matchup --balance

# Default: all core feature sets → JSON with top-level "predictions" per analysis_id
python -m postgame_win_factors.predict_matchup --balance data/balance.json
Get-Content data\balance.json | python -m postgame_win_factors.predict_matchup --balance -

# One feature set only (flat output with p_red_win at top level)
python -m postgame_win_factors.predict_matchup --analysis derived_legacy_kda_dhp

# Include addon models (reports/addon/)
python -m postgame_win_factors.predict_matchup --include-addon

# Manual UUID lists still supported
python -m postgame_win_factors.predict_matchup --red <uuid...> --blue <uuid...>
```

Player career averages are cached in `data/player_profiles.json` (per-UUID stat sums/counts + dataset global means). Predict loads the cache when it matches `games.jsonl` size/mtime and the same no-mercy filter; otherwise it rescans the export and refreshes the file. Output includes `player_profiles_source`: `cache`, `rebuilt`, or `live` (when balance `created_at` / `meta.time` requires stats only before that instant).

```powershell
# Refresh cache without predicting
python -m postgame_win_factors.player_profile_cache
# or: postgame-win-factors-profiles

python -m postgame_win_factors.predict_matchup --rebuild-profiles
python -m postgame_win_factors.predict_matchup --no-profile-cache
```

Unknown UUIDs still use **dataset-wide average per-game stats** (`profile_source: dataset_average` on each player). Trained logistic weights live in `reports/<analysis_id>/model.json`.

Output JSON includes `p_red_win`, `p_blue_win`, per-feature `contributions` (scaled_diff × coef → logit pieces). This is **not** a calibrated pre-game model: weights were fit on **in-match** team gaps. For labeled balance-sheet pre-game features use [balance-win-probability](../balance-win-probability).

## Holdout: today’s experimental balances

Mass-test **fixed** `model.json` weights on labeled balances from Postgres (`experimental_balance_log`) without retraining on those outcomes.

1. Refresh Mongo export (player profiles use only games **before** each balance `created_at`):

```powershell
python scripts/export_games.py --out data
```

2. Export the UTC day from [balance-win-probability](../balance-win-probability):

```powershell
cd ..\balance-win-probability
python scripts/export_balances.py --out data/holdout/2026-11-08 --created-on 2026-11-08
```

3. Score every valid row:

```powershell
cd ..\postgame-win-factors
python -m postgame_win_factors.evaluate_balance_holdout `
  --balances ..\balance-win-probability\data\holdout\2026-11-08\balances.jsonl `
  --analysis derived_legacy_kda_dhp `
  --reports reports/holdout/2026-11-08
```

Or: `postgame-win-factors-holdout` with the same flags.

| Output | Purpose |
|--------|---------|
| `reports/holdout/<date>/predictions.jsonl` | Per-game P(RED), label, correct, contributions |
| `reports/holdout/<date>/metrics.json` | Accuracy, Brier, log loss, calibration bins |
| `reports/holdout/<date>/summary.md` | vs offline test Brier + high-confidence wrong games |

Use **`--min-confidence`** (default `0.65`) to tune the wrong-game list. Do **not** pass `--train-model` on `predict_matchup` for honest holdout; weights must stay frozen.

## Analyses (ablations)

```powershell
python -m postgame_win_factors.analyze --all
python -m postgame_win_factors.analyze --analysis combat_totals
```

| ID | Feature subset |
|----|----------------|
| `combat_totals` | Damage, healing, KDA, combat time diffs |
| `carrier_objective` | Carrier, flags, points, time diffs |

Blowouts with **no mercy** (`|red_points − blue_points| > 550`) are excluded by default; pass `--include-mercy` on train/analyze to keep them.

**Close score cohort:** `--close-score-max 250` keeps only games with final score within 250 points (see `python -m postgame_win_factors.compare_cohorts`).

```powershell
python -m postgame_win_factors.compare_cohorts
python -m postgame_win_factors.train --close-score-max 250 --reports reports/cohorts/close_score
```
| `derived_legacy_kda_dhp` | Legacy composites + carrier means (no scoreboard, flags, or clock) |
| `derived_legacy_broad` | Legacy `drop_correlated + average_respawn_time` style team-mean diffs |

### Addon analyses (optional)

Does not change core `reports/` or `derived_legacy_broad`. No `carrier_objective`.

```powershell
python -m postgame_win_factors.analyze --addon --all
python -m postgame_win_factors.compare_cohorts --addon
```

| ID | Features |
|----|----------|
| `derived_dph_kda_separated` | Team-mean damage, healing, absorbed, kills, assists, deaths, respawn, carrier, combat time (no composite DHP/KDA) |
| `derived_respawn_dhp_kda_carrier` | `average_respawn_time`, `average_dhp`, `average_kda`, carrier means, `seconds_in_combat_average` |

Outputs: `reports/addon/` and `reports/addon/cohorts/*/`.

## Tests

```powershell
pip install -e ".[dev]"
pytest
```
