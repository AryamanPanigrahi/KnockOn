"""If some stretches are worse than others, does a short build in the right place win?

    python experiments/weak_stretches.py one       one weak stretch, several severities
    python experiments/weak_stretches.py uneven    ten made-up lines, every stretch different
    python experiments/weak_stretches.py real      the likely real gap, Kudra to Sasaram
    python experiments/weak_stretches.py chart     draw weak_stretches.png from the saved tables
Add --show to print a saved table without running anything.

Nobody has published the real gap between trains on each stretch, so these lines are
invented. They show what WOULD follow, not what the real line looks like.
"""

import argparse
import math
import random

import pandas as pd
from big_changes import KMS, LINE, Plan, World, fourth, run, total
from common import INK, MUTED, RESULTS, interval, plt, tidy_axis

from railsim.data import STATIONS

DAYS = range(10)
PLACES = (2, 7, 11)  # near Sasaram, in the middle, near DDU
SEVERITY = {
    "none": {},
    "6 min gap": {"gaps": 6},
    "8 min gap": {"gaps": 8},
    "10 min gap": {"gaps": 10},  # about one goods train at a time, as with old signalling
    "50% slower": {"slow": 1.5},
}
LINES = range(10)
GAPS = (3, 4, 4, 5, 6, 8)  # each stretch of an uneven line draws one of these
UNEVEN_DAYS = range(6)


def one() -> pd.DataFrame:
    jobs = {}
    for name, settings in SEVERITY.items():
        for weak in PLACES:
            world = World(**{kind: ((weak, value),) for kind, value in settings.items()})
            jobs[f"{name}|{weak}|today"] = (world, Plan())
            for place in PLACES:
                jobs[f"{name}|{weak}|{place}"] = (world, fourth(place))
        if name == "none":  # the same line three times: run it once
            jobs = {f"none|any|{key.split('|')[2]}": job for key, job in jobs.items()}
    runs = run(jobs, DAYS)
    runs[["severity", "weak", "build"]] = runs["plan"].str.split("|", expand=True)
    return runs


def one_table(runs: pd.DataFrame) -> pd.DataFrame:
    runs = runs.assign(total=total(runs))
    normal = runs[runs["severity"] == "none"]
    repaired = normal[normal["build"] == "today"].set_index("seed")["total"] / 60
    runs = pd.concat([*(normal.assign(weak=str(p)) for p in PLACES), runs[runs["severity"] != "none"]])
    rows = []
    for (severity, weak), g in runs.groupby(["severity", "weak"], sort=False):
        lost = g.pivot(index="seed", columns="build", values="total") / 60
        saved = lost.rsub(lost["today"], axis=0)
        there = saved[weak] / KMS[int(weak)]
        others = sum(saved[str(p)] / KMS[p] for p in PLACES if str(p) != weak) / 2
        rows.append({"severity": severity, "weak": int(weak), "lost_hours": lost["today"].mean(),
                     "repair_saves": (lost["today"] - repaired).mean(), "fourth_there": saved[weak].mean(),
                     "there_%": 100 * saved[weak].mean() / lost["today"].mean(),
                     "per_km_there": there.mean(), "per_km_elsewhere": others.mean(),
                     "difference": (there - others).mean(), "ci": interval(there - others)})
    return pd.DataFrame(rows)


def show_one(runs: pd.DataFrame) -> None:
    print(one_table(runs).round(2).to_string(index=False))


def line_gaps(line: int) -> tuple[tuple[int, int], ...]:
    rng = random.Random(f"uneven/{line}")
    return tuple((i, rng.choice(GAPS)) for i in range(LINE))


def uneven() -> pd.DataFrame:
    jobs = {}
    for line in LINES:
        world = World(gaps=line_gaps(line))
        jobs[f"{line}|today"] = (world, Plan())
        for i in range(LINE):
            jobs[f"{line}|{i}"] = (world, fourth(i))
    runs = run(jobs, UNEVEN_DAYS)
    runs[["line", "build"]] = runs["plan"].str.split("|", expand=True)
    return runs


def stretches(runs: pd.DataFrame) -> pd.DataFrame:
    """One row per stretch of each line: how weak, how much waiting, what a build saves."""
    runs = runs.assign(total=total(runs))
    rows = []
    for line, g in runs.groupby("line"):
        means = g.groupby("build").mean(numeric_only=True)
        today = means.loc["today"]
        for i, gap in line_gaps(int(line)):
            rows.append({"line": int(line), "stretch": i, "gap": gap, "km": KMS[i],
                         "wait_per_km": today.get(f"wait_{i}", 0) / 60 / KMS[i],
                         "saved_%_per_km": 100 * (1 - means.loc[str(i), "total"] / today["total"]) / KMS[i],
                         "lost_hours": today["total"] / 60})
    return pd.DataFrame(rows)


