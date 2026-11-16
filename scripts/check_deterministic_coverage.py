"""Enforce line and branch coverage gates for the entire deterministic package."""
import json
import sys
from pathlib import Path


def main(path: str) -> int:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    totals = data["totals"]
    line = 100 * totals["covered_lines"] / totals["num_statements"]
    branch = 100 * totals["covered_branches"] / totals["num_branches"]
    print(f"src/deterministic: line {line:.2f}% (>85%), branch {branch:.2f}% (>=80%)")
    if line <= 85 or branch < 80:
        print("Coverage gate failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
