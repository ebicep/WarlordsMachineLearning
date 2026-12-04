from __future__ import annotations

from typing import Any

ANALYSIS_LABELS: dict[str, str] = {
    "combat_totals": "Combat totals",
    "carrier_objective": "Carrier objective",
    "derived_legacy_kda_dhp": "Legacy KDA / carrier",
    "derived_legacy_broad": "Legacy broad",
}


def _feature_label(name: str) -> str:
    s = name.removeprefix("diff_")
    return s.replace("_", " ")


def _collect_predictions(out: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    preds = out.get("predictions")
    if isinstance(preds, dict):
        return [(str(aid), block) for aid, block in preds.items()]
    if "p_red_win" in out:
        aid = str(out.get("analysis_id", "prediction"))
        return [(aid, out)]
    return []


def _edge_label(p_red: float, p_blue: float) -> str:
    margin = abs(p_red - p_blue) * 100.0
    if margin < 0.05:
        return "even"
    if p_red > p_blue:
        return f"RED +{margin:.1f}%"
    return f"BLUE +{margin:.1f}%"


def _roster_profile_lines(players: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for team in ("RED", "BLUE"):
        roster = players.get(team)
        if not isinstance(roster, list) or not roster:
            continue
        with_history = sum(1 for p in roster if isinstance(p, dict) and (p.get("games_in_dataset") or 0) > 0)
        dataset_avg = sum(
            1 for p in roster if isinstance(p, dict) and p.get("profile_source") == "dataset_average"
        )
        lines.append(
            f"  {team}: {with_history}/{len(roster)} with match history; "
            f"{dataset_avg} on dataset-wide average stats"
        )
    return lines


def format_matchup_summary(out: dict[str, Any]) -> str:
    """Human-readable summary for predict_matchup JSON output."""
    lines: list[str] = ["", "=" * 72, "MATCHUP SUMMARY", "=" * 72]

    balance = out.get("balance") if isinstance(out.get("balance"), dict) else {}
    red_n = balance.get("red_count") or len(out.get("red_roster") or [])
    blue_n = balance.get("blue_count") or len(out.get("blue_roster") or [])
    lines.append(f"Teams: RED {red_n}  vs  BLUE {blue_n}")

    balance_id = balance.get("balance_id")
    if balance_id:
        lines.append(f"Balance id: {balance_id}")

    mapping = balance.get("team_mapping")
    if isinstance(mapping, dict) and mapping:
        pairs = ", ".join(f"{k}={v}" for k, v in sorted(mapping.items()))
        lines.append(f"Team mapping: {pairs}")

    players = out.get("players")
    if isinstance(players, dict):
        lines.extend(_roster_profile_lines(players))

    if out.get("profile_cutoff"):
        lines.append(f"Profile cutoff: {out['profile_cutoff']}")
    if out.get("player_profiles_source"):
        lines.append(f"Profiles: {out['player_profiles_source']}")

    preds = _collect_predictions(out)
    if not preds:
        lines.extend(["", "(No predictions in output.)", "=" * 72])
        return "\n".join(lines)

    lines.extend(["", "Win probability by model:"])
    lines.append(f"  {'Model':<30} {'RED':>7} {'BLUE':>7}  Edge")
    lines.append("  " + "-" * 60)

    red_probs: list[float] = []
    for aid, block in preds:
        p_red = float(block.get("p_red_win", 0.0))
        p_blue = float(block.get("p_blue_win", 0.0))
        red_probs.append(p_red)
        label = ANALYSIS_LABELS.get(aid, aid)
        lines.append(
            f"  {label:<30} {p_red * 100:6.1f}% {p_blue * 100:6.1f}%  {_edge_label(p_red, p_blue)}"
        )

    if len(red_probs) > 1:
        avg_red = sum(red_probs) / len(red_probs)
        lines.append("  " + "-" * 60)
        lines.append(
            f"  {'Average (all models)':<30} {avg_red * 100:6.1f}% {(1 - avg_red) * 100:6.1f}%  "
            f"{_edge_label(avg_red, 1 - avg_red)}"
        )

    all_feature_diffs_zero = True
    for _, block in preds:
        feats = block.get("features") or {}
        if isinstance(feats, dict) and any(abs(float(v)) > 1e-12 for v in feats.values()):
            all_feature_diffs_zero = False
            break

    if all_feature_diffs_zero:
        lines.extend(
            [
                "",
                "Roster stats are identical (all team diffs are 0). "
                "Probabilities come from model intercepts and scaled defaults, not roster skill gaps.",
            ]
        )

    lines.extend(["", "Strongest factors per model (|logit contribution|):"])
    for aid, block in preds:
        label = ANALYSIS_LABELS.get(aid, aid)
        contribs = block.get("contributions")
        if not isinstance(contribs, list):
            continue
        top = sorted(contribs, key=lambda c: abs(float(c.get("logit_contribution", 0))), reverse=True)[:4]
        lines.append(f"  {label}")
        for c in top:
            feat = _feature_label(str(c.get("feature", "")))
            lc = float(c.get("logit_contribution", 0))
            if lc > 0:
                favors = "favors RED"
            elif lc < 0:
                favors = "favors BLUE"
            else:
                favors = "neutral"
            lines.append(f"    • {feat}: {lc:+.3f} ({favors})")

    note = out.get("note")
    if note:
        lines.extend(["", str(note)])

    lines.append("=" * 72)
    return "\n".join(lines)
