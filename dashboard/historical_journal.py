"""Save fee-positive Kalshi research rules and their full evaluation history."""

from argparse import ArgumentParser
from datetime import UTC, datetime
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from dashboard.research_data import default_research_root
from dashboard.strategy_scorecard import FIFTEEN_MINUTES, SPREADS, available_runs, scorecard_payload


REPO = Path(__file__).resolve().parents[1]
JOURNAL = REPO / ".paper-book" / "historical-journal.json"
FOMC = Path("research_notes/Bitcoin market catalysts backtest/fomc_kalshi_results.json")
MOSS = Path("research_notes/Bitcoin 15 minute backtest/kalshi_replay_results.json")
CANDLES = SPREADS / "candle_pattern_results.json"
VARIANTS = SPREADS / "hourly_variants_results.json"
RANGES = SPREADS / "range_parity_results.json"
PHASES = {"training": "Training", "validation": "Earlier replay", "holdout": "Later replay",
          "evaluation": "Later replay", "confirmation": "Separate confirmation"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def period(name, data, net, stressed, *, without_best=None):
    return {"period": name, "n": data["n"], "net": net, "stressed": stressed, "without_best": without_best}


def build_journal(workspace):
    entries = []

    def add(name, unit, source, periods, *, stress_cents=1, run=None, width=None, audit=None):
        if any(item["n"] and item["net"] is not None and item["net"] > 0 for item in periods):
            entries.append({"name": name, "unit": unit, "source": source.as_posix(), "periods": periods,
                            "stress_cents_per_leg": stress_cents, "run": run, "width_bp": width,
                            "audit": audit.as_posix() if audit else None})

    fed = read_json(workspace / FOMC)
    summary = fed["all_scored"]
    add("Fed-day reversal", "contract", FOMC, [period(
        "Available Fed meetings", summary, summary["net_per_contract"],
        summary["net_per_contract_with_additional_fill_cost_cents"]["2"],
        without_best=fed["drop_best_trade"]["net_per_contract_with_additional_fill_cost_cents"]["2"])],
        stress_cents=2, audit=FOMC)

    for item in read_json(workspace / CANDLES)["results"]:
        name = f"{item['name']} · 15-minute entry +{item['lag']}m · ask cap {item['cap_dollars'] * 100:.0f}¢"
        add(name, "contract", CANDLES, [period(PHASES[phase], item[phase], item[phase]["net_per_contract"],
            item[phase]["stressed_per_contract"], without_best=item[phase]["stressed_without_best_day"])
            for phase in ("training", "validation", "holdout")], audit=CANDLES.with_name("candle_pattern_holdout_trades.csv"))

    followup = read_json(workspace / FIFTEEN_MINUTES)
    for lag, rules in read_json(workspace / MOSS)["rules"].items():
        for name, item in rules.items():
            costs = item.get("net_per_contract_with_additional_fill_cost_cents", {})
            net_by_day = item.get("net_total_by_utc_day", {})
            without_best = None
            if len(net_by_day) > 1:
                size_by_day = item["trade_count_by_utc_day"]
                best = max(net_by_day, key=lambda day: net_by_day[day] - .01 * size_by_day[day])
                remaining = item["n"] - size_by_day[best]
                without_best = (item["net_total"] - net_by_day[best]) / remaining - .01
            periods = [period("Six-day Kalshi replay", item, item.get("net_per_contract"), costs.get("1"),
                              without_best=without_best)]
            if name.startswith("Moss ") and lag == "5":
                later = followup["unfiltered_moss_plus_5m_baseline"]
                periods.append(period("Subsequent strategy-search holdout", later, later["net"], later["stressed_net"],
                                      without_best=later["without_best_day"]))
            add(f"{name} · 15-minute entry +{lag}m", "contract", MOSS, periods)
    for name, item in followup["strategies"].items():
        if item.get("parameters"):
            add(f"{name} · 15-minute entry +{item['parameters']['lag']}m", "contract", FIFTEEN_MINUTES,
                [period(PHASES[phase], item[phase], item[phase]["net"], item[phase]["stressed_net"],
                        without_best=item[phase]["without_best_day"]) for phase in ("validation", "holdout")])

    scorecard = scorecard_payload(workspace)
    runs = available_runs(workspace)
    quiet_wide = {item["width_bp"]: item for item in scorecard["summary"] if item["run"] == "wide-retest"}
    for item in scorecard["summary"]:
        key, width = item["run"], item["width_bp"]
        if key == "wide-buy-quotes" and width in quiet_wide and all(
            item[phase].get(metric) == quiet_wide[width][phase].get(metric)
            for phase in ("validation", "evaluation") for metric in ("n", "net", "stressed_net")
        ):
            continue
        run = runs[key]
        add(f"{run.label} · ±{width / 100:.2f}%", "pair", run.source,
            [period(PHASES[phase], item[phase], item[phase].get("net"), item[phase].get("stressed_net"),
                    without_best=item[phase].get("without_best_day"))
             for phase in ("validation", "evaluation", "confirmation") if item.get(phase)], run=key, width=width)

    for key, item in read_json(workspace / VARIANTS)["strategies"].items():
        if key.startswith("quiet_middle_"):
            width = int(key.removeprefix("quiet_middle_").removesuffix("bp"))
            add(f"Quiet-hour middle · original spread replay · ±{width / 100:.2f}%", "pair", VARIANTS,
                [period(PHASES[phase], item[phase], item[phase].get("mean_net"), item[phase].get("mean_net_stressed"),
                        without_best=item[phase].get("stressed_without_best_day")) for phase in ("validation", "holdout")],
                audit=VARIANTS.with_name("hourly_variants_quotes.jsonl"))

    ranges = read_json(workspace / RANGES)
    for regime in ("active", "quiet"):
        direction = "outside" if regime == "active" else "middle"
        for route, unit in (("direct", "contract"), ("threshold_pair", "pair")):
            periods = []
            for phase in ("validation", "holdout"):
                item = ranges[regime][phase]["routes"][route]
                periods.append(period(PHASES[phase], item, item["avg_net"], item["avg_net_plus_one_cent_per_leg"],
                                      without_best=item["net_stress_wo_best_day"]))
            add(f"{regime.capitalize()} hour · listed range {direction} · {unit}", unit, RANGES, periods,
                audit=RANGES.with_name("range_parity_rows.jsonl"))

    return {"kind": "historical_replay", "saved_utc": datetime.now(UTC).isoformat(), "entries": entries}


def save_journal(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(payload, stream, indent=2, allow_nan=False)
            stream.write("\n")
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def historical_journal(path=JOURNAL):
    try:
        return read_json(path)
    except FileNotFoundError:
        return {"kind": "historical_replay", "saved_utc": None, "entries": []}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--research-root", type=Path, default=default_research_root())
    args = parser.parse_args()
    value = build_journal(args.research_root.resolve())
    save_journal(JOURNAL, value)
    print(f"Saved {len(value['entries'])} historical strategy records to {JOURNAL}.")


if __name__ == "__main__":
    main()
