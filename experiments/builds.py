"""What should be built? Rank options by minutes saved per km of new track.

    python experiments/builds.py --shortlist    pick the best stretch and loops, on trial days
    python experiments/builds.py                compare the finalists on 30 other days
    python experiments/builds.py --plot-only    use the saved results, run nothing

The shortlist uses its own days, so that a lucky winner there gets no head start.
"""

import argparse
from dataclasses import dataclass, replace

import pandas as pd
from choke_points import BUSY, RULE
from common import INK, MUTED, RESULTS, interval, plt, run_jobs, tidy_axis

from railsim.builds import STRETCHES, apply, delay, length
from railsim.data import STATIONS
from railsim.engine import simulate, simulate_pair
from railsim.metrics import find_broken_stops, find_head_on, find_violations
from railsim.scenario import Scenario, Timetable, build, make_policy

SHARES = (0.1, 0.25, 0.5)  # goods trains that do not need DDU: unknown, so try three
TRIAL_DAYS = range(100, 130)


@dataclass(frozen=True)
class World:
    """One set of guesses about how the line really works."""

    third: str = "shared"  # who uses the third track: "shared", "W" or "E"
    merge: bool = True  # do the tracks merge before the platforms?
    gap: int = 5  # minutes between arrivals at the end of the line
    goods: int = BUSY


MAIN = World()
WORLDS = {
    "Main guess": MAIN,
    "Tracks already apart": World(merge=False),
    "Arrival gap 4 min": World(gap=4),
    "Arrival gap 7 min": World(gap=7),
    "100 goods trains": World(goods=100),
    "Third track: to DDU only": World(third="W"),
    "Third track: from DDU only": World(third="E"),
}


def _run(timetable: Timetable, job: tuple) -> list[dict]:
    world, option, share, seed = job
    scenario = Scenario(goods_per_day=world.goods, faults=True, seed=seed)
    parts = []
    for d in "WE":
        corridor, trains = build(timetable, d, scenario)
        corridor = replace(corridor, arrival_gap=world.gap, tracks_meet_at_end=world.merge,
                           third_track=world.third in (d, "shared"))
        if not (option.startswith("fourth") and world.third == d):  # it has two tracks already
            corridor, trains = apply(option, d, corridor, trains, share, seed)
        parts.append((corridor, trains, make_policy(RULE, corridor, trains)))
    if world.third == "shared":
        results = simulate_pair(*parts)
        problems = find_head_on(*((p[0], r) for p, r in zip(parts, results)))
    else:
        results, problems = [simulate(*part) for part in parts], []

    rows = []
    # Without the bypass, the same run is measured once for every share.
    for measured in (share,) if option == "bypass" else (0, *SHARES):
        row = {"option": option, "share": measured, "seed": seed, "passenger": 0, "goods": 0}
        for d, (corridor, trains, _), result in zip("WE", parts, results):
            for train in trains:
                if train.name.endswith("/1"):
                    kind = "goods" if train.type == "Goods" else "passenger"
                    row[kind] += delay(train, corridor, d, result, measured, seed)
        rows.append(row)
    for (corridor, trains, _), result in zip(parts, results):
        problems += find_violations(corridor, result) + find_broken_stops(corridor, trains, result)
    if problems:
        raise RuntimeError(f"{job}: {len(problems)} broken rules, first: {problems[0]}")
    return rows


def run(jobs: list[tuple], world_names: list[str]) -> pd.DataFrame:
    rows = run_jobs(_run, jobs)
    return pd.DataFrame([{"world": w, **row} for w, found in zip(world_names, rows) for row in found])


def saved(runs: pd.DataFrame, weight: int = 1) -> pd.DataFrame:
    """Minutes a day saved by each option, both directions together, on the same days.

    `weight` is how many goods minutes one passenger-train minute is worth.
    """
    runs = runs.assign(total=weight * runs["passenger"] + runs["goods"])
    base = runs[runs["option"] == "none"].set_index(["share", "seed"])["total"]
    rows = []
    for (option, share), group in runs[runs["option"] != "none"].groupby(["option", "share"]):
        if option != "bypass" and share:
            continue
        gain = base[share] - group.set_index("seed")["total"]
        km, short, long = length(option)
        rows.append({"option": option, "share": share, "minutes": gain.mean(), "ci": interval(gain),
                     "km": km, "per_km": gain.mean() / km, "per_km_ci": interval(gain) / km,
                     "per_km_worst": gain.mean() / long, "per_km_best": gain.mean() / short})
    return pd.DataFrame(rows).sort_values("per_km", ascending=False)


