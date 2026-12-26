"""Add more and more goods trains and find where delay takes off.

    python experiments/saturation.py                 main experiment and chart, about 3 minutes
    python experiments/saturation.py --sensitivity   does the bend move if my guesses change?
    python experiments/saturation.py --plot-only     use the saved results, run nothing
"""

import argparse
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to a file, no window
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from railsim.corridor import ARRIVAL_GAP, HEADWAY
from railsim.data import STATIONS, load_schedule
from railsim.run import run_day
from railsim.scenario import Scenario, Timetable

RESULTS = Path(__file__).parent / "results"
RULES = {"fcfs": "First come, first served", "passenger_first": "Passenger first"}
LEVELS = range(0, 261, 20)  # goods trains a day, each way
SEEDS = 30
CHECK_LEVELS = (20, 40, 60)  # sensitivity test: goods trains a day...
CHECK_SHARES = (0.55, 0.7, 0.8, 0.88, 0.94, 1.0)  # ...then shares of the variant's own limit
CHECK_SEEDS = 8
PASSENGER_W = 44  # passenger trains a day towards DDU
LIMIT = 24 * 60 / ARRIVAL_GAP  # most trains a day that fit through the last station
REPORTED = 358 / 2  # trains a day each way, from source [1], if 358 is both directions

# Each variant changes one guess: (settings of the scenario, settings of the corridor).
VARIANTS = {
    "as assumed": ({}, {}),
    "headway 3 min": ({}, {"headway": 3}),
    "headway 5 min": ({}, {"headway": 5}),
    "headway 6 min": ({}, {"headway": 6, "arrival_gap": 6}),
    "arrival gap at the end 8 min": ({}, {"arrival_gap": 8}),
    "goods speed 40 km/h": ({"goods_speed": 40}, {}),
    "goods speed 75 km/h": ({"goods_speed": 75}, {}),
    "2 loops per station": ({}, {"loops": (2,) * len(STATIONS)}),
    "goods too long for the loops": ({"goods_length": 1400}, {}),
    "goods only 22:00 to 06:00": ({"goods_hours": (22, 6)}, {}),
    "no faults": ({"faults": False}, {}),
}

_timetable = None  # one copy per worker process


def _start_worker(timetable: Timetable) -> None:
    global _timetable
    _timetable = timetable


def _one_run(job: tuple) -> dict:
    variant, direction, rule, goods, seed = job
    scenario_changes, corridor_changes = VARIANTS[variant]
    scenario = Scenario(**({"goods_per_day": goods, "faults": True, "seed": seed} | scenario_changes))
    delays = run_day(_timetable, direction, scenario, rule, corridor_changes)
    is_goods = delays["type"] == "Goods"
    return {
        "variant": variant,
        "direction": direction,
        "rule": rule,
        "goods": goods,
        "seed": seed,
        "trains": len(delays),
        "all": delays["delay"].mean(),
        "passenger": delays.loc[~is_goods, "delay"].mean(),
        "goods_delay": delays.loc[is_goods, "delay"].mean(),
    }


def run_all(jobs: list[tuple]) -> pd.DataFrame:
    """Run the jobs on several processor cores, leaving two free."""
    timetable = Timetable(load_schedule())
    workers = max(1, (os.cpu_count() or 3) - 2)
    # The busiest days take longest, so start with them.
    jobs = sorted(jobs, key=lambda job: -job[3])
    with ProcessPoolExecutor(workers, initializer=_start_worker, initargs=(timetable,)) as pool:
        return pd.DataFrame(pool.map(_one_run, jobs, chunksize=4))


def interval(values: pd.Series) -> float:
    """Half the width of a 95% confidence interval for the mean."""
    return 1.96 * values.std() / math.sqrt(len(values))


def find_bend(x: np.ndarray, y: np.ndarray) -> float:
    """The x where two straight lines, joined there, fit the points best."""
    best = None
    for bend in np.linspace(x[1], x[-2], 200):
        columns = np.column_stack([np.ones_like(x), x, np.maximum(0, x - bend)])
        fit, *_ = np.linalg.lstsq(columns, y, rcond=None)
        error = ((columns @ fit - y) ** 2).sum()
        if best is None or error < best[0]:
            best = (error, bend)
    return best[1]