def picks(runs: pd.DataFrame) -> pd.DataFrame:
    """Choose a stretch on half the days, measure what it saves on the other half."""
    halves = [runs[runs["seed"] % 2 == half] for half in (0, 1)]
    rows = []
    for choose, measure in (halves, halves[::-1]):
        seen, result = stretches(choose), stretches(measure)
        for line, g in seen.groupby("line"):
            saved = result[result["line"] == line].set_index("stretch")["saved_%_per_km"]
            rows.append({
                "line": line,
                "Any stretch (average)": saved.mean(),
                "Nearest DDU": saved.loc[LINE - 1],
                "Most waiting per km": saved.loc[g.loc[g["wait_per_km"].idxmax(), "stretch"]],
                "Best on the other days": saved.loc[g.loc[g["saved_%_per_km"].idxmax(), "stretch"]],
            })
    return pd.DataFrame(rows).groupby("line").mean()


def show_uneven(runs: pd.DataFrame) -> None:
    table = stretches(runs)
    value = "saved_%_per_km"
    print("Saved per km, % of time lost, by how weak the stretch is:")
    print(table.groupby("gap")[value].agg(["mean", "min", "max", "count"]).round(2).to_string())
    rows = []
    for line, g in table.groupby("line"):
        rows.append({
            "line": line, "lost_hours": g["lost_hours"].iloc[0], "average": g[value].mean(),
            "best_possible": g[value].max(),
            "pick_largest_gap": g[g["gap"] == g["gap"].max()][value].mean(),
            "pick_most_waiting": g.loc[g["wait_per_km"].idxmax(), value],
            "pick_nearest_DDU": g.loc[g["stretch"].idxmax(), value],
            "rank_match_gap": g["gap"].rank().corr(g[value].rank()),
            "rank_match_waiting": g["wait_per_km"].rank().corr(g[value].rank()),
        })
    lines = pd.DataFrame(rows)
    print("\n" + lines.round(2).to_string(index=False))
    print("\n" + lines.drop(columns="line").agg(["mean", interval]).round(2).to_string())
    found = picks(runs)
    print("\nChosen on some days, measured on others:")
    print(found.agg(["mean", interval]).round(2).T.to_string())
    gain = found["Most waiting per km"] - found["Any stretch (average)"]
    print(f"Most waiting beats the average by {gain.mean():.2f} ± {interval(gain):.2f}, on {(gain > 0).sum()} of {len(gain)} lines")


def chart() -> None:
    figure, (left, right) = plt.subplots(1, 2, figsize=(12, 5))
    table = one_table(pd.read_csv(RESULTS / "weak_one.csv", dtype={"weak": str, "build": str}))
    means = table.groupby("severity", sort=False)[["per_km_there", "per_km_elsewhere", "lost_hours"]].mean()
    names = {"none": "No weak\nstretch", "6 min gap": "6 min\ngap", "8 min gap": "8 min\ngap",
             "10 min gap": "10 min\ngap", "50% slower": "50%\nslower"}
    for shift, column, colour, label in ((-0.2, "per_km_there", "#257de0", "On the weak stretch"),
                                         (0.2, "per_km_elsewhere", "#8f8f8c", "Somewhere else")):
        bars = left.bar([x + shift for x in range(len(means))], means[column], 0.37, color=colour, label=label)
        left.bar_label(bars, fmt="%.1f", color=INK, fontsize=9, padding=2)
    left.set_xticks(range(len(means)), [names[n] for n in means.index])
    left.set_title("One weak stretch: fix that one", loc="left", fontsize=11, fontweight="bold")
    left.set_ylabel("Hours saved a day, per km of fourth track")
    left.legend(frameon=False, loc="upper left")

    found = picks(pd.read_csv(RESULTS / "weak_uneven.csv", dtype={"build": str}))
    order = ["Nearest DDU", "Any stretch (average)", "Most waiting per km"]
    bars = right.bar(range(3), found[order].mean(), 0.55, yerr=[interval(found[c]) for c in order],
                     color=["#8f8f8c", "#8f8f8c", "#257de0"], error_kw={"ecolor": INK, "lw": 1})
    for bar in bars:  # near the base and to the left, clear of the black lines
        right.text(bar.get_x() + 0.06, 0.05, f"{bar.get_height():.1f}", color="white", fontweight="bold")
    right.set_xticks(range(3), ["Nearest DDU", "Any stretch\n(average)", "Most waiting\nper km"])
    right.set_title("Uneven lines: waiting time shows where to build", loc="left", fontsize=11, fontweight="bold")
    right.set_ylabel("% of time lost removed, per km")
    for ax in (left, right):
        tidy_axis(ax)
    figure.suptitle("When some stretches are weaker, place matters", x=0.02, ha="left", fontsize=15, fontweight="bold")
    figure.text(0.02, 0.01, "Simulated. The weak stretches, goods trains and faults are synthetic. Normal gap between trains: 4 min. "
                "Left: average of three places, 10 days.\nRight: ten made-up lines, gaps of 3 to 8 min; chosen on some days, "
                "measured on others. Black lines are 95% confidence.", color=MUTED, fontsize=9)
    figure.tight_layout(rect=(0, 0.08, 1, 0.97))
    figure.savefig(RESULTS / "weak_stretches.png", dpi=150, facecolor="white")
    plt.close(figure)


