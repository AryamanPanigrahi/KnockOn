"""Shared by the experiments: running many days at once, and one look for charts."""

import math
import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to a file, no window
import matplotlib.pyplot as plt
import pandas as pd

from railsim.data import load_schedule
from railsim.scenario import Timetable

RESULTS = Path(__file__).parent / "results"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e4"
plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 10,
                     "text.color": INK, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED})

_timetable = None  # one copy per worker process


def _start_worker(timetable: Timetable) -> None:
    global _timetable
    _timetable = timetable


def _call(function: Callable, job: tuple) -> object:
    return function(_timetable, job)


def run_jobs(function: Callable, jobs: list[tuple], workers: int | None = None) -> list:
    """Return function(timetable, job) for every job, using all but two processor cores."""
    timetable = Timetable(load_schedule())
    workers = workers or max(1, (os.cpu_count() or 3) - 2)
    with ProcessPoolExecutor(workers, initializer=_start_worker, initargs=(timetable,)) as pool:
        return list(pool.map(_call, [function] * len(jobs), jobs, chunksize=4 if len(jobs) > 100 else 1))


def interval(values: pd.Series) -> float:
    """Half the width of a 95% confidence interval for the mean (Student's t)."""
    n = len(values)
    # Few days need a wider interval. Good to 1% from 8 days up.
    t = 1.96 + 2.37 / (n - 1) + 2.8 / (n - 1) ** 2
    return t * values.std() / math.sqrt(n)


def tidy_axis(ax: plt.Axes) -> None:
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0, labelbottom=True)
