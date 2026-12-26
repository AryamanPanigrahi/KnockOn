"""Compare the dispatching rules on exactly the same random days.

    python experiments/compare_rules.py               main comparison, 30 days
    python experiments/compare_rules.py --sensitivity does the winner change with my guesses?
    python experiments/compare_rules.py --plot-only   use the saved results, run nothing
    (--sensitivity --plot-only prints the saved sensitivity table)

Which rule is best depends on what a passenger minute is worth, so each result is
scored three times: one passenger minute counts as 1, 3 or 10 goods minutes.
"""

import argparse

import pandas as pd
from common import INK, MUTED, RESULTS, interval, plt, run_jobs, tidy_axis

from railsim.corridor import KM
from railsim.data import DAY, STATIONS
from railsim.metrics import exit_delays
from railsim.policies import is_fast
from railsim.run import run_checked
from railsim.scenario import POLICIES, Scenario, Timetable

RULES = [rule for rule in POLICIES if rule != "timetable_order"]  # goods trains have no plan
BASELINE = "passenger_first"
WEIGHTS = (1, 3, 10)
GOODS = 140  # a day each way: close to the reported traffic
SEEDS, CHECK_SEEDS = 30, 10
NAMES = {
    "passenger_first": "Passenger first",
    "fcfs": "First come, first served",
    "speed_grouping:5": "Speed groups",
    "night_freight:22-6": "Goods first 22-06",
    "night_freight:10-18": "Goods first 10-18",
    "least_total_delay:1": "Least delay, weight 1",
    "least_total_delay:3": "Least delay, weight 3",
    "least_total_delay:10": "Least delay, weight 10",
}

# Each variant changes one guess: (settings of the scenario, settings of the corridor).
VARIANTS = {
    "40 goods trains": ({"goods_per_day": 40}, {}),
    "100 goods trains": ({"goods_per_day": 100}, {}),
    "goods speed 40 km/h": ({"goods_speed": 40}, {}),
    "goods speed 75 km/h": ({"goods_speed": 75}, {}),
    "headway 3 min": ({}, {"headway": 3}),
    "headway 5 min": ({}, {"headway": 5}),
    "gap at the end 7 min": ({}, {"arrival_gap": 7}),
    "2 loops per station": ({}, {"loops": (2,) * len(STATIONS)}),
    "no faults": ({"faults": False}, {}),
}


def _one_day(timetable: Timetable, job: tuple) -> dict:
    """Both directions of one random day under one rule."""
    variant, rule, seed = job
    scenario_changes, corridor_changes = VARIANTS.get(variant, ({}, {}))
    settings = {"goods_per_day": GOODS, "faults": True, "seed": seed} | scenario_changes
    parts, completed = [], 0
    for direction in "WE":
        corridor, trains, result = run_checked(
            timetable, direction, Scenario(**settings), rule, corridor_changes
        )
        table = exit_delays(corridor, trains, result)
        completed += table["actual"].between(DAY, 2 * DAY - 1).sum()
        table["group"] = ["goods" if t.type == "Goods" else "express" if is_fast(t) else "stopping"
                          for t in trains]
        table["empty_run"] = [t.planned[-1] - t.planned[0] for t in trains]
        parts.append(table[table["train"].str.endswith("/1")])
    table = pd.concat(parts)
    goods = table[table["group"] == "goods"]
    passenger = table[table["group"] != "goods"]
    transit = (goods["empty_run"] + goods["delay"]).mean()
    return {
        "variant": variant, "rule": rule, "seed": seed,
        "passengers": len(passenger), "goods": len(goods),
        "passenger": passenger["delay"].mean(),
        "median": passenger["delay"].median(),
        "p90": passenger["delay"].quantile(0.9),
        "within_15_%": (passenger["delay"] <= 15).mean() * 100,
        "express": table.loc[table["group"] == "express", "delay"].mean(),
        "stopping": table.loc[table["group"] == "stopping", "delay"].mean(),
        "goods_delay": goods["delay"].mean(),
        "goods_transit": transit,
        "goods_km/h": abs(KM["MGS"] - KM["SSM"]) / transit * 60,
        "worst_passenger": passenger["delay"].max(),
        "worst_goods": goods["delay"].max(),
        "waited": table["waited"].mean(),
        "completed": completed,
        # The same, but a train that is early counts as 0 instead of as a gain.
        "passenger_late": passenger["delay"].clip(lower=0).mean(),
        "goods_late": goods["delay"].clip(lower=0).mean(),
    }


def score(results: pd.DataFrame, weight: int, late_only: bool = False) -> pd.DataFrame:
    """Average delay with passenger minutes counted `weight` times: a row per day, a column per rule."""
    p, g = ("passenger_late", "goods_late") if late_only else ("passenger", "goods_delay")
    total = weight * results["passengers"] * results[p] + results["goods"] * results[g]
    value = total / (weight * results["passengers"] + results["goods"])
    return results.assign(score=value).pivot(index="seed", columns="rule", values="score")


