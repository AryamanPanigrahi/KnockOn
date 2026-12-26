"""Find the choke points, and test whether DDU is the main one (H1).

    python experiments/choke_points.py              run everything, about 10 minutes
    python experiments/choke_points.py --plot-only  use the saved results, run nothing
    python experiments/choke_points.py --fcfs       H1 again under first come, first served

Two methods, as in CLAUDE.md:
1. Where do trains wait, and where did each wait start?
2. Ease one place at a time and see how much delay disappears.
"""

import argparse

import numpy as np
import pandas as pd
from common import INK, MUTED, RESULTS, interval, plt, run_jobs, tidy_axis

from railsim.causes import first_causes, stretch
from railsim.corridor import ARRIVAL_GAP, HEADWAY, LOOPS, PLATFORMS
from railsim.data import STATIONS, segment_times
from railsim.run import run_checked, run_day
from railsim.scenario import Scenario, Timetable

RULE = "passenger_first"
BUSY, QUIET = 140, 40  # goods trains a day each way; 140 is close to the reported traffic
GAPS = (4, 5, 6, 7)  # minutes between arrivals at DDU: my guess is 5
STRETCHES = range(len(STATIONS) - 1)
LAST = len(STATIONS) - 2
EVERYWHERE = ["none", "platform", *(f"stretch {i}" for i in STRETCHES)]


def stretch_names(direction: str) -> list[str]:
    stations = STATIONS if direction == "W" else STATIONS[::-1]
    return [f"{a}-{b}" for a, b in zip(stations, stations[1:])]


def ease(change: str, direction: str, gap: int) -> dict:
    """Corridor settings with one limit eased. Every stretch is eased by the same minute."""
    settings = {"arrival_gap": gap}
    kind, _, where = change.partition(" ")
    if kind == "stretch":
        settings["headway_at"] = {int(where): HEADWAY - 1}
        if int(where) == LAST:
            settings["arrival_gap"] = gap - 1
    elif kind == "loop":
        settings["loops"] = tuple(LOOPS + (i == int(where)) for i in range(len(STATIONS)))
    elif kind == "platform":
        settings["platforms"] = PLATFORMS[direction] + 1
    return settings


def _ease_run(timetable: Timetable, job: tuple) -> dict:
    direction, goods, gap, change, seed, *rule = job  # the rule is optional
    scenario = Scenario(goods_per_day=goods, faults=True, seed=seed)
    delays = run_day(timetable, direction, scenario, rule[0] if rule else RULE, ease(change, direction, gap))
    is_goods = delays["type"] == "Goods"
    return {
        "direction": direction, "goods": goods, "gap": gap, "change": change, "seed": seed,
        "all": delays["delay"].mean(),
        "passenger": delays.loc[~is_goods, "delay"].mean(),
        "goods_delay": delays.loc[is_goods, "delay"].mean(),
    }


def _trace_run(timetable: Timetable, job: tuple) -> list[dict]:
    direction, faults, seed = job
    scenario = Scenario(goods_per_day=BUSY, faults=faults, seed=seed)
    corridor, trains, result = run_checked(timetable, direction, scenario, RULE)
    types = {train.name: train.type for train in trains}
    return [
        {
            "direction": direction, "faults": faults, "seed": seed,
            "goods_train": types[wait.train] == "Goods",
            "stretch": stretch(corridor, wait), "reason": wait.reason,
            "cause_stretch": stretch(corridor, cause), "cause_reason": cause.reason,
            "minutes": wait.end - wait.start,
        }
        for wait, cause in first_causes(result)
        if wait.train.endswith("/1")
    ]


def run_h1(seeds: int, rule: str) -> pd.DataFrame:
    jobs = [("W", BUSY, gap, c, s, rule) for gap in GAPS for c in EVERYWHERE for s in range(seeds)]
    return pd.DataFrame(run_jobs(_ease_run, jobs))


def run_experiments(seeds: int) -> None:
    loops = [f"loop {i}" for i in range(1, len(STATIONS) - 1)]
    jobs = [("W", BUSY, gap, c, s) for gap in GAPS if gap != ARRIVAL_GAP
            for c in EVERYWHERE for s in range(seeds)]
    jobs += [(d, BUSY, ARRIVAL_GAP, c, s) for d in "WE" for c in EVERYWHERE + loops for s in range(seeds)]
    jobs += [("W", QUIET, ARRIVAL_GAP, c, s) for c in EVERYWHERE + loops for s in range(seeds)]
    pd.DataFrame(run_jobs(_ease_run, jobs)).to_csv(RESULTS / "easing.csv", index=False)

    jobs = [(d, faults, s) for d in "WE" for faults in (True, False) for s in range(seeds)]
    rows = pd.DataFrame([row for rows in run_jobs(_trace_run, jobs) for row in rows])
    keys = [c for c in rows.columns if c != "minutes"]
    rows.groupby(keys, as_index=False)["minutes"].sum().to_csv(RESULTS / "waits.csv", index=False)


