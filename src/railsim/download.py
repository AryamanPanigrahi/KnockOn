"""Download the 2016 DataMeet timetable (CC0) into data/raw/.

Run from the repo root:  python -m railsim.download
Standard library only.
"""

import shutil
import urllib.request
from pathlib import Path

# Pinned to one commit so everyone gets identical data.
COMMIT = "e0c538a1e41ae5eace454d2818902e1065608e16"
BASE_URL = f"https://raw.githubusercontent.com/datameet/railways/{COMMIT}"
RAW_DIR = Path("data/raw")

# File name -> exact size in bytes at that commit.
FILES = {
    "schedules.json": 82_174_280,
    "stations.json": 1_864_683,
    "trains.json": 14_768_598,
}


def fetch(url: str, dest: Path, expected_size: int) -> bool:
    """Download url to dest. Return False if a complete copy is already there."""
    if dest.exists() and dest.stat().st_size == expected_size:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Write to a temporary name, so an interrupted download never looks finished.
    partial = dest.with_name(dest.name + ".part")
    with urllib.request.urlopen(url, timeout=60) as response, partial.open("wb") as out:
        shutil.copyfileobj(response, out)
    size = partial.stat().st_size
    if size != expected_size:
        partial.unlink()
        raise RuntimeError(f"{dest.name}: got {size} bytes, expected {expected_size}")
    partial.replace(dest)
    return True


def main() -> None:
    for name, size in FILES.items():
        print(f"{name} ({size / 1e6:.0f} MB) ... ", end="", flush=True)
        new = fetch(f"{BASE_URL}/{name}", RAW_DIR / name, size)
        print("downloaded" if new else "already there")


if __name__ == "__main__":
    main()
