"""Exercise local SQLite interruption boundaries, competing recovery and legacy readback."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from motivegraph_ledger.delivery import Blocked, close, deliver
from motivegraph_ledger.provider import Provider


def example(name):
    return json.loads((ROOT / "examples" / (name + ".json")).read_bytes())


record = example("correction")["receipt"]


def recover(folder):
    try:
        return deliver(folder, record, resolution=example("resume"))["submitted"]
    except Blocked as exc:
        assert str(exc) == "CHANGED_RESOLUTION"
        return False


def rejected(fn, code):
    try:
        fn()
    except Blocked as exc:
        assert str(exc) == code
        return
    raise AssertionError(code)


with tempfile.TemporaryDirectory() as tmp:
    directory = Path(tmp)
    paused = directory / "paused"
    initial = deliver(paused, record, "after-prepare")
    assert initial["outcome"] == "PREPARED" and not initial["submitted"]
    assert deliver(paused, record)["outcome"] == "PREPARED"
    assert close(paused, record["at"])["state"] == "HOLD"
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(recover, [paused] * 4)) == 1
    assert deliver(paused, record)["outcome"] == "CONFIRMED"
    with closing(sqlite3.connect(paused / "delivery.sqlite")) as db:
        assert [s for s, in db.execute("SELECT state FROM trail ORDER BY seq")] == [
            "PREPARED", "DISPATCHED", "CONFIRMED"]
        assert db.execute("SELECT count(*) FROM resolution").fetchone()[0] == 1
        assert db.execute("SELECT answer FROM readback").fetchone()[0] == "present"

    stopped = directory / "uncertain"
    assert deliver(stopped, record, "after-dispatch")["outcome"] == "DISPATCHED"
    for _ in range(2):
        result = deliver(stopped, record)
        assert result["outcome"] == "UNKNOWN" and not result["submitted"]
    rejected(lambda: deliver(stopped, record, resolution=example("resume")), "CHANGED_RESOLUTION")
    result = deliver(stopped, record, resolution=example("fence"))
    assert result["outcome"] == "REFUSED" and result["local_effects"] == 0
    with closing(sqlite3.connect(stopped / "delivery.sqlite")) as db:
        unit, attempt, decision = db.execute("SELECT business_key,attempt,decision FROM delivery").fetchone()
    assert Provider(stopped).submit(unit, attempt, decision) is None  # a delayed worker cannot land
    assert deliver(stopped, record)["local_effects"] == 0

    for fault in ("after-submit", "lost", "unavailable", "partial"):
        folder = directory / fault
        first = deliver(folder, record, fault)
        assert first["submitted"] and first["local_effects"] == 1
        result = deliver(folder, record, resolution=example("fence") if fault == "lost" else None)
        assert result["outcome"] == "CONFIRMED" and not result["submitted"] and result["local_effects"] == 1
        assert deliver(folder, example("restored")["receipt"])["reverses"] == record["event"]

    legacy = directory / "legacy"
    deliver(legacy, record, "after-dispatch")
    with closing(sqlite3.connect(legacy / "delivery.sqlite")) as db:
        db.execute("UPDATE delivery SET state='STARTED'")
        db.commit()
    assert deliver(legacy, record)["outcome"] == "UNKNOWN"
    assert deliver(legacy, record, resolution=example("fence"))["outcome"] == "REFUSED"
    conflict = directory / "disputed"
    assert deliver(conflict, record, "conflict")["outcome"] == "DISPUTED"
    assert deliver(conflict, record)["outcome"] == "DISPUTED"
    rejected(lambda: deliver(conflict, dict(record, reason="changed")), "CONFLICTING_DUPLICATE")
    (conflict / "provider.sqlite").unlink()
    rejected(lambda: deliver(conflict, record), "MISSING_PROVIDER_STORE")
print("Passed one dispatch under contention, interrupted attempts, delayed workers, legacy readback and reversal.")
