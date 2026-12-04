from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from postgame_win_factors.balance_input import coerce_balance_document
from postgame_win_factors.dataset import default_balance_path, default_data_path, game_from_export
from postgame_win_factors.evaluate import default_reports_dir
from postgame_win_factors.normalize import normalize_game_document, parse_exact_date, player_uuid_str
from postgame_win_factors.player_profile_cache import default_profiles_cache_path, load_or_build_player_profiles
from postgame_win_factors.player_profiles import roster_player_details
from postgame_win_factors.feature_sets import ADDON_ANALYSIS_IDS, ALL_ANALYSIS_IDS
from postgame_win_factors.matchup_summary import format_matchup_summary
from postgame_win_factors.pregame import (
    ensure_logistic_bundle,
    load_logistic_bundle,
    predict_matchup_from_profiles,
    prediction_to_dict,
    reports_dir_for_analysis,
    run_local_balance_prediction,
    run_local_balance_predictions,
    train_and_save_bundle,
)


def _emit_prediction_output(out: dict, *, print_summary: bool = True) -> None:
    print(json.dumps(out, indent=2))
    if print_summary:
        print(format_matchup_summary(out))


def default_prediction_analysis_ids(*, include_addon: bool = False) -> list[str]:
    ids = list(ALL_ANALYSIS_IDS)
    if include_addon:
        ids.extend(aid for aid in ADDON_ANALYSIS_IDS if aid not in ids)
    return ids


def _train_models(analysis_ids: list[str], *, data_path: Path, reports_dir: Path | None, no_mercy: bool) -> None:
    for aid in analysis_ids:
        rdir = reports_dir_for_analysis(aid, reports_dir)
        train_and_save_bundle(aid, data_path=data_path, reports_dir=rdir, no_mercy=no_mercy)


def _predict_rosters(
    analysis_ids: list[str],
    *,
    red: list[str],
    blue: list[str],
    profiles,
    data_path: Path,
    reports_dir: Path | None,
    no_mercy: bool,
    before,
    single_analysis: str | None,
) -> dict:
    predictions: dict = {}
    for aid in analysis_ids:
        bundle = ensure_logistic_bundle(aid, data_path=data_path, reports_dir=reports_dir, no_mercy=no_mercy)
        pred = predict_matchup_from_profiles(bundle, red, blue, profiles)
        predictions[aid] = {"analysis_id": bundle.analysis_id, **prediction_to_dict(pred)}

    base = {
        "red_roster": red,
        "blue_roster": blue,
        "profile_cutoff": before.isoformat() if before else None,
        "players": {
            "RED": roster_player_details(red, profiles),
            "BLUE": roster_player_details(blue, profiles),
        },
    }
    if single_analysis is not None:
        block = predictions[single_analysis]
        return {"analysis_id": block["analysis_id"], **base, **{k: v for k, v in block.items() if k != "analysis_id"}}
    return {"analysis_ids": analysis_ids, **base, "predictions": predictions}


def _load_balance_json(path: Path | None, *, stdin: bool) -> dict:
    if stdin:
        raw = json.load(sys.stdin)
    elif path is None:
        raise ValueError("missing path")
    else:
        raw = json.loads(path.read_text(encoding="utf-8"))
    return coerce_balance_document(raw)


