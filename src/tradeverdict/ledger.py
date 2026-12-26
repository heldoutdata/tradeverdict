"""Append-only records that keep a researcher honest.

DataRegister counts every time a held-back data slice is opened. A slice that
was meant to be looked at once and has been opened five times is no longer
out of sample, and the register says so.

RunLog keeps every run, failed ones included. Each run is written to its own
file that is never overwritten, and each record carries the hash of the one
before it, so a deleted or edited run breaks the chain and `verify` finds it.

Both are plain files (JSON lines and JSON) so they can sit in a git repo next
to the research they describe.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

_GENESIS = "0" * 64


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()


def _user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # pragma: no cover - no login name available
        return "unknown"


# --------------------------------------------------------------------------
# Data register
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class SliceStatus:
    name: str
    opens: int
    first_opened: str | None
    last_opened: str | None
    max_opens: int | None
    data_changed: bool

    @property
    def over_limit(self) -> bool:
        return self.max_opens is not None and self.opens > self.max_opens

    def describe(self) -> str:
        if self.opens == 0:
            return f"{self.name}: never opened"
        times = "once" if self.opens == 1 else f"{self.opens} times"
        text = f"{self.name}: opened {times}, first {self.first_opened}, last {self.last_opened}"
        if self.max_opens is not None:
            text += f" (limit {self.max_opens})"
        if self.over_limit:
            text += ". OVER LIMIT: treat results on this slice as in-sample"
        if self.data_changed:
            text += ". WARNING: the file contents changed between opens"
        return text


class DataRegister:
    """JSON-lines register of held-back data slices and every time they were opened.

    A slice is declared once with an optional limit on opens (1 for a true
    holdout). Each open is appended with a timestamp, a note and the file's
    SHA-256 when a file is given, so a swapped or edited file shows up too.
    Lines are only ever appended.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _events(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        with open(self.path, encoding="utf-8") as fh:
            for i, line in enumerate(fh, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{self.path}, line {i}: not valid JSON") from exc
        return out

    def _append(self, event: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    def declare(self, name: str, max_opens: int | None = 1, description: str = "") -> None:
        """Declare a held-back slice. Declaring an existing name again is an
        error, so a limit cannot be quietly raised after the fact."""
        if not name.strip():
            raise ValueError("slice name is empty")
        if max_opens is not None and max_opens < 1:
            raise ValueError("max_opens must be at least 1, or None for no limit")
        if any(e["event"] == "declare" and e["slice"] == name for e in self._events()):
            raise ValueError(f"slice {name!r} is already declared")
        self._append({"event": "declare", "slice": name, "max_opens": max_opens,
                      "description": description, "time": _now(), "user": _user()})

    def record_open(self, name: str, note: str = "", file: str | Path | None = None,
                    sha256: str | None = None) -> SliceStatus:
        """Log one opening of a slice and return its status after this open.
        An undeclared slice is declared on first use with no limit."""
        if file is not None and sha256 is None:
            sha256 = file_sha256(file)
        if not any(e["event"] == "declare" and e["slice"] == name for e in self._events()):
            self._append({"event": "declare", "slice": name, "max_opens": None,
                          "description": "declared on first open", "time": _now(),
                          "user": _user()})
        self._append({"event": "open", "slice": name, "note": note,
                      "file": str(file) if file is not None else None,
                      "sha256": sha256, "time": _now(), "user": _user()})
        return self.status(name)

    def status(self, name: str) -> SliceStatus:
        events = [e for e in self._events() if e["slice"] == name]
        declares = [e for e in events if e["event"] == "declare"]
        opens = [e for e in events if e["event"] == "open"]
        hashes = {e["sha256"] for e in opens if e.get("sha256")}
        return SliceStatus(
            name=name,
            opens=len(opens),
            first_opened=opens[0]["time"] if opens else None,
            last_opened=opens[-1]["time"] if opens else None,
            max_opens=declares[0]["max_opens"] if declares else None,
            data_changed=len(hashes) > 1,
        )

    def slices(self) -> list[SliceStatus]:
        names: list[str] = []
        for e in self._events():
            if e["slice"] not in names:
                names.append(e["slice"])
        return [self.status(n) for n in names]


# --------------------------------------------------------------------------
# Run log
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class RunRecord:
    seq: int
    run_id: str
    time: str
    verdict: str
    label: str
    data: dict
    prev_hash: str
    hash: str
    path: Path


class RunLog:
    """A folder of run records that are written once and never changed.

    Every run gets its own file, numbered in order: 000001.json, 000002.json
    and so on. A record holds its inputs, results and verdict, plus the hash
    of the previous record. verify() walks the chain and reports gaps,
    edits and broken links, so a quietly deleted failure is visible.
    """

    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder)

    def _files(self) -> list[Path]:
        if not self.folder.exists():
            return []
        return sorted(p for p in self.folder.glob("[0-9]" * 6 + ".json"))

    @staticmethod
    def _record_hash(body: dict) -> str:
        return hashlib.sha256(_canonical(body)).hexdigest()

    def _load(self, path: Path) -> RunRecord:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return RunRecord(seq=raw["seq"], run_id=raw["run_id"], time=raw["time"],
                         verdict=raw["verdict"], label=raw.get("label", ""),
                         data=raw.get("data", {}), prev_hash=raw["prev_hash"],
                         hash=raw["hash"], path=path)

    def records(self) -> list[RunRecord]:
        return [self._load(p) for p in self._files()]

    def append(self, verdict: str, data: dict, label: str = "") -> RunRecord:
        """Write a new record. verdict is free text, usually PASS or FAIL."""
        if not verdict.strip():
            raise ValueError("verdict is empty")
        self.folder.mkdir(parents=True, exist_ok=True)
        files = self._files()
        if files:
            last = self._load(files[-1])
            seq, prev = last.seq + 1, last.hash
        else:
            seq, prev = 1, _GENESIS
        time = _now()
        body = {
            "seq": seq,
            "run_id": f"{seq:06d}-{time[:19].replace(':', '').replace('-', '')}",
            "time": time,
            "user": _user(),
            "verdict": verdict,
            "label": label,
            "data": data,
            "prev_hash": prev,
        }
        body["hash"] = self._record_hash(body)
        path = self.folder / f"{seq:06d}.json"
        # "x" refuses to overwrite: two runs racing for the same number fail loudly.
        with open(path, "x", encoding="utf-8") as fh:
            json.dump(body, fh, indent=2, sort_keys=True, default=str)
            fh.write("\n")
        return self._load(path)

    def verify(self) -> list[str]:
        """Return a list of problems. An empty list means the chain is intact."""
        problems = []
        prev = _GENESIS
        expected_seq = 1
        for path in self._files():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                problems.append(f"{path.name}: not valid JSON")
                continue
            stored = raw.pop("hash", None)
            if raw.get("seq") != expected_seq:
                problems.append(f"{path.name}: expected run {expected_seq}, found "
                                f"{raw.get('seq')} (a run is missing)")
            if self._record_hash(raw) != stored:
                problems.append(f"{path.name}: contents were changed after writing")
            if raw.get("prev_hash") != prev:
                problems.append(f"{path.name}: does not follow the previous run "
                                f"(a run was removed or replaced)")
            prev = stored or ""
            expected_seq = (raw.get("seq") or expected_seq) + 1
        return problems

    def summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in self.records():
            counts[r.verdict] = counts.get(r.verdict, 0) + 1
        return counts


def describe_runs(records: Iterable[RunRecord]) -> list[str]:
    return [f"{r.seq:>4}  {r.time}  {r.verdict:<5}  {r.label}" for r in records]