def bend_with_interval(results: pd.DataFrame, repeats: int = 200) -> tuple[float, float, float]:
    """The bend in trains a day, with a 95% interval from resampling the random days.

    Uses the average delay of all trains, from 40 goods trains up. Below that the
    curve rises for another reason: the first goods trains get in the way.
    """
    table = results[results["goods"] >= 40].pivot(index="seed", columns="goods", values="all")
    trains = results.groupby("goods")["trains"].mean()[table.columns].to_numpy(dtype=float)
    days = table.to_numpy()
    rng = np.random.default_rng(0)
    samples = [
        find_bend(trains, days[rng.integers(len(days), size=len(days))].mean(axis=0))
        for _ in range(repeats)
    ]
    low, high = np.percentile(samples, [2.5, 97.5])
    return find_bend(trains, days.mean(axis=0)), low, high


def plot(results: pd.DataFrame, path: Path) -> None:
    ink, muted, grid = "#191919", "#666666", "#e6e6e4"
    colours = {"fcfs": "#f47230", "passenger_first": "#257de0"}
    plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 10,
                         "text.color": ink, "axes.labelcolor": muted,
                         "xtick.color": muted, "ytick.color": muted})
    figure, axes = plt.subplots(2, 2, figsize=(11, 8), sharex=True, sharey="row")
    for row, (column, kind) in enumerate([("passenger", "Passenger trains"), ("goods_delay", "Goods trains")]):
        for col, (direction, towards) in enumerate([("W", "towards DDU"), ("E", "towards Sasaram")]):
            ax = axes[row][col]
            for rule, label in RULES.items():
                part = results[(results["direction"] == direction) & (results["rule"] == rule)]
                part = part.dropna(subset=[column])
                groups = part.groupby("goods")
                x, mean = groups["trains"].mean(), groups[column].mean()
                error = groups[column].agg(interval)
                ax.fill_between(x, mean - error, mean + error, color=colours[rule], alpha=0.2, lw=0)
                ax.plot(x, mean, color=colours[rule], lw=2, label=label)
            ax.axvline(REPORTED, color=muted, lw=1, ls=(0, (4, 3)))
            ax.axvline(LIMIT, color=muted, lw=1, ls=(0, (4, 3)))
            ax.axhline(0, color=muted, lw=0.8)
            ax.set_title(f"{kind} {towards}", loc="left", fontsize=11, fontweight="bold")
            ax.grid(axis="y", color=grid)
            ax.set_axisbelow(True)
            ax.spines[["top", "right", "left"]].set_visible(False)
            ax.spines["bottom"].set_color(grid)
            ax.tick_params(length=0, labelbottom=True)
            if col == 0:
                ax.set_ylabel("Average delay (minutes)")
            if row == 1:
                ax.set_xlabel("Trains per day in this direction (passenger + goods)")
    top = axes[0][0].get_ylim()[1]
    axes[0][0].text(REPORTED - 3, top, "358 a day,\nboth ways [1]", color=muted, fontsize=9, ha="right", va="top")
    axes[0][0].text(LIMIT - 3, top, f"Limit from my\n{ARRIVAL_GAP}-minute gap\nat DDU", color=muted, fontsize=9,
                    ha="right", va="top")
    handles, labels = axes[0][0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="upper left", bbox_to_anchor=(0.045, 0.925), ncols=2, frameon=False)
    figure.suptitle("Delay takes off as goods trains are added", x=0.05, ha="left", fontsize=15, fontweight="bold")
    seeds = results["seed"].nunique()
    figure.text(0.05, 0.012, f"Simulated. Goods trains and faults are synthetic; passenger trains are from the 2016 timetable. "
                f"Mean of {seeds} random days, bands are 95% confidence.\nBelow zero = early. "
                "A goods train's delay is the time lost compared with an empty line.", color=muted, fontsize=9)
    figure.tight_layout(rect=(0.02, 0.055, 1, 0.9))
    figure.savefig(path, dpi=150, facecolor="white")
    plt.close(figure)