# Reports say automatic signalling runs from DDU to Kudra, and from Sasaram eastwards (June
# 2026). Between Kudra and Sasaram no report was found. How far apart trains run there is
# a guess, so try three. "One at a time" is how long a goods train needs for each stretch.
KUDRA_SASARAM = (0, 1, 2, 3)  # 25.3 km
NEAR_DDU = (10, 11, 12)  # 25.2 km, to compare the same length of track
OLD_SIGNALS = {
    "5 min": (5, 5, 5, 5),
    "6 min": (6, 6, 6, 6),
    "One at a time": tuple(math.ceil(KMS[i] / 55 * 60) for i in KUDRA_SASARAM),
}


def real() -> pd.DataFrame:
    jobs = {"signals finished|today": (World(), Plan())}
    for name, minutes in OLD_SIGNALS.items():
        world = World(gaps=tuple(zip(KUDRA_SASARAM, minutes)))
        jobs[f"{name}|today"] = (world, Plan())
        jobs[f"{name}|fourth Kudra-Sasaram"] = (world, fourth(*KUDRA_SASARAM))
        jobs[f"{name}|fourth near DDU"] = (world, fourth(*NEAR_DDU))
        jobs[f"{name}|bypass"] = (world, Plan(bypass=0.5))
    runs = run(jobs, range(30))
    runs[["signals", "build"]] = runs["plan"].str.split("|", expand=True)
    return runs


def show_real(runs: pd.DataFrame) -> None:
    runs = runs.assign(hours=total(runs) / 60)
    finished = runs[runs["signals"] == "signals finished"]
    rows = []
    for name in OLD_SIGNALS:
        g = pd.concat([runs[runs["signals"] == name], finished.assign(build="finish the signals")])
        hours = g.pivot(index="seed", columns="build", values="hours")
        waits = g[g["build"] == "today"].mean(numeric_only=True)
        per_km = {i: waits[f"wait_{i}"] / KMS[i] for i in range(LINE)}
        print(f"\n{name}: {hours['today'].mean():.0f} hours lost a day. Most waiting per km: "
              + ", ".join(f"{STATIONS[i]}-{STATIONS[i + 1]}" for i in sorted(per_km, key=per_km.get)[:-5:-1]))
        for build in hours.columns.drop("today"):
            saved = hours["today"] - hours[build]
            rows.append({"signals": name, "build": build, "hours_saved": saved.mean(), "ci": interval(saved),
                         "cut_%": 100 * saved.mean() / hours["today"].mean()})
    print("\n" + pd.DataFrame(rows).round(1).to_string(index=False))


STAGES = {"real": (real, show_real), "one": (one, show_one), "uneven": (uneven, show_uneven)}


def main() -> None:
    parser = argparse.ArgumentParser(description="What if some stretches are weaker?")
    parser.add_argument("stage", choices=[*STAGES, "chart"])
    parser.add_argument("--show", action="store_true", help="only print the saved table")
    args = parser.parse_args()
    if args.stage == "chart":
        chart()
        return
    path = RESULTS / f"weak_{args.stage}.csv"
    run_it, show = STAGES[args.stage]
    if not args.show:
        run_it().to_csv(path, index=False)
    show(pd.read_csv(path, dtype={"weak": str, "build": str}))


if __name__ == "__main__":  # needed on Windows, where workers import this file
    main()
