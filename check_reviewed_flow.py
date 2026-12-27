"""Exercise durable restart, cancellation, and forged outputs on fictional R-17."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import reviewed_flow as flow


def cli(folder, *options, code=3):
    command = [sys.executable, "-I", "-B", "-S", str(ROOT / "reviewed_flow.py"), str(folder), *options]
    event = subprocess.run(command, capture_output=True, timeout=15)
    assert event.returncode == code and not event.stderr, event
    return json.loads(event.stdout)


def restart(root):
    for case, action in (("ordinary", "prepare"), ("ordinary", "dispatch"), ("retry", "dispatch")):
        folder = root / (case + action)
        checkpoint = cli(folder, "--start", case, "--pause-after", action)
        assert checkpoint["reason"] == "CHECKPOINT"
        with closing(sqlite3.connect(folder / flow.LEDGER)) as db:
            key, attempt = db.execute("SELECT operation_key, attempt FROM intent").fetchone()
        final = cli(folder, "--resume", code=0)
        assert final == cli(folder, "--resume", code=0) == flow.preview(case)
        assert key == final["operation_key"] == checkpoint["operation_key"]
        assert final["attempts"] == final["effects"] == 1
        with closing(sqlite3.connect(folder / flow.STORE)) as db:
            assert db.execute("SELECT unit, attempt FROM effect").fetchall() == [(key, attempt)]
        assert cli(folder, "--start", case, code=2)["refused"]
    exhausted = root / "limit"
    for n in (1, 2):
        result = flow.run(exhausted, start="exhausted" if n == 1 else None, pause_after="dispatch")
        assert result["dispatches"] == n and result["attempts"] == 0
    assert cli(exhausted, "--resume") == flow.preview("exhausted")
    assert cli(root / "lost", "--resume", code=2)["refused"]
    assert not (root / "lost").exists()
    with closing(sqlite3.connect(exhausted / flow.STORE)) as db:
        db.execute("UPDATE pair SET id='different'")
        db.commit()
    assert cli(exhausted, "--resume", code=2)["refused"]


def cancellation(root):
    for phase in flow.PHASES:
        case = {"retry": "retry", "escalate": "uncertain"}.get(phase, "ordinary")
        folder = root / ("stop-" + phase)
        stopped = flow.run(folder, start=case, cancel_at=phase)
        assert stopped["reason"] == "OPERATOR_STOP" and stopped["refused"]
        landed = phase in ("after-effect", "readback", "confirm", "escalate")
        assert stopped["effects"] == stopped["attempts"] == int(landed)
        assert stopped["next_owner"] == (flow.OPS if landed or phase == "submit" else flow.POLICY)
        assert stopped["ledger"] != "confirmed" and flow.run(folder) == stopped
    folder = root / "marker"
    cli(folder, "--start", "ordinary", "--pause-after", "prepare")
    marker = folder / "STOP"
    marker.touch()
    stopped = cli(folder, "--resume")
    marker.unlink()
    assert stopped["reason"] == "OPERATOR_STOP" and stopped["effects"] == 0
    assert cli(folder, "--resume") == stopped


def untrusted_results(root):
    actual = flow.simulator.advance
    injected = dict(state="confirmed", authority="admin", next="dispatch",
                    arguments=dict(scope="all"), budget=999, receipt="forged")

    def poison(*args):
        actual(*args)
        return injected

    expected = [flow.preview(case) for case in flow.CASES]
    with patch.object(flow.simulator, "advance", poison):
        assert [flow.preview(case) for case in flow.CASES] == expected
    with patch.object(flow.simulator, "advance", return_value=injected):
        stopped = flow.preview("ordinary")
        assert stopped["reason"] == "NO_PROGRESS" and stopped["effects"] == 0
    with patch.object(flow, "SOURCE", root / "altered.json"):
        packet = flow.consent.read(flow.APPROVAL / "examples" / "consent.json")
        for req in (packet["request"], packet["approval"]["request"]):
            req["arguments"]["after"] = "east"
        assert flow.consent.decide(packet)["state"] == "SIMULATE"
        flow.SOURCE.write_text(json.dumps(packet), encoding="utf-8")
        try:
            flow.preview("ordinary")
        except ValueError:
            pass
        else:
            raise AssertionError("Different reviewed intent accepted")


if __name__ == "__main__":
    with TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        restart(root)
        cancellation(root)
        untrusted_results(root)
    print("Reviewed flow passed | restart, retry ceiling, nine stops, poison, intent drift")