def _uuids_from_game(game: dict, team: str) -> list[str]:
    players = game.get("players") or {}
    target = team.upper()
    for key, roster in players.items():
        if str(key).upper() != target or not isinstance(roster, list):
            continue
        ids: list[str] = []
        for p in roster:
            if isinstance(p, dict):
                uid = player_uuid_str(p)
                if uid:
                    ids.append(uid)
        return ids
    return []


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Pre-game P(RED wins) from player career averages × logistic analysis weights",
    )
    parser.add_argument(
        "--analysis",
        default=None,
        help="Use one feature set only (default: all core analyses — combat_totals, carrier_objective, "
        "derived_legacy_kda_dhp, derived_legacy_broad)",
    )
    parser.add_argument(
        "--include-addon",
        action="store_true",
        help="When predicting all analyses, also run addon models (reports/addon/)",
    )
    parser.add_argument("--data", type=Path, default=None, help="games.jsonl for player averages")
    parser.add_argument(
        "--profiles",
        type=Path,
        default=None,
        help="Cached player profiles JSON (default: data/player_profiles.json)",
    )
    parser.add_argument("--rebuild-profiles", action="store_true", help="Rescan games.jsonl and refresh profile cache")
    parser.add_argument("--no-profile-cache", action="store_true", help="Always scan games.jsonl; do not read/write cache")
    parser.add_argument("--reports", type=Path, default=None, help="Reports root for core models (addon paths inferred)")
    parser.add_argument("--model", type=Path, default=None, help="model.json (default: reports/<analysis>/model.json)")
    parser.add_argument("--train-model", action="store_true", help="Refit logistic bundle before predicting")
    parser.add_argument(
        "--balance",
        type=Path,
        nargs="?",
        const=default_balance_path(),
        default=None,
        help="Posted balance JSON (flag only: data/balance.json; '-' = stdin; no flag: auto if data/balance.json exists)",
    )
    parser.add_argument("--include-off", action="store_true", help="Include specs marked off in balance teams")
    parser.add_argument("--red", nargs="*", default=None, help="RED player UUIDs")
    parser.add_argument("--blue", nargs="*", default=None, help="BLUE player UUIDs")
    parser.add_argument(
        "--from-game",
        type=Path,
        default=None,
        help="Mongo/game export JSON: rosters from file, profiles before that game",
    )
    parser.add_argument("--include-mercy", action="store_true")
    parser.add_argument(
        "--no-summary",
        action="store_true",
        help="Print JSON only (no readable summary after output)",
    )
    args = parser.parse_args()

    data_path = args.data or default_data_path()
    reports_dir = args.reports or default_reports_dir()
    profiles_path = args.profiles or default_profiles_cache_path()
    no_mercy = not args.include_mercy
    use_profile_cache = not args.no_profile_cache

    analysis_ids = default_prediction_analysis_ids(include_addon=args.include_addon)
    if args.analysis is not None:
        analysis_ids = [args.analysis]

    balance_arg = args.balance
    if balance_arg is None and not args.red and not args.blue and not args.from_game:
        default_bal = default_balance_path()
        if default_bal.is_file():
            balance_arg = default_bal

    if balance_arg is not None:
        use_stdin = str(balance_arg) == "-"
        if not use_stdin and not balance_arg.is_file():
            raise FileNotFoundError(f"Missing balance JSON: {balance_arg}")
        balance_doc = _load_balance_json(None if use_stdin else balance_arg, stdin=use_stdin)
        if args.train_model:
            _train_models(analysis_ids, data_path=data_path, reports_dir=reports_dir, no_mercy=no_mercy)
        if len(analysis_ids) == 1:
            out = run_local_balance_prediction(
                balance_doc,
                analysis_id=analysis_ids[0],
                data_path=data_path,
                reports_dir=reports_dir,
                profiles_path=profiles_path,
                no_mercy=no_mercy,
                include_off=args.include_off,
                rebuild_profiles=args.rebuild_profiles,
                use_profile_cache=use_profile_cache,
            )
        else:
            out = run_local_balance_predictions(
                balance_doc,
                analysis_ids,
                data_path=data_path,
                reports_dir=reports_dir,
                profiles_path=profiles_path,
                no_mercy=no_mercy,
                include_off=args.include_off,
                rebuild_profiles=args.rebuild_profiles,
                use_profile_cache=use_profile_cache,
            )
        _emit_prediction_output(out, print_summary=not args.no_summary)
        return

    if args.train_model:
        _train_models(analysis_ids, data_path=data_path, reports_dir=reports_dir, no_mercy=no_mercy)

    if args.model is not None:
        if len(analysis_ids) != 1:
            parser.error("--model requires a single --analysis")
        bundle = load_logistic_bundle(args.model)
    elif len(analysis_ids) == 1:
        bundle = ensure_logistic_bundle(
            analysis_ids[0], data_path=data_path, reports_dir=reports_dir, no_mercy=no_mercy
        )
    else:
        bundle = None

    before: datetime | None = None
    red = list(args.red or [])
    blue = list(args.blue or [])
    if args.from_game:
        raw = json.loads(args.from_game.read_text(encoding="utf-8"))
        if "game" in raw:
            game = game_from_export(raw) or {}
        else:
            game = raw
        game = normalize_game_document(game)
        red = _uuids_from_game(game, "RED")
        blue = _uuids_from_game(game, "BLUE")
        before = parse_exact_date(game)

    if not red or not blue:
        parser.error("Provide --balance, --red/--blue UUIDs, or --from-game")

    profiles, profiles_source = load_or_build_player_profiles(
        data_path=data_path,
        no_mercy=no_mercy,
        before=before,
        cache_path=profiles_path,
        rebuild=args.rebuild_profiles,
        use_cache=use_profile_cache,
    )
    profile_meta = {
        "player_profiles_source": profiles_source,
        "player_profiles_cache": str(profiles_path.resolve()),
    }
    if bundle is not None:
        pred = predict_matchup_from_profiles(bundle, red, blue, profiles)
        out = {
            "analysis_id": bundle.analysis_id,
            "red_roster": red,
            "blue_roster": blue,
            "profile_cutoff": before.isoformat() if before else None,
            "players": {
                "RED": roster_player_details(red, profiles),
                "BLUE": roster_player_details(blue, profiles),
            },
            **profile_meta,
            **prediction_to_dict(pred),
        }
    else:
        out = _predict_rosters(
            analysis_ids,
            red=red,
            blue=blue,
            profiles=profiles,
            data_path=data_path,
            reports_dir=reports_dir,
            no_mercy=no_mercy,
            before=before,
            single_analysis=None,
        )
        out.update(profile_meta)
    _emit_prediction_output(out, print_summary=not args.no_summary)


if __name__ == "__main__":
    main()
