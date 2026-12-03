"""Retest the wide hourly Bitcoin spreads after moderate and active hours."""

from argparse import ArgumentParser
from collections import Counter
import json

import wide_quiet_retest as wide


CACHE = wide.OUT / "wide_nonquiet_retest_quotes.jsonl"
RESULTS = wide.OUT / "wide_nonquiet_retest_results.json"
ACTIVE_BP = wide.base.PRIOR.ACTIVITY
QUIET_BP = wide.initial.QUIET_BP


def schedule():
    hours = wide.hourly_activity()
    return [{"start_utc": at.isoformat(), "anchor": float(row.anchor), "activity_bp": float(row.activity_bp),
             "regime": "active" if row.activity_bp >= ACTIVE_BP else "moderate",
             "split": "october" if at < wide.initial.SPLIT else "november_december"}
            for at, row in hours.loc[hours.activity_bp.gt(QUIET_BP)].iterrows()]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    jobs = schedule()
    counts = {regime: dict(Counter(row["split"] for row in jobs if row["regime"] == regime))
              for regime in ("moderate", "active")}
    print(f"Non-quiet candidate windows by regime and period: {counts}", flush=True)
    rows = wide.fetch_all(jobs, cached=args.cached, cache=CACHE)
    cohorts = {"nonquiet": rows}
    cohorts.update({regime: [row for row in rows if row["regime"] == regime] for regime in counts})
    results = {"start_utc": wide.initial.START.isoformat(), "end_utc_exclusive": wide.initial.END.isoformat(),
               "nonquiet_cutoff_bp_strict": QUIET_BP, "active_cutoff_bp_inclusive": ACTIVE_BP,
               "entry_minute": 1, "candidate_windows": counts,
               "strategies": {regime: {side: wide.summarize(sample, side) for side in ("tails", "middle")}
                              for regime, sample in cohorts.items()}}
    temporary = RESULTS.with_suffix(".tmp")
    temporary.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(RESULTS)
    for regime, strategies in results["strategies"].items():
        for side, periods in strategies.items():
            for period, widths in periods.items():
                for width, item in widths.items():
                    print(regime, side, period, width, item["n"],
                          [round(item.get(metric, 0) * 100, 2) for metric in ("mean_net", "mean_net_stressed")])


if __name__ == "__main__":
    main()
