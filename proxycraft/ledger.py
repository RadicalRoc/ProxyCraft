"""Copy-aware change tracking independent of card order and A4 positions."""

from collections import defaultdict, deque
from dataclasses import dataclass, fields, replace
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from proxycraft.catalog import face
from proxycraft.layout import custom_back, two_faces


def digest(obj):
    raw = json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@lru_cache(maxsize=2048)
def _file_id(path, size, mtime_ns, ctime_ns):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def file_id(path):
    if not path:
        return ""
    path = Path(path)
    try:
        s = path.stat()
        return _file_id(path, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    except OSError:
        return "missing:" + digest(str(path))


@dataclass(frozen=True)
class Stamp:
    name: str
    logical: str
    edition: str
    illustration: str
    modifications: str
    face: str

    @classmethod
    def from_json(cls, data):
        if not isinstance(data, dict) or set(data) != {f.name for f in fields(cls)}:
            raise ValueError("Invalid print record")
        if not all(isinstance(s, str) and len(s) < 1024 for s in data.values()):
            raise ValueError("Invalid print record")
        return cls(**data)


def logical(entry):
    c = entry.card or {}
    return (
        (
            c.get("oracle_id")
            or c.get("_printed_name")
            or c.get("name")
            or Path(entry.filename).stem
        )
        .strip()
        .casefold()
    )


def edition(c):
    return " ".join(
        str(c.get(k, "")) for k in ("set", "collector_number", "lang")
    ).strip()


def stamp(entry, options):
    c = entry.card or {}
    both = options.duplex and two_faces(entry)
    sides = (0, 1) if both else (entry.side,)
    pictures, edits = [], []
    for side in sides:
        version = face(c, side)
        art = entry.art if side == entry.side else entry.second_art
        pictures.append(
            file_id(art) or version.get("illustration_id") or c.get("id") or edition(c)
        )
        edits.append(
            [
                version.get("_type_adjust"),
                version.get("_crop"),
                {
                    k: version.get(k)
                    for k in (
                        "name",
                        "printed_name",
                        "mana_cost",
                        "oracle_text",
                        "printed_text",
                        "type_line",
                        "printed_type_line",
                        "flavor_text",
                        "power",
                        "toughness",
                    )
                }
                if version.get("_custom_text")
                else None,
            ]
        )
    if not c or (entry.direct and options.mode != "force"):
        pictures.append(file_id(entry.path))
    changed = digest(
        [
            edits,
            options.modern,
            options.hide_flavor,
            file_id(custom_back(entry, options)),
        ]
    )
    return Stamp(
        c.get("_printed_name") or c.get("name") or Path(entry.filename).stem,
        logical(entry),
        edition(c),
        digest(pictures),
        changed,
        "both" if both else str(entry.side),
    )


@dataclass(frozen=True)
class Changes:
    same: tuple
    new: tuple
    changed: tuple  # (new index, previous index)
    removed: tuple  # previous indices
    links: dict  # new -> previous

    @property
    def due(self):
        return sorted([*self.new, *(i for i, _ in self.changed)])


def compare(previous, current):
    """Match exact prints globally before pairing changes, including repeated basics."""
    exact = defaultdict(deque)
    for i, item in enumerate(previous):
        exact[item].append(i)
    links = {}
    for i, item in enumerate(current):
        if exact[item]:
            links[i] = exact[item].popleft()
    same = tuple(links)
    used = set(links.values())
    grouped = defaultdict(deque)
    for i, item in enumerate(previous):
        if i not in used:
            grouped[item.logical].append(i)
    added, changed = [], []
    for i, item in enumerate(current):
        if i in links:
            continue
        if grouped[item.logical]:
            before = grouped[item.logical].popleft()
            links[i] = before
            changed.append((i, before))
            used.add(before)
        else:
            added.append(i)
    return Changes(
        same,
        tuple(added),
        tuple(changed),
        tuple(i for i in range(len(previous)) if i not in used),
        links,
    )


def mark(previous, current, selected, done=True):
    """Record only confirmed copies. Repeating a confirmation never adds phantom copies."""
    delta = compare(previous, current)
    selected = set(selected)
    if not selected.issubset(range(len(current))):
        raise ValueError("Invalid print selection")
    if done and selected == set(range(len(current))):
        return tuple(current)
    remove = {
        delta.links[i]
        for i in selected
        if i in delta.links and (done or i in delta.same)
    }
    remaining = [s for index, s in enumerate(previous) if index not in remove]
    if done:
        remaining.extend(current[i] for i in sorted(selected))
    return tuple(remaining)


def merge_refresh(old, incoming, options, *, keep_choices=True):
    """Keep local edits for the same print and explicit user locks on refresh.

    Name-only lists are proposals. Do not lose an approved printing on an
    account refresh simply because the service's default print has changed.
    """
    lookup, groups = defaultdict(deque), defaultdict(deque)
    for i, row in enumerate(old):
        if not row.card:
            continue
        key = logical(row)
        lookup[key, edition(row.card), row.side].append(i)
        groups[key].append(i)
    matches = {}
    for i, new in enumerate(incoming):
        if new.card:
            possible = lookup[logical(new), edition(new.card), new.side]
            if possible:
                matches[i] = possible.popleft()
    exact = set(matches)
    used = set(matches.values())
    result = []
    for i, new in enumerate(incoming):
        if i not in matches and new.card:
            group = groups[logical(new)]
            while group and group[0] in used:
                group.popleft()
            if group:
                matches[i] = group.popleft()
        if i not in matches:
            result.append(new)
            continue
        before = old[matches[i]]
        retain = before.locked or before.second_locked or "nach Name" in new.reason
        if keep_choices and (i in exact or retain):
            if (
                retain
                or before.card.get("_custom_text")
                or before.card.get("_type_adjust")
                or any(
                    side.get("_custom_text")
                    or side.get("_type_adjust")
                    or side.get("_crop")
                    for side in before.card.get("card_faces", [])
                )
                or before.card.get("_crop")
            ):
                result.append(before)
            else:
                result.append(
                    replace(before, card=new.card, direct=False, path=new.path)
                )
        else:
            result.append(replace(new, slot=before.slot, back=before.back))
    delta = compare(
        [stamp(r, options) for r in old], [stamp(r, options) for r in result]
    )
    return result, delta


class History:
    def __init__(self, limit=60):
        self.past = deque(maxlen=limit)
        self.future = deque(maxlen=limit)

    def push(self, state):
        if not self.past or state != self.past[-1]:
            self.past.append(state)
        self.future.clear()

    def step(self, current, redo=False):
        source, other = (self.future, self.past) if redo else (self.past, self.future)
        if not source:
            return None
        other.append(current)
        return source.pop()
