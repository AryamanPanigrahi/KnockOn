"""What would it take to remove most of the time lost on this line?

Every plan is a mix of big changes, so a plan can be combined with any other.
The Patna line's trains are included on the last 4 km into DDU.

Run the stages in this order. Each saves a table in experiments/results/.
    python experiments/big_changes.py levers      one big change at a time
    python experiments/big_changes.py search      where a fourth track helps most, on trial days
    python experiments/big_changes.py curve       how much each length of fourth track removes
    python experiments/big_changes.py traffic     how each plan copes with more goods trains
    python experiments/big_changes.py guesses     do the answers survive other guesses?
Add --show to print a saved table without running anything.
"""

import argparse
import random
from dataclasses import dataclass, replace

import pandas as pd
from common import RESULTS, interval, run_jobs

from railsim.builds import _over_bypass, uses_bypass
from railsim.corridor import KM
from railsim.data import STATIONS
from railsim.engine import simulate, simulate_pair
from railsim.metrics import find_broken_stops, find_head_on, find_violations, time_lost
from railsim.patna import JUNCTION_KM, add_junction, load_patna, patna_trains
from railsim.scenario import Scenario, Timetable, build, make_policy

RULE = "passenger_first"
LINE = len(STATIONS) - 1  # stretches; the last one stops at the junction
KMS = [KM[b] - KM[a] for a, b in zip(STATIONS, STATIONS[1:])]
KMS[-1] -= JUNCTION_KM


@dataclass(frozen=True)
class Plan:
    """What is changed. The defaults are the line as it is."""

    fourth: frozenset[int] = frozenset()  # stretches with a fourth track, 0 = from Sasaram
    patna_apart: bool = False  # two extra tracks, so Patna trains share nothing
    away: float = 0  # share of goods trains sent by another route
    bypass: float = 0  # share of goods trains using the Ganj Khawaja bypass
    headway: int | None = None  # minutes between trains, everywhere, and at DDU
    goods_speed: int | None = None
    platforms: int = 0  # extra platforms at DDU
    loops: int = 0  # extra loops per direction at every station

    def km(self) -> float:
        """Kilometres of new track."""
        return round(
            sum(KMS[i] for i in self.fourth)
            + self.patna_apart * 2 * JUNCTION_KM
            + 2.7 * (self.bypass > 0)
            + self.loops * 2 * (len(STATIONS) - 2),
            1,
        )


@dataclass(frozen=True)
class World:
    """One set of guesses about how the line really works."""

    goods: int = 140  # a day, each way
    patna_goods: int = 40  # a day, each way
    headway: int = 4
    gap: int = 5
    third: str = "shared"
    goods_speed: int = 55
    # Weak stretches, as (stretch, value) pairs. Every track there is affected.
    gaps: tuple[tuple[int, int], ...] = ()  # minutes between trains there
    slow: tuple[tuple[int, float], ...] = ()  # running takes this many times as long


_patna: pd.DataFrame | None = None