def name(option: str, share: float = 0) -> str:
    kind, _, where = option.partition(":")
    if kind == "fourth":
        return f"Fourth track {STATIONS[int(where)]}-{STATIONS[int(where) + 1]}"
    if kind == "loops":
        return f"Extra loops at {where}"
    if kind == "bypass":
        return f"Bypass, {share:.0%} of goods use it"
    return "Separate tracks into DDU"


def shortlist() -> None:
    options = ["none", *(f"fourth:{i}" for i in STRETCHES), *(f"loops:{s}" for s in STATIONS[1:-1])]
    jobs = [(MAIN, o, 0, s) for s in TRIAL_DAYS for o in options]
    run(jobs, ["Main guess"] * len(jobs)).to_csv(RESULTS / "builds_shortlist.csv", index=False)


def finalists() -> list[str]:
    """The best stretch and best loops on the trial days, plus the last stretch into DDU."""
    ranking = saved(pd.read_csv(RESULTS / "builds_shortlist.csv"))["option"].tolist()
    stretch = next(o for o in ranking if o.startswith("fourth"))
    loops = next(o for o in ranking if o.startswith("loops"))
    return list(dict.fromkeys(["separate", stretch, f"fourth:{len(STRETCHES) - 1}", loops]))


def run_finalists(seeds: int) -> None:
    options = [("none", 0), *((o, 0) for o in finalists()), *(("bypass", s) for s in SHARES)]
    jobs, names = [], []
    for world_name, world in WORLDS.items():
        for option, share in options:
            if option == "separate" and not world.merge:
                continue  # they are apart already
            jobs += [(world, option, share, seed) for seed in range(seeds)]
            names += [world_name] * seeds
    run(jobs, names).to_csv(RESULTS / "builds.csv", index=False)


def print_tables(runs: pd.DataFrame) -> None:
    for world, group in runs.groupby("world", sort=False):
        for weight in (1, 3):
            table = saved(group, weight)
            table.insert(0, "build", [name(o, s) for o, s in zip(table["option"], table["share"])])
            print(f"\n{world}, passenger minute = {weight}: minutes a day saved")
            print(table.drop(columns=["option", "share"]).round(0).to_string(index=False))


def plot(runs: pd.DataFrame, path) -> None:
    table = saved(runs[runs["world"] == "Main guess"]).iloc[::-1]
    labels = [f"{name(o, s)}  ({km:g} km)" for o, s, km in zip(table["option"], table["share"], table["km"])]
    figure, axes = plt.subplots(1, 2, figsize=(11.5, 5.2), sharey=True)
    for ax, value, ci, colour, title in [
        (axes[0], "minutes", "ci", "#257de0", "Train-minutes saved a day"),
        (axes[1], "per_km", "per_km_ci", "#f47230", "Train-minutes saved a day, per km built"),
    ]:
        ax.barh(range(len(table)), table[value], xerr=table[ci], color=colour, height=0.65,
                error_kw={"ecolor": INK, "lw": 1})
        ax.axvline(0, color=MUTED, lw=0.8)
        ax.set_title(title, loc="left", fontsize=11, fontweight="bold")
        tidy_axis(ax)
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", color="#e6e6e4")
    axes[0].set_yticks(range(len(table)), labels, color=INK)
    days = runs["seed"].nunique()
    figure.suptitle("What each build is worth", x=0.02, ha="left", fontsize=15, fontweight="bold")
    figure.text(0.02, 0.01, f"Simulated, both directions, passenger-first rule, {BUSY} synthetic goods trains a day each way, "
                f"{days} random days. Third track shared, tracks merge before DDU.\nLengths of the loops and the separate "
                "tracks are guesses. Black lines are 95% confidence.", color=MUTED, fontsize=9)
    figure.tight_layout(rect=(0, 0.08, 1, 0.97))
    figure.savefig(path, dpi=150, facecolor="white")
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description="Rank things to build")
    parser.add_argument("--shortlist", action="store_true")
    parser.add_argument("--plot-only", action="store_true")
    parser.add_argument("--seeds", type=int, default=30, help="random days per setup")
    args = parser.parse_args()
    if args.shortlist:
        shortlist()
        table = saved(pd.read_csv(RESULTS / "builds_shortlist.csv"))
        table["option"] = [name(o) for o in table["option"]]
        print(table[["option", "minutes", "ci", "km", "per_km"]].round(0).to_string(index=False))
        print("Finalists:", finalists())
        return
    if not args.plot_only:
        run_finalists(args.seeds)
    runs = pd.read_csv(RESULTS / "builds.csv")
    print_tables(runs)
    plot(runs, RESULTS / "builds.png")


if __name__ == "__main__":  # needed on Windows, where workers import this file
    main()
