"""Run the bundled examples in sequence. A matched rehearsal never approves an operation."""
from pathlib import Path
import argparse
import json
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
STEPS = [
  [
    "Timeout after effect",
    [
      "@work",
      "--receipt",
      "examples/correction.json",
      "--fault",
      "lost"
    ]
  ],
  [
    "Same event readback",
    [
      "@work",
      "--receipt",
      "examples/correction.json"
    ]
  ],
  [
    "Restore original branch",
    [
      "@work",
      "--receipt",
      "examples/restored.json"
    ]
  ],
  [
    "Review outstanding duties",
    [
      "@work",
      "--close",
      "2026-12-01T15:01:00Z"
    ]
  ]
]


def run():
    results = []
    with tempfile.TemporaryDirectory(prefix="local-review-") as workspace:
        for name, args in STEPS:
            command = [sys.executable, "-I", "-B", "-S", "review.py"]
            command += [workspace if word == "@work" else word for word in args]
            p = subprocess.run(command, cwd=HERE, stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
            if p.returncode not in (0, 2, 3, 4):
                raise ValueError("Execution error")
            if not p.stdout and p.returncode == 2 and b"Unavailable. Check permission" in p.stderr:
                output = {"state": "INVALID"}
            else:
                output = json.loads(p.stdout)
            results.append(dict(case=name, arguments=args, exit=p.returncode, result=output))
    return results


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--json", action="store_true", help="Print the complete local results")
    args = cli.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        rows = run()
        saved = json.loads((HERE / "docs/results.json").read_bytes())
        if json.dumps(rows, sort_keys=True, allow_nan=False) != json.dumps(saved, sort_keys=True, allow_nan=False):
            raise ValueError("Unexpected case")
        if args.json:
            print(json.dumps(rows, indent=2, allow_nan=False))
        else:
            print("A lost reply leaves one effect. Reading it back confirms the change without a second submission.")
            for row in rows:
                print("Matched", row["case"], "· exit", row["exit"])
            print("Read docs/operator-guide.md before adapting the example.")
        return 0
    except (KeyError, OSError, ValueError, subprocess.SubprocessError):
        print("The rehearsal did not match the saved cases. Check the runtime and original files.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