def simulate_plan(timetable: Timetable, world: World, plan: Plan, seed: int) -> dict:
    global _patna
    if _patna is None:
        _patna = load_patna()
    speed = plan.goods_speed or world.goods_speed
    scenario = Scenario(goods_per_day=world.goods, goods_speed=speed, faults=True, seed=seed)
    parts = []
    for d in "WE":
        corridor, trains = build(timetable, d, scenario)
        # The same trains leave whatever the plan, and a larger share contains the smaller
        trains = [t for t in trains if not (t.type == "Goods" and _draw(t, seed) < plan.away)]
        trains = [
            _over_bypass(t, corridor, d) if uses_bypass(t, plan.bypass, seed) else t for t in trains
        ]
        corridor, trains = _with_junction(corridor, trains, d)
        places = len(corridor.stations)
        if not plan.patna_apart:
            trains += patna_trains(
                _patna, d, places, world.patna_goods, speed, scenario.goods_length, True, seed, 3
            )
        def here(i: int) -> int:  # the number of stretch i in this direction
            return i if d == "W" else places - 2 - i

        fourth = {here(i) for i in plan.fourth}
        for i, times in world.slow:
            trains = [_slower(t, here(i), times) for t in trains]
        headway = plan.headway or world.headway
        corridor = replace(
            corridor,
            fourth_on=corridor.fourth_on | fourth,
            third_track=world.third in (d, "shared"),
            headway=headway,
            headway_at={here(i): minutes for i, minutes in world.gaps},
            arrival_gap=min(world.gap, headway + world.gap - world.headway),
            platforms=corridor.platforms + plan.platforms * (d == "W"),
            loops=tuple(n + plan.loops if n else 0 for n in corridor.loops),
        )
        parts.append((corridor, trains, make_policy(RULE, corridor, trains)))
    if world.third == "shared":
        results = simulate_pair(*parts)
        problems = find_head_on(*((p[0], r) for p, r in zip(parts, results)))
    else:  # the two directions do not affect each other
        results, problems = [simulate(*part) for part in parts], []
    row = {"seed": seed}
    oncoming = results[::-1] if world.third == "shared" else [None, None]
    for d, (corridor, trains, _), result, other in zip("WE", parts, results, oncoming):
        problems += find_violations(corridor, result, other) + find_broken_stops(corridor, trains, result)
        for train in trains:
            if not train.name.endswith("/1"):
                continue
            kind = "patna" if train.run_times.count(0) else (
                "goods" if train.type == "Goods" else "passenger")
            lost = time_lost(corridor, train, result)
            row[f"{kind}_{d}"] = row.get(f"{kind}_{d}", 0) + lost
            row[f"n_{kind}_{d}"] = row.get(f"n_{kind}_{d}", 0) + 1
        for wait in result.waits:
            if wait.blocked_by and wait.train.endswith("/1"):
                # Someone waiting at a station is waiting for the stretch ahead
                at = corridor.stations.index(wait.place.split("-")[0])
                stretch = at if d == "W" else places - 2 - at
                key = f"wait_{stretch}"
                row[key] = row.get(key, 0) + wait.end - wait.start
    if problems:
        raise RuntimeError(f"{plan} {seed}: {len(problems)} broken rules, first: {problems[0]}")
    return row


def _slower(train, stretch: int, times: float):
    runs = list(train.run_times)
    runs[stretch] = round(runs[stretch] * times)
    return replace(train, run_times=tuple(runs))


def _draw(train, seed: int) -> float:
    """A fixed number from 0 to 1 for each train, to pick which ones go another way."""
    return random.Random(f"away/{seed}/{train.name}").random()


def _with_junction(corridor, trains, d):
    """Add the junction. Trains that join or leave at Ganj Khawaja keep doing so."""
    split_corridor, split = add_junction(corridor, trains, d)
    if d == "E":  # everything after the junction moved up by one
        split = [replace(t, start=t.start + (t.start > 0)) for t in split]
    return split_corridor, split


def run(plans: dict[str, tuple[World, Plan]], seeds: range) -> pd.DataFrame:
    jobs = [(name, world, plan, seed) for name, (world, plan) in plans.items() for seed in seeds]
    rows = run_jobs(_job, jobs)
    return pd.DataFrame(rows).fillna(0)


def _job(timetable: Timetable, job: tuple) -> dict:
    name, world, plan, seed = job
    return {"plan": name, "km": plan.km(), **simulate_plan(timetable, world, plan, seed)}


def total(runs: pd.DataFrame) -> pd.Series:
    """Minutes a day lost by every train, both directions."""
    columns = [f"{k}_{d}" for k in ("passenger", "goods", "patna") for d in "WE"]
    return runs[[c for c in columns if c in runs]].sum(axis=1)