def saved(easing: pd.DataFrame, direction: str, goods: int, gap: int, column: str = "all") -> pd.DataFrame:
    """Minutes saved per train by each change: mean and 95% interval, on the same days."""
    part = easing[(easing["direction"] == direction) & (easing["goods"] == goods) & (easing["gap"] == gap)]
    table = part.pivot(index="seed", columns="change", values=column)
    difference = table.drop(columns="none").rsub(table["none"], axis=0)
    return pd.DataFrame({"mean": difference.mean(), "ci": difference.apply(interval)})


def label(change: str, direction: str) -> str:
    kind, _, where = change.partition(" ")
    if kind == "stretch":
        return stretch_names(direction)[int(where)] + ", 1 min closer"
    if kind == "loop":
        return (STATIONS if direction == "W" else STATIONS[::-1])[int(where)] + ", 1 more loop"
    return ("DDU" if direction == "W" else "Sasaram") + ", 1 more platform"


def plot_places(easing: pd.DataFrame, waits: pd.DataFrame, path) -> None:
    """Along the corridor: where trains wait, where waits start, and what easing saves."""
    waits = waits[waits["faults"] & ~waits["reason"].isin(["own_fault", "track_blocked"])]
    days = waits["seed"].nunique()
    figure, axes = plt.subplots(3, 2, figsize=(12, 9), sharey="row")
    for col, (direction, title) in enumerate([("W", "Towards DDU"), ("E", "Towards Sasaram")]):
        part = waits[waits["direction"] == direction]
        names = [n.replace("-", "\n") for n in stretch_names(direction)]
        for row, (key, text) in enumerate([
            ("stretch", "Where trains wait (hours a day)"),
            ("cause_stretch", "Where those waits started (hours a day)"),
        ]):
            hours = part.groupby(key)["minutes"].sum().reindex(STRETCHES, fill_value=0) / 60 / days
            axes[row][col].bar(STRETCHES, hours, color="#257de0", width=0.7)
            axes[row][col].set_title(f"{title}: {text}", loc="left", fontsize=10.5, fontweight="bold")
        effect = saved(easing, direction, BUSY, ARRIVAL_GAP).loc[[f"stretch {i}" for i in STRETCHES]]
        axes[2][col].bar(STRETCHES, effect["mean"], yerr=effect["ci"], color="#f47230", width=0.7,
                         error_kw={"ecolor": INK, "lw": 1})
        axes[2][col].axhline(0, color=MUTED, lw=0.8)
        axes[2][col].set_title(f"{title}: Minutes saved per train if trains run 1 min closer there",
                               loc="left", fontsize=10.5, fontweight="bold")
        for ax in axes[:, col]:
            tidy_axis(ax)
            ax.set_xticks(STRETCHES, names, fontsize=8)
    figure.suptitle("Where trains wait is not always where the problem is", x=0.02, ha="left",
                    fontsize=15, fontweight="bold")
    figure.text(0.02, 0.01, f"Simulated, passenger-first rule, {BUSY} synthetic goods trains a day each way, synthetic faults, "
                f"{days} random days. Left to right is the direction of travel.\n"
                f"Assumes {HEADWAY} min between trains and {ARRIVAL_GAP} min between arrivals at the end. "
                "Black lines are 95% confidence.", color=MUTED, fontsize=9)
    figure.tight_layout(rect=(0, 0.05, 1, 0.96), h_pad=2)
    figure.savefig(path, dpi=150, facecolor="white")
    plt.close(figure)


def h1_table(easing: pd.DataFrame) -> pd.DataFrame:
    """For each gap at DDU: what easing DDU saves, against the best other stretch."""
    rows = []
    for gap in GAPS:
        effect = saved(easing, "W", BUSY, gap)
        others = effect.loc[[f"stretch {i}" for i in STRETCHES if i != LAST]]
        best = others["mean"].idxmax()
        rows.append({
            "gap": gap,
            "DDU approach": effect.loc[f"stretch {LAST}", "mean"],
            "DDU ci": effect.loc[f"stretch {LAST}", "ci"],
            "DDU platform": effect.loc["platform", "mean"],
            "best other": others.loc[best, "mean"],
            "other ci": others.loc[best, "ci"],
            "where": stretch_names("W")[int(best.split()[1])],
        })
    return pd.DataFrame(rows).set_index("gap")


