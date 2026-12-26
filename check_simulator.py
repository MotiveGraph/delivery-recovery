"""Exercise the rehearsal through independent SQLite connections and simulated failures."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from simulator import demo, inspect, step


def run(policy, examples):
    packet = policy.read(examples / "consent.json")
    restore = policy.read(examples / "compensation.json")
    for item in demo(policy, packet)["rows"]:
        left, right = item["interrupted"], item["recovered"]
        assert not left["receipt"]
        assert left["provider"]["effects"] == int(item["fault"] in ("after-effect", "before-receipt"))
        if item["fault"] == "before-effect":
            assert right["state"] == "uncertain" and item["next_owner"] == "integration-owner"
            assert not right["receipt"] and right["provider"]["attempts"] == 0
        else:
            assert right["state"] == "confirmed" and right["receipt"] == right["provider"]["ref"]
            assert right["provider"]["attempts"] == right["provider"]["effects"] == 1
            assert right["trail"] == ["proposed", "prepared", "attempted", "confirmed"]

    def call(tool, fault="none", current=packet):
        return step(folder, policy, current, tool, fault)

    with TemporaryDirectory() as folder:
        assert call("readback")["reason"] == "OUT_OF_ORDER"
        assert call("dispatch")["state"] == "hold"
        assert call("prepare", current=restore)["state"] == "hold"
        assert call("prepare")["state"] == call("prepare")["state"] == "prepared"
        assert call("readback")["reason"] == "OUT_OF_ORDER"
        for key, value in (("scope", "all"), ("cost_limit", 2), ("required_reviewer", "other"),
                           ("evidence", None), ("now", packet["approval"]["issued"])):
            changed = deepcopy(packet)
            changed["current"][key] = value
            assert call("dispatch", current=changed)["state"] == "hold", key
        for key in ("request", "approval"):
            changed = deepcopy(packet)
            if key == "request":
                changed["request"]["arguments"]["after"] = "east"
                changed["approval"]["request"] = changed["request"]
            else:
                changed["approval"]["cost_limit"] = 4
            assert call("dispatch", current=changed)["reason"] == "CHANGED_INTENT"
        assert inspect(folder)[0]["provider"]["attempts"] == 0

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(call, ["dispatch"] * 4))
        assert sum(r["state"] == "attempted" for r in results) == 1
        assert call("prepare", current=restore)["reason"] == "UNCONFIRMED_ORIGINAL"
        assert inspect(folder)[0]["provider"]["polls"] == 0
        for fault in ("unavailable", "partial", "conflict"):
            result = call("readback", fault)
            assert result["state"] == "uncertain" and "receipt" not in result
            assert call("dispatch")["reason"] == "READBACK_REQUIRED"
        assert call("readback")["state"] == "confirmed"
        for tool in ("dispatch", "prepare", "readback"):
            assert call(tool)["state"] == "no-op"
        wrong = deepcopy(restore)
        wrong["request"]["arguments"]["after"] = "east"
        wrong["approval"]["request"] = wrong["request"]
        assert call("prepare", current=wrong)["reason"] == "WRONG_REVERSAL"
        assert call("prepare", current=restore)["state"] == "prepared"
        assert call("dispatch", "after-effect", restore)["state"] == "attempted"
        assert inspect(folder)[0]["state"] == "confirmed"
        assert call("readback", current=restore)["state"] == "confirmed"
        assert call("dispatch", current=restore)["state"] == "no-op"
        assert call("dispatch")["prior"] == "compensated"
        original, reversal = inspect(folder)
        assert original["state"] == "compensated" and original["operation_key"] == reversal["reverses"]
        for row in (original, reversal):
            assert row["provider"]["attempts"] == row["provider"]["effects"] == 1

    for key, value in (("revoked", True), ("now", packet["approval"]["expiry"])):
        for tool in ("dispatch", "readback"):
            with TemporaryDirectory() as folder:
                call("prepare")
                if tool == "readback":
                    call("dispatch", "after-effect")
                changed = deepcopy(packet)
                changed["current"][key] = value
                assert call(tool, current=changed)["state"] == "hold"
                assert call(tool)["state"] == "hold"
                audit = inspect(folder)[0]["provider"]
                assert audit["attempts"] == int(tool == "readback") and not audit["polls"]

    with TemporaryDirectory() as folder:
        call("prepare")
        call("dispatch", "before-receipt")
        store = Path(folder) / "provider.sqlite"
        with closing(sqlite3.connect(store)) as db:
            db.execute("UPDATE effect SET receipt='wrong'")
            db.commit()
        assert call("readback")["state"] == "uncertain"
        store.unlink()
        assert call("readback")["reason"] == "MISSING_PROVIDER" and not store.exists()
    with TemporaryDirectory() as folder:
        cwd = Path(folder) / "work"
        cwd.mkdir()
        for tool, fault, state, code in (("prepare", "none", "prepared", 0),
                                         ("dispatch", "after-effect", "attempted", 3),
                                         ("readback", "none", "confirmed", 0)):
            cmd = [sys.executable, "-I", "-B", "-S", Path(__file__).with_name("simulator.py"),
                   "--approval-dir", examples.parent, "--folder", "../run", "--packet", examples / "consent.json",
                   "--tool", tool, "--fault", fault]
            process = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=30)
            assert process.returncode == code and json.loads(process.stdout)["state"] == state, process.stdout
        assert inspect(Path(folder) / "run")[0]["provider"]["attempts"] == 1
    print("Passed interruptions, competing dispatch, stale inputs, disputed readback and compensation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval-dir", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.approval_dir.resolve()))
    import consent
    run(consent, args.approval_dir.resolve() / "examples")
