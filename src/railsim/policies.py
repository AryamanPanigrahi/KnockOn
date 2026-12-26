"""Dispatching policies. A policy looks at the state and never changes it."""

from railsim.model import Policy, State, Train


def fcfs(state: State, train: str) -> str | None:
    """First come, first served: never hold a train for another."""
    return None


def timetable_order(trains: list[Train]) -> Policy:
    """Keep the planned order: wait for any train planned to be ahead by the next station.

    Meant for undisturbed runs. If a train runs very late, others would wait for it.
    """
    # For each station, trains in planned order of arrival there.
    order = {
        station: sorted(trains, key=lambda train: train.planned[station])
        for station in range(1, len(trains[0].planned))
    }

    def policy(state: State, name: str) -> str | None:
        segment = state.reached[name]
        for other in order[segment + 1]:
            if other.name == name:
                return None
            if state.entered[other.name] < segment:
                return other.name
        return None

    return policy
