"""Do the choke points stay the same with a third track?

    python experiments/third_track.py              run everything, several minutes
    python experiments/third_track.py --plot-only  use the saved results, run nothing

Nobody told us how the real third track is used, so we try: not at all, all for this
direction, and shared by both. We also do not know whether two tracks into DDU merge
before the platforms ("merge") or stay apart ("apart"), so we try both.
"""

import argparse

import numpy as np
import pandas as pd
from choke_points import BUSY, LAST, RULE, STRETCHES, ease, stretch_names
from common import INK, MUTED, RESULTS, interval, plt, run_jobs, tidy_axis

from railsim.corridor import ARRIVAL_GAP
from railsim.metrics import exit_delays
from railsim.run import run_both, run_checked
from railsim.scenario import Scenario, Timetable

CHANGES = ["none", "platform", *(f"stretch {i}" for i in STRETCHES)]  # numbered towards DDU
SETUPS = {  # (use, do the tracks merge at the end) -> label
    ("none", False): "No third track",
    ("own", True): "All for this direction,\ntracks merge at the end",
    ("own", False): "All for this direction,\ntracks stay apart",
    ("shared", True): "Shared by both directions,\ntracks merge at the end",
    ("shared", False): "Shared by both directions,\ntracks stay apart",
}


def settings(change: str, direction: str, merge: bool) -> dict:
    """The same real stretch is number 0 towards DDU and number 13 towards Sasaram."""
    kind, _, where = change.partition(" ")
    if kind == "stretch" and direction == "E":
        change = f"stretch {LAST - int(where)}"
    return {**ease(change, direction, ARRIVAL_GAP), "tracks_meet_at_end": merge}


def _run(timetable: Timetable, job: tuple) -> list[dict]:
    (use, merge), change, seed = job
    scenario = Scenario(goods_per_day=BUSY, faults=True, seed=seed)
    changes = {d: settings(change, d, merge) for d in "WE"}
    if use == "shared":
        runs = run_both(timetable, scenario, RULE, "shared", changes)
    else:
        runs = {
            d: run_checked(timetable, d, scenario, RULE, {**changes[d], "third_track": use == "own"})
            for d in "WE"
        }
    rows = []
    for d, (corridor, trains, result) in runs.items():
        delays = exit_delays(corridor, trains, result)
        delays = delays[delays["train"].str.endswith("/1")]
        is_goods = delays["type"] == "Goods"
        rows.append({
            "use": use, "merge": merge, "change": change, "seed": seed, "direction": d,
            "all": delays["delay"].mean(),
            "passenger": delays.loc[~is_goods, "delay"].mean(),
            "goods": delays.loc[is_goods, "delay"].mean(),
            "waited": delays["waited"].mean(),
            "third_%": 100 * len(result.third_runs) / (len(trains) * len(STRETCHES)),
        })
    return rows


def saved(runs: pd.DataFrame, setup: tuple, direction: str) -> pd.DataFrame:
    """Minutes saved per train by each change: mean and 95% interval, on the same days."""
    use, merge = setup
    part = runs[(runs["use"] == use) & (runs["merge"] == merge) & (runs["direction"] == direction)]
    table = part.pivot(index="seed", columns="change", values="all")
    difference = table.drop(columns="none").rsub(table["none"], axis=0)
    return pd.DataFrame({"mean": difference.mean(), "ci": difference.apply(interval)})


def name(change: str, direction: str) -> str:
    if change == "platform":
        return "extra platform"
    a, b = stretch_names("W")[int(change.split()[1])].split("-")
    return f"{a}-{b}" if direction == "W" else f"{b}-{a}"


def print_tables(runs: pd.DataFrame) -> None:
    base = runs[runs["change"] == "none"]
    table = base.groupby(["direction", "use", "merge"])[["all", "passenger", "goods", "waited", "third_%"]].mean()
    print("Average minutes per train, nothing eased:\n" + table.round(1).to_string())
    for direction in "WE":
        for setup in SETUPS:
            effect = saved(runs, setup, direction).sort_values("mean", ascending=False).head(4)
            best = ", ".join(f"{name(c, direction)} {r['mean']:.2f}±{r['ci']:.2f}" for c, r in effect.iterrows())
            print(f"{direction} {setup}: {best}")


def plot(runs: pd.DataFrame, path) -> None:
    """Towards DDU: what each stretch is worth, one small chart per setup."""
    figure, axes = plt.subplots(len(SETUPS), 1, figsize=(10, 11), sharex=True, sharey=True)
    for ax, (setup, title) in zip(axes, SETUPS.items()):
        effect = saved(runs, setup, "W").loc[[f"stretch {i}" for i in STRETCHES]]
        colours = ["#257de0" if i == LAST else "#8f8f8c" for i in STRETCHES]
        ax.bar(np.arange(len(effect)), effect["mean"], yerr=effect["ci"], color=colours, width=0.7,
               error_kw={"ecolor": INK, "lw": 1})
        ax.axhline(0, color=MUTED, lw=0.8)
        ax.set_title(title.replace("\n", " "), loc="left", fontsize=10.5, fontweight="bold")
        tidy_axis(ax)
        ax.set_xticks(STRETCHES, [n.replace("-", "\n") for n in stretch_names("W")], fontsize=8)
    axes[2].set_ylabel("Minutes saved per train if trains run 1 minute closer there")
    days = runs["seed"].nunique()
    figure.suptitle("Towards DDU: what each stretch is worth, with and without a third track",
                    x=0.02, ha="left", fontsize=14, fontweight="bold")
    figure.text(0.02, 0.01, f"Simulated, passenger-first rule, {BUSY} synthetic goods trains a day each way, synthetic faults, "
                f"{days} random days.\nBlue: the last stretch, into DDU. Assumes {ARRIVAL_GAP} min between arrivals at DDU. "
                "Black lines are 95% confidence.", color=MUTED, fontsize=9)
    figure.tight_layout(rect=(0, 0.045, 1, 0.97), h_pad=1.5)
    figure.savefig(path, dpi=150, facecolor="white")
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description="Do the choke points stay the same with a third track?")
    parser.add_argument("--plot-only", action="store_true")
    parser.add_argument("--seeds", type=int, default=30, help="random days per setup")
    args = parser.parse_args()
    path = RESULTS / "third_track.csv"
    if not args.plot_only:
        jobs = [(setup, change, seed) for seed in range(args.seeds) for setup in SETUPS for change in CHANGES]
        rows = [row for rows in run_jobs(_run, jobs) for row in rows]
        pd.DataFrame(rows).to_csv(path, index=False)
    runs = pd.read_csv(path)
    print_tables(runs)
    plot(runs, RESULTS / "third_track.png")


if __name__ == "__main__":  # needed on Windows, where workers import this file
    main()