def print_bends(results: pd.DataFrame, by: list[str]) -> None:
    print("\nWhere the curve bends, in trains per day in that direction (95% interval):")
    for key, group in results.groupby(by, sort=False):
        bend, low, high = bend_with_interval(group)
        print(f"  {' | '.join(key):<52} {bend:4.0f}  ({low:.0f} to {high:.0f})")


def limit(variant: str) -> float:
    """The most trains a day that fit through DDU in this variant. More would queue forever."""
    scenario, corridor = VARIANTS[variant]
    gap = max(corridor.get("headway", HEADWAY), corridor.get("arrival_gap", ARRIVAL_GAP))
    first, last = scenario.get("goods_hours", (0, 24))
    hours = (last - first) % 24 or 24
    # Goods trains get the slots of their hours that passenger trains leave free.
    return PASSENGER_W + hours / 24 * (24 * 60 / gap - PASSENGER_W)


def check_levels(variant: str) -> list[int]:
    shares = [round(share * limit(variant) - PASSENGER_W) for share in CHECK_SHARES]
    return sorted({*CHECK_LEVELS, *(goods for goods in shares if goods > max(CHECK_LEVELS))})


def break_even(group: pd.DataFrame) -> float:
    """Goods trains a day above which passenger-first costs more delay in total.

    0 if it costs more at every level tested, infinity if it never does.
    """
    means = group.groupby(["goods", "rule"])["all"].mean().unstack()
    extra = means["passenger_first"] - means["fcfs"]
    if extra.iloc[0] >= 0:
        return 0
    for (g0, e0), (g1, e1) in zip(extra.items(), extra.iloc[1:].items()):
        if e0 < 0 <= e1:
            return g0 + (g1 - g0) * -e0 / (e1 - e0)
    return math.inf


def print_sensitivity(results: pd.DataFrame) -> None:
    rows = []
    for variant in VARIANTS:
        group = results[results["variant"] == variant]
        first = group[group["rule"] == "passenger_first"]
        rows.append(
            {
                "variant": variant,
                "limit": limit(variant),
                "bend": bend_with_interval(first)[0],
                "break-even goods": break_even(group),
            }
        )
    table = pd.DataFrame(rows).set_index("variant")
    print(f"\nTowards DDU, {CHECK_SEEDS} random days per level.")
    print("limit: most trains a day that fit. bend: where delay takes off, passenger first.")
    print("break-even goods: above this many goods trains a day, passenger-first costs more in total.\n")
    print(table.round(0).to_string())


def main() -> None:
    parser = argparse.ArgumentParser(description="Find where the corridor saturates")
    parser.add_argument("--sensitivity", action="store_true")
    parser.add_argument("--plot-only", action="store_true")
    args = parser.parse_args()
    RESULTS.mkdir(exist_ok=True)

    if args.sensitivity:
        jobs = [
            (variant, "W", rule, goods, seed)
            for variant in VARIANTS for rule in RULES
            for goods in check_levels(variant) for seed in range(CHECK_SEEDS)
        ]
        if not args.plot_only:
            run_all(jobs).to_csv(RESULTS / "sensitivity.csv", index=False)
        print_sensitivity(pd.read_csv(RESULTS / "sensitivity.csv"))
        return

    path = RESULTS / "saturation.csv"
    if not args.plot_only:
        jobs = [
            ("as assumed", direction, rule, goods, seed)
            for direction in "WE" for rule in RULES for goods in LEVELS for seed in range(SEEDS)
        ]
        run_all(jobs).to_csv(path, index=False)
    results = pd.read_csv(path)
    plot(results, RESULTS / "saturation.png")
    means = results.groupby(["direction", "rule", "goods"])[["trains", "passenger", "goods_delay", "all"]].mean()
    print(means.round(1).to_string())
    print_bends(results, ["direction", "rule"])
    print("\nGoods trains a day above which passenger-first costs more delay in total:")
    for direction, group in results.groupby("direction"):
        print(f"  {direction}: {break_even(group):.0f}")


if __name__ == "__main__":  # needed on Windows, where workers import this file
    main()
