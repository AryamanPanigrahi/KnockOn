"""Follow-up to big_changes.py: combinations, heavier traffic and other guesses.

    python experiments/big_checks.py mixes      big changes combined
    python experiments/big_checks.py traffic    how many goods trains each plan can carry
    python experiments/big_checks.py guesses    do the answers survive other guesses?
    python experiments/big_checks.py chart      draw big_changes.png from the saved tables
Add --show to print a saved table without running anything.
"""

import argparse

import pandas as pd
from big_changes import FINAL_DAYS, LINE, Plan, World, run, summary
from common import INK, MUTED, RESULTS, plt, tidy_axis

WHOLE = frozenset(range(LINE))
HALF = frozenset(range(7, LINE))  # the half nearest DDU

MIXES = {
    "Today": Plan(),
    "5% of goods away": Plan(away=0.05),
    "10% of goods away": Plan(away=0.1),
    "3 min": Plan(headway=3),
    "3 min + bypass": Plan(headway=3, bypass=0.5),
    "3 min + 10% away": Plan(headway=3, away=0.1),
    "3 min + 25% away": Plan(headway=3, away=0.25),
    "Bypass + 25% away": Plan(bypass=0.5, away=0.25),
    "3 min + bypass + 10% away": Plan(headway=3, bypass=0.5, away=0.1),
    "3 min + bypass + 25% away": Plan(headway=3, bypass=0.5, away=0.25),
    "3 min + half fourth track": Plan(headway=3, fourth=HALF),
    "Whole fourth track": Plan(fourth=WHOLE),
    "Whole fourth track + bypass": Plan(fourth=WHOLE, bypass=0.5),
    "Whole fourth track + 3 min": Plan(fourth=WHOLE, headway=3),
}
TRAFFIC = (60, 80, 100, 120, 140, 160, 180, 220, 260)
TRAFFIC_PLANS = {
    "Today": Plan(),
    "Bypass": Plan(bypass=0.5),
    "3 min": Plan(headway=3),
    "Half fourth": Plan(fourth=HALF),
    "Whole fourth": Plan(fourth=WHOLE),
}
WORLDS = {
    "Main guess": World(),
    "100 goods trains": World(goods=100),
    "170 goods trains": World(goods=170),
    "No Patna goods": World(patna_goods=0),
    "80 Patna goods": World(patna_goods=80),
    "Arrival gap 4": World(gap=4),
    "Arrival gap 7": World(gap=7),
    "Trains 5 min apart": World(headway=5, gap=6),
    "Goods at 45 km/h": World(goods_speed=45),
    "Goods at 65 km/h": World(goods_speed=65),
    "Third track to DDU only": World(third="W"),
    "Third track from DDU only": World(third="E"),
}


def guess_plans(world: World) -> dict[str, Plan]:
    return {
        "Today": Plan(),
        "Bypass": Plan(bypass=0.5),
        "1 min closer": Plan(headway=world.headway - 1),
        "25% away": Plan(away=0.25),
        "Half fourth": Plan(fourth=HALF),
        "Whole fourth": Plan(fourth=WHOLE),
    }


def mixes() -> pd.DataFrame:
    return run({name: (World(), plan) for name, plan in MIXES.items()}, FINAL_DAYS)


def _grid(cases: dict[str, tuple[World, dict[str, Plan]]], days: range) -> pd.DataFrame:
    jobs = {f"{case}|{name}": (world, plan)
            for case, (world, plans) in cases.items() for name, plan in plans.items()}
    runs = run(jobs, days)
    runs[["case", "plan"]] = runs["plan"].str.split("|", expand=True)
    return runs


def traffic() -> pd.DataFrame:
    return _grid({str(n): (World(goods=n), TRAFFIC_PLANS) for n in TRAFFIC}, range(12))


def guesses() -> pd.DataFrame:
    return _grid({name: (w, guess_plans(w)) for name, w in WORLDS.items()}, range(12))


STAGES = {"mixes": mixes, "traffic": traffic, "guesses": guesses}


def show(runs: pd.DataFrame) -> None:
    if "case" not in runs:
        print(summary(runs).round(1).to_string(index=False))
        return
    tables = pd.concat({case: summary(g) for case, g in runs.groupby("case", sort=False)}, names=["case"])
    tables = tables.reset_index("case")
    for value in ("cut_%", "ci", "min_passenger", "min_goods"):
        print(f"\n{value}")
        print(tables.pivot(index="case", columns="plan", values=value)
              .loc[runs["case"].unique(), runs["plan"].unique()].round(1).to_string())


def chart() -> None:
    figure, (left, right) = plt.subplots(1, 2, figsize=(12, 5.2))

    table = summary(pd.read_csv(RESULTS / "big_curve.csv"))
    whole = table[table["plan"] == f"best/{LINE}"]
    for name, colour, style in (("best", "#257de0", "-"), ("from DDU", "#f47230", "-"),
                                ("from Sasaram", "#8f8f8c", "-")):
        line = table[table["plan"].str.startswith(name) | (table["plan"] == "Today")]
        line = pd.concat([line, whole]).drop_duplicates("km")
        label = {"best": "Best places first"}.get(name, f"Starting {name}")
        left.plot(line["km"], line["cut_%"], style, color=colour, lw=2, marker="o", ms=4, label=label)
    left.set_title("Where you build hardly matters, only how much", loc="left", fontsize=11, fontweight="bold")
    left.set_xlabel("km of fourth track")
    left.set_ylabel("Time lost to other trains, % removed")
    left.legend(frameon=False, loc="upper left")

    runs = pd.read_csv(RESULTS / "big_traffic.csv")
    names = {"Today": "Today's three tracks", "3 min": "Trains 3 min apart, not 4", "Whole fourth": "Fourth track, whole line"}
    for (plan, label), colour in zip(names.items(), ("#8f8f8c", "#f47230", "#257de0")):
        found = {n: summary(g).set_index("plan").loc[plan, "min_goods"] for n, g in runs.groupby("case")}
        right.plot(list(found), list(found.values()), color=colour, lw=2, marker="o", ms=4, label=label)
    right.set_title("A fourth track carries far more goods trains", loc="left", fontsize=11, fontweight="bold")
    right.set_xlabel("Goods trains a day, each way")
    right.set_ylabel("Minutes lost per goods train")
    right.legend(frameon=False, loc="upper left")
    for ax in (left, right):
        tidy_axis(ax)
        ax.set_ylim(bottom=0)
    figure.suptitle("What it takes to fix the line", x=0.02, ha="left", fontsize=15, fontweight="bold", color=INK)
    figure.text(0.02, 0.01, "Simulated. Goods trains and faults are synthetic. Left: 140 goods trains a day each way, 30 random days. "
                "Right: 12 random days.\nPassenger-first rule, third track shared, Patna trains included on the last 4 km.",
                color=MUTED, fontsize=9)
    figure.tight_layout(rect=(0, 0.07, 1, 0.97))
    figure.savefig(RESULTS / "big_changes.png", dpi=150, facecolor="white")
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the big changes")
    parser.add_argument("stage", choices=[*STAGES, "chart"])
    parser.add_argument("--show", action="store_true", help="only print the saved table")
    args = parser.parse_args()
    if args.stage == "chart":
        chart()
        return
    path = RESULTS / f"big_{args.stage}.csv"
    if not args.show:
        STAGES[args.stage]().to_csv(path, index=False)
    show(pd.read_csv(path, dtype={"case": str}))


if __name__ == "__main__":  # needed on Windows, where workers import this file
    main()