def plot_h1(table: pd.DataFrame, path) -> None:
    figure, ax = plt.subplots(figsize=(8, 5))
    x = np.arange(len(table))
    for shift, column, ci, colour, text in [
        (-0.19, "DDU approach", "DDU ci", "#257de0", "Last stretch into DDU"),
        (0.19, "best other", "other ci", "#f47230", "Best stretch anywhere else"),
    ]:
        ax.bar(x + shift, table[column], 0.36, yerr=table[ci], color=colour, label=text,
               error_kw={"ecolor": INK, "lw": 1})
    ax.axhline(0, color=MUTED, lw=0.8)
    ax.set_xticks(x, [f"{gap} min" + ("\n(same as the open line)" if gap == HEADWAY else
                                      "\n(my guess)" if gap == ARRIVAL_GAP else "") for gap in table.index])
    ax.set_xlabel("Assumed gap between arrivals at DDU")
    ax.set_ylabel("Minutes saved per train")
    tidy_axis(ax)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(-0.01, 1.0), ncols=2)
    ax.set_title("The longer the gap at DDU, the more it holds trains up", loc="left", fontsize=13, fontweight="bold", pad=34)
    figure.text(0.02, 0.01, f"Simulated. Effect of 1 minute less between trains on one stretch. {BUSY} synthetic goods trains a day,\n"
                "synthetic faults, passenger-first rule. Black lines are 95% confidence.", color=MUTED, fontsize=9)
    figure.tight_layout(rect=(0, 0.08, 1, 1))
    figure.savefig(path, dpi=150, facecolor="white")
    plt.close(figure)


def print_waits(waits: pd.DataFrame) -> None:
    by_other = ~waits["reason"].isin(["own_fault", "track_blocked"])
    days = waits["seed"].nunique()
    for direction in "WE":
        part = waits[(waits["direction"] == direction) & by_other]
        hours = part.groupby("faults")["minutes"].sum() / 60 / days
        own = waits[(waits["direction"] == direction) & waits["faults"] & ~by_other]["minutes"].sum() / 60 / days
        print(f"\n{direction}: hours a day waiting for other trains: {hours[True]:.1f} with faults, "
              f"{hours[False]:.1f} without. Lost directly to faults: {own:.1f}")
        table = part[part["faults"]].groupby(["cause_reason", "goods_train"])["minutes"].sum().unstack(fill_value=0)
        print("Hours a day by first cause (False = passenger trains waiting, True = goods):")
        print((table / 60 / days).round(1).to_string())


def print_padding(waits: pd.DataFrame, timetable: Timetable) -> None:
    """H1 again: is the timetable's extra time where simulated passenger trains wait?"""
    times = segment_times(timetable.schedule)
    medians = times.groupby(["direction", "from", "to"])["minutes"].median()
    days = waits["seed"].nunique()
    held = waits[(waits["direction"] == "W") & waits["faults"] & ~waits["goods_train"]
                 & ~waits["reason"].isin(["own_fault", "track_blocked"])]
    rows = []
    for i, name in enumerate(stretch_names("W")):
        a, b = name.split("-")
        rows.append({
            "stretch": name,
            "extra minutes in timetable, W over E": medians["W", a, b] - medians["E", b, a],
            "simulated wait per passenger train": held[held["stretch"] == i]["minutes"].sum() / days / 44,
        })
    table = pd.DataFrame(rows).set_index("stretch")
    print("\n" + table.round(2).to_string())
    print(f"Correlation: {table.corr().iloc[0, 1]:.2f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Find the choke points and test H1")
    parser.add_argument("--plot-only", action="store_true")
    parser.add_argument("--seeds", type=int, default=30, help="random days per setup")
    parser.add_argument("--fcfs", action="store_true")
    args = parser.parse_args()
    if args.fcfs:
        path = RESULTS / "easing_fcfs.csv"
        if not args.plot_only:
            run_h1(args.seeds, "fcfs").to_csv(path, index=False)
        print("\nH1 under first come, first served: minutes saved per train")
        print(h1_table(pd.read_csv(path)).round(2).to_string())
        return
    if not args.plot_only:
        run_experiments(args.seeds)
    easing = pd.read_csv(RESULTS / "easing.csv")
    waits = pd.read_csv(RESULTS / "waits.csv")

    print_waits(waits)
    for direction, goods in (("W", BUSY), ("E", BUSY), ("W", QUIET)):
        effect = saved(easing, direction, goods, ARRIVAL_GAP).sort_values("mean", ascending=False)
        effect.index = [label(change, direction) for change in effect.index]
        print(f"\n{direction}, {goods} goods trains: minutes saved per train, best 6 changes")
        print(effect.head(6).round(2).to_string())
    table = h1_table(easing)
    print("\nH1, towards DDU: minutes saved per train")
    print(table.round(2).to_string())
    from railsim.data import load_schedule

    print_padding(waits, Timetable(load_schedule()))
    plot_places(easing, waits, RESULTS / "choke_points.png")
    plot_h1(table, RESULTS / "h1.png")


if __name__ == "__main__":  # needed on Windows, where workers import this file
    main()