def winner(table: pd.DataFrame) -> tuple[str, str]:
    """The best rule, and every rule the days cannot tell apart from it (95%, paired)."""
    best = table.mean().idxmin()
    close = []
    for rule in table.columns.drop(best):
        difference = table[rule] - table[best]
        if difference.mean() <= interval(difference):
            close.append(NAMES[rule])
    return NAMES[best], ", ".join(close)


def with_interval(values: pd.Series) -> str:
    return f"{values.mean():.1f} ± {interval(values):.1f}"


def print_main(results: pd.DataFrame) -> None:
    columns = ["passenger", "median", "p90", "within_15_%", "goods_delay", "goods_transit",
               "goods_km/h", "worst_passenger", "worst_goods", "waited", "completed"]
    print(f"\n{GOODS} synthetic goods trains a day each way, {results['seed'].nunique()} random days, both directions.")
    print(results.groupby("rule")[columns].mean().loc[RULES].rename(NAMES).round(1).to_string())

    for late_only in (False, True):
        print("\nScore: weighted average delay" + (", early counts as 0" if late_only else ""))
        tables = {weight: score(results, weight, late_only) for weight in WEIGHTS}
        print(pd.DataFrame({f"weight {w}": t.apply(with_interval) for w, t in tables.items()})
              .loc[RULES].rename(NAMES).to_string())
        for weight, table in tables.items():
            best, close = winner(table)
            print(f"  weight {weight}: best is {best}" + (f"; too close to call: {close}" if close else ""))

    print(f"\nWho gains and who loses, compared with {NAMES[BASELINE]} (minutes; + is a loss):")
    rows = {}
    for group in ("express", "stopping", "goods_delay"):
        table = results.pivot(index="seed", columns="rule", values=group)
        rows[group] = table.sub(table[BASELINE], axis=0).apply(with_interval)
    print(pd.DataFrame(rows).loc[RULES[1:]].rename(NAMES).to_string())


def print_sensitivity(results: pd.DataFrame) -> None:
    print(f"\nBest rule when one guess changes, {results['seed'].nunique()} random days "
          "(in brackets: too close to call)")
    for weight in WEIGHTS:
        print(f"\nOne passenger minute = {weight} goods minutes")
        for variant in VARIANTS:
            best, close = winner(score(results[results["variant"] == variant], weight))
            print(f"  {variant:<22} {best}" + (f"  ({close})" if close else ""))


def plot(results: pd.DataFrame, path) -> None:
    means = results.groupby("rule")[["passenger", "goods_delay"]].agg(["mean", interval]).loc[RULES]
    figure, ax = plt.subplots(figsize=(9, 6.2))
    x, y = means["goods_delay"], means["passenger"]
    ax.errorbar(x["mean"], y["mean"], xerr=x["interval"], yerr=y["interval"], fmt="o", ms=9,
                color="#257de0", ecolor=MUTED, elinewidth=1)
    for rule in RULES:
        ax.annotate(NAMES[rule], (x["mean"][rule], y["mean"][rule]), xytext=(9, 9),
                    textcoords="offset points", color=INK)
    tidy_axis(ax)
    ax.axhline(0, color=MUTED, lw=0.8)
    ax.margins(x=0.16, y=0.12)
    ax.set_xlabel("Average goods delay (minutes)")
    ax.set_ylabel("Average passenger delay (minutes)")
    ax.set_title("Every rule trades passenger delay against goods delay", loc="left", fontsize=14,
                 fontweight="bold", pad=14)
    figure.text(0.02, 0.01, f"Simulated, both directions, {GOODS} synthetic goods trains a day each way, synthetic faults, "
                f"{results['seed'].nunique()} random days.\nLower left is better for everyone. "
                "Lines are 95% confidence.", color=MUTED, fontsize=9)
    figure.tight_layout(rect=(0, 0.07, 1, 1))
    figure.savefig(path, dpi=150, facecolor="white")
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare the dispatching rules")
    parser.add_argument("--sensitivity", action="store_true")
    parser.add_argument("--plot-only", action="store_true")
    parser.add_argument("--seeds", type=int, help="random days per setup")
    args = parser.parse_args()
    variants = VARIANTS if args.sensitivity else ["as assumed"]
    seeds = args.seeds or (CHECK_SEEDS if args.sensitivity else SEEDS)
    path = RESULTS / ("rules_sensitivity.csv" if args.sensitivity else "rules.csv")
    if not args.plot_only:
        jobs = [(v, rule, seed) for v in variants for seed in range(seeds) for rule in RULES]
        pd.DataFrame(run_jobs(_one_day, jobs)).to_csv(path, index=False)
    results = pd.read_csv(path)
    if args.sensitivity:
        print_sensitivity(results)
    else:
        print_main(results)
        plot(results, RESULTS / "rules.png")


if __name__ == "__main__":  # needed on Windows, where workers import this file
    main()