def summary(runs: pd.DataFrame, base: str = "Today") -> pd.DataFrame:
    kinds = ("passenger", "goods", "patna")
    runs = runs.assign(**{k: runs[f"{k}_W"] + runs[f"{k}_E"] if f"{k}_W" in runs else 0 for k in kinds},
                       **{f"n_{k}": runs[f"n_{k}_W"] + runs[f"n_{k}_E"] for k in kinds})
    runs["total"] = runs[list(kinds)].sum(axis=1)
    before = runs[runs["plan"] == base].set_index("seed")["total"]
    rows = []
    for name, g in runs.groupby("plan", sort=False):
        g = g.set_index("seed")
        cut = 100 * (before - g["total"]) / before.mean()
        rows.append({"plan": name, "km": g["km"].iloc[0], "lost_hours": g["total"].mean() / 60,
                     "cut_%": cut.mean(), "ci": interval(cut),
                     **{f"min_{k}": g[k].sum() / max(1, g[f"n_{k}"].sum()) for k in kinds}})
    return pd.DataFrame(rows)


LEVERS = {
    "Today": Plan(),
    "Bypass 50%": Plan(bypass=0.5),
    "Patna apart": Plan(patna_apart=True),
    "4 more platforms": Plan(platforms=4),
    "Extra loop everywhere": Plan(loops=1),
    "Fourth track, whole line": Plan(fourth=frozenset(range(LINE))),
    "Fourth track, DDU half": Plan(fourth=frozenset(range(7, LINE))),
    "Fourth track, Sasaram half": Plan(fourth=frozenset(range(7))),
    "Trains 3 min apart": Plan(headway=3),
    "Trains 2 min apart": Plan(headway=2),
    "Goods at 75 km/h": Plan(goods_speed=75),
    "25% of goods away": Plan(away=0.25),
    "50% of goods away": Plan(away=0.5),
    "All goods away": Plan(away=1.0),
}

FINAL_DAYS = range(30)
TRIAL_DAYS = range(100, 112)  # for choosing only, so lucky choices get no head start


def fourth(*stretches: int) -> Plan:
    return Plan(fourth=frozenset(stretches))


def levers() -> pd.DataFrame:
    return run({name: (World(), plan) for name, plan in LEVERS.items()}, FINAL_DAYS)


def search() -> pd.DataFrame:
    """Add one stretch at a time, always the one that saves the most per km."""
    chosen: list[int] = []
    rows = []
    before = total(run({"Today": (World(), Plan())}, TRIAL_DAYS)).mean()
    while len(chosen) < LINE:
        options = [i for i in range(LINE) if i not in chosen]
        runs = run({str(i): (World(), fourth(*chosen, i)) for i in options}, TRIAL_DAYS)
        after = total(runs).groupby(runs["plan"]).mean()
        gains = {i: (before - after[str(i)]) / KMS[i] for i in options}
        best = max(gains, key=gains.get)
        chosen.append(best)
        before = after[str(best)]
        rows.append({"step": len(chosen), "stretch": best, "from": STATIONS[best],
                     "to": STATIONS[best + 1], "km": KMS[best], "lost_hours": before / 60,
                     "gain_per_km": gains[best], "worst_option": min(gains.values())})
        print(rows[-1], flush=True)
    return pd.DataFrame(rows)


def curve() -> pd.DataFrame:
    """Three ways to build it piece by piece: best places first, from DDU, from Sasaram."""
    order = pd.read_csv(RESULTS / "big_search.csv")["stretch"].tolist()
    orders = {"best": order, "from DDU": list(range(LINE))[::-1], "from Sasaram": list(range(LINE))}
    plans = {"Today": (World(), Plan())}
    for name, places in orders.items():
        for n in range(1, LINE if name != "best" else LINE + 1):
            plans[f"{name}/{n}"] = (World(), fourth(*places[:n]))
    return run(plans, FINAL_DAYS)


STAGES = {"levers": levers, "search": search, "curve": curve}


def main() -> None:
    parser = argparse.ArgumentParser(description="What would it take to remove most delay?")
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("--show", action="store_true", help="only print the saved table")
    args = parser.parse_args()
    path = RESULTS / f"big_{args.stage}.csv"
    if not args.show:
        STAGES[args.stage]().to_csv(path, index=False)
    table = pd.read_csv(path)
    print((summary(table) if "seed" in table else table).round(1).to_string(index=False))


if __name__ == "__main__":  # needed on Windows, where workers import this file
    main()
