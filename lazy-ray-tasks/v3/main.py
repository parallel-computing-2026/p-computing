import os
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path

import orjson


def error(text: str) -> None:
    print(f"error: {text}", file=sys.stderr)
    help()
    sys.exit(1)


def help() -> None:
    print("usage:\n main.py logs.json 4")


def analyze(filename: Path | str, start: int, end: int) -> tuple[int, int]:
    """
    analyze parses JSON log-rows in filename and calculates a running sum
    of the `temperature` field.

    It works with the following format:
    ```
    {
        "time": "2026-11-17T13:33:56.7246204+02:00",
        "level": "INFO",
        "msg": "recorded temperature",
        "temperature": 62, // int [1; 100]
        "instance_id": "5f800d4d-dd55-4624-adc5-68ad54201211" // UUIDv4
    }
    ```
    """

    total = 0
    count = 0
    with open(filename, "rb") as rfile:
        if start != 0:
            # skip a partial line (the previous chunk will handle it)
            rfile.seek(start - 1)
            rfile.readline()

        pos = rfile.tell()
        while pos < end:
            line = rfile.readline()
            if not line:
                break

            # will absolutely shit itself on invalid JSON data
            dump = orjson.loads(line)
            total += dump["temperature"]
            count += 1

            pos += len(line)

    return (total, count)


DEFAULT_NUM_CPUS: int = os.cpu_count() or 1


def main(filename: Path, num_cpus: int = DEFAULT_NUM_CPUS) -> None:
    print(f"starting process pool executor with {num_cpus=}")

    chunks = num_cpus * 20  # tune this knob, but 20 is more or less fine

    size = filename.stat().st_size
    bounds = [size * i // chunks for i in range(chunks + 1)]
    starts = bounds[:-1]
    ends = bounds[1:]

    with ProcessPoolExecutor(max_workers=num_cpus) as pool:
        results = list(pool.map(analyze, repeat(filename), starts, ends))

    total = sum(t for t, _ in results)
    count = sum(c for _, c in results)

    if count == 0:
        error("no log rows found")

    print(f"the average temperature is {(total / count):.2f}")


ARGUMENT_COUNT: int = 2

if __name__ == "__main__":
    if len(sys.argv[1:]) != ARGUMENT_COUNT:
        error(f"requires {ARGUMENT_COUNT} arguments, got {len(sys.argv[1:])}")

    filename = Path(sys.argv[1])
    if not filename.is_file():
        error(f"{filename} is not a regular file")

    try:
        num_cpus = int(sys.argv[2])
        if num_cpus < 1:
            raise ValueError

    except ValueError:
        error(f"{sys.argv[2]} is not an valid integer that is greater than 1")
    else:
        main(filename, num_cpus)
