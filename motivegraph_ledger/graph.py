"""Authoritative, time-indexed facets of a commercial graph.

All API calls in this package are trusted, in-process calls. An input cursor is
a 1-based position in a workspace-local, gap-detectable source partition.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import re


# Subject kind, target kind and source of record. Separate sources can report
# different facets. A source move requires a new graph contract.
TYPES = {
    "represents": ("person", "company", "directory"),
    "operates": ("site", "company", "directory"),
    "eligible": ("site", "flag", "quality"),
    "assessed": ("site", "claim", "quality"),
    "permission": ("person", "flag", "rights"),
    "route": ("person", "inbox", "directory"),
    "approved": ("claim", "flag", "quality"),
    "template": ("claim", "copy", "content"),
    "calendar": ("site", "window", "planner"),
    "edition": ("book", "release", "planner"),
    "open": ("channel", "flag", "rights"),
    "owns": ("book", "company", "directory"),
    "signal": ("site", "signal", "telemetry"),
    "healthy": ("device", "flag", "telemetry"),
    "outcome": ("site", "result", "operations"),
    "wants": ("company", "goal", "buyer"),
    "witness": ("goal", "claim", "buyer"),
    "qualification": ("book", "flag", "quality"),
    "review": ("book", "release", "rights"),
    "answer": ("book", "observation", "planner"),
    "payload": ("book", "digest", "planner"),
    "grant": ("book", "grant", "rights"),
}
STREAMS = frozenset(v[2] for v in TYPES.values())
CONTRACT = "mg.ledger/1"


class Blocked(ValueError):
    """A stable code a caller can route without parsing an exception message."""


def check(ok, code):
    if not ok:
        raise Blocked(code)


def name(s):
    check(type(s) is str and re.fullmatch(r"[a-z][a-z0-9_-]{0,55}", s), "IDENTIFIER")
    return s


def integer(n, lo=0, hi=2_000_000_000):
    check(type(n) is int and lo <= n <= hi, "INTEGER")
    return n


def node(x, expected):
    check(type(x) is str and x.startswith(expected + ":"), "NODE")
    if expected == "digest":
        check(re.fullmatch(r"digest:[0-9a-f]{64}", x), "DIGEST")
        return x
    name(x[len(expected) + 1:])
    if expected == "flag":
        check(x in {"flag:on", "flag:off"}, "FLAG")
    return x


def dump(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def digest(x):
    return sha256(dump(x).encode("ascii")).hexdigest()


@dataclass(frozen=True, order=True)
class Key:
    subject: str
    relation: str

    def __post_init__(self):
        check(self.relation in TYPES, "RELATION")
        node(self.subject, TYPES[self.relation][0])

    @property
    def stream(self):
        return TYPES[self.relation][2]

    @property
    def label(self):
        return self.subject + "/" + self.relation


@dataclass(frozen=True, order=True)
class Fact:
    subject: str
    relation: str
    target: str

    def __post_init__(self):
        Key(self.subject, self.relation)
        node(self.target, TYPES[self.relation][1])

    @property
    def key(self):
        return Key(self.subject, self.relation)


@dataclass(frozen=True)
class Event:
    stream: str
    cursor: int
    valid: int
    until: int
    fact: Fact

    def __post_init__(self):
        check(type(self.fact) is Fact and self.fact.key.stream == self.stream, "SOURCE")
        integer(self.cursor, 1)
        integer(self.valid)
        integer(self.until, self.valid + 1)


@dataclass(frozen=True)
class Reading:
    status: str
    target: str | None
    cursor: int | None
    until: int | None


class Projection:
    """Partial materialization at (known journal position, effective time).

    A later effective observation supersedes earlier observations even after
    expiry. No implicit resurrection. Corrections at equal time use source order.
    """
    def __init__(self, rows, effective, known):
        self.effective, self.known = integer(effective), integer(known)
        self._events = {}
        self._sources = {}
        for row in rows:
            if row["position"] > known:
                continue
            stream, cursor = row["stream"], row["cursor"]
            self._sources.setdefault(stream, set()).add(cursor)
            if row["valid"] > effective:
                continue
            key = Key(row["subject"], row["relation"])
            old = self._events.get(key)
            if old is None or (row["valid"], cursor) > (old["valid"], old["cursor"]):
                self._events[key] = row
        self.gaps = {s for s, seen in self._sources.items() if len(seen) != max(seen)}

    def read(self, key):
        if key.stream in self.gaps:
            return Reading("GAP", None, None, None)
        event = self._events.get(key)
        if event is None:
            return Reading("MISSING", None, None, None)
        if self.effective >= event["until"]:
            return Reading("EXPIRED", None, event["cursor"], event["until"])
        return Reading("KNOWN", event["target"], event["cursor"], event["until"])

    def trace(self, keys):
        return {k.label: asdict(self.read(k)) for k in sorted(set(keys))}

    def impacts(self, before, subscriptions):
        """Compare declared dependency sets, including absent edges and alternatives."""
        return {actor: changed for actor, keys in sorted(subscriptions.items())
                if (changed := [k.label for k in sorted(set(keys)) if before.read(k) != self.read(k)])}
