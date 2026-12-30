"""Portable project archives. Do not follow file paths, extract members by name or run macros."""

from dataclasses import asdict, dataclass, fields, replace
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

from proxycraft.batch import Entry, IMAGES, FORMATS, Options
from proxycraft.catalog import HOME
from proxycraft.decks import deck_endpoint
from proxycraft.ledger import Stamp, digest, file_id
from proxycraft.layout import MAX_POSITION
from proxycraft.media import Calibration, read_json, write_json

FORMAT = "ProxyCraft"
SCHEMA = 1
MAX_ROWS = 4000
MAX_FILES = 16002
MAX_JSON = 100_000_000
MAX_ASSET = 300_000_000
MAX_TOTAL = 12_000_000_000
# Folder choices and executable paths are machine-local. No project controls these.
LOCAL_ONLY = {"templates", "back", "profile", "color_transform", "calibration"}
FILES = {"art": IMAGES, "second_art": IMAGES, "back": IMAGES | {".pdf"}}
PROFILES = {".icc", ".icm"}


@dataclass(frozen=True)
class Project:
    rows: tuple
    options: Options
    printed: tuple = ()
    exported: tuple = ()
    link: str = ""
    medium: str = ""
    pending: tuple = ()
    name: str = ""

    def subset(self, indices, *, compact=False):
        """A reprint keeps explicit positions unless the caller requests a compact layout."""
        return tuple(
            replace(self.rows[i], slot=None) if compact else self.rows[i]
            for i in indices
        )


def canonical_link(value):
    if not value:
        return ""
    service, endpoint = deck_endpoint(value)
    uid = endpoint.rstrip("/").rsplit("/", 1)[-1]
    return "https://" + service.lower() + ".com/decks/" + uid


def settings(options):
    return {
        f.name: getattr(options, f.name)
        for f in fields(options)
        if f.name not in LOCAL_ONLY
    }


def check_options(data):
    defaults = settings(Options())
    if not isinstance(data, dict) or set(data) - defaults.keys():
        raise ValueError("Invalid project settings")
    values = {**defaults, **data}
    for key, default in defaults.items():
        valid = (int, float) if key == "gap" else (type(default),)
        if type(values[key]) not in valid:
            raise ValueError(f"Invalid project option · {key}")
    for key, allowed in {
        "mode": ("ready", "auto", "render", "force"),
        "upscale": ("off", "auto", "2x", "4x"),
        "lang": ("en", "de"),
        "preset": ("custom", "preview", "print", "maximum"),
    }.items():
        if values[key] not in allowed:
            raise ValueError(f"Invalid project option · {key}")
    if not 0 <= values["gap"] <= 4 or not 300 <= values["dpi"] <= 2400:
        raise ValueError("Invalid size")
    return values


def _validate(data):
    if (
        not isinstance(data, dict)
        or data.get("format") != FORMAT
        or data.get("version") != SCHEMA
    ):
        raise ValueError("Unknown ProxyCraft project version")
    check_options(data["settings"])
    Calibration(**data["tuning"])
    for key in ("link", "medium", "name"):
        if not isinstance(data[key], str) or len(data[key]) > 500:
            raise ValueError("Invalid project header")
    canonical_link(data["link"])
    rows = data["rows"]
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError("Invalid project size")
    for record in rows:
        if not isinstance(record, dict):
            raise ValueError("Invalid entry")
        side, slot = record["side"], record["slot"]
        if type(side) is not int or side not in (0, 1):
            raise ValueError("Invalid side")
        if slot is not None and (
            type(slot) is not int or not 0 <= slot <= MAX_POSITION
        ):
            raise ValueError("Invalid placement")
        for flag in ("direct", "locked", "second_locked"):
            if type(record[flag]) is not bool:
                raise ValueError("Invalid flags")
        reason = record["reason"]
        label = record["label"]
        if (
            not isinstance(label, str)
            or not 1 <= len(label) <= 255
            or re.search(r"[\\/\x00-\x1f]", label)
        ):
            raise ValueError("Invalid source label")
        if not isinstance(reason, str) or len(reason) > 4000:
            raise ValueError("Invalid reason")
        card = record["card"]
        if card is not None:
            if not isinstance(card, dict) or not isinstance(card.get("name"), str):
                raise ValueError("Invalid card")
            if side and len(card.get("card_faces", [])) != 2:
                raise ValueError("Missing card back")
            if any(not isinstance(f, dict) for f in card.get("card_faces", [])):
                raise ValueError("Invalid card face")
            for c in [card, *card.get("card_faces", [])]:
                if c.get("set") and not re.fullmatch(r"[a-zA-Z0-9]{2,8}", c["set"]):
                    raise ValueError("Invalid set")
        if record.get("source") is None and (
            record["direct"]
            or (card is None and not reason.startswith("Ausgabe wählen"))
        ):
            raise ValueError("Missing local source")
    for key in ("printed", "exported"):
        if not isinstance(data[key], list) or len(data[key]) > MAX_ROWS * 4:
            raise ValueError("Invalid print history")
        for item in data[key]:
            Stamp.from_json(item)
    pending = data["pending"]
    if (
        not isinstance(pending, list)
        or len(pending) > len(rows)
        or any(type(i) is not int or not 0 <= i < len(rows) for i in pending)
    ):
        raise ValueError("Invalid recovery positions")


def save(path, project):
    """Deduplicate assets by content and replace the old project only after validation."""
    path = Path(path)
    if path.suffix.lower() != ".proxycraft":
        raise ValueError("Use the .proxycraft extension")
    blobs = {}

    def add(source, allowed):
        if not source:
            return None
        source = Path(source)
        suffix = source.suffix.lower()
        if (
            suffix not in allowed
            or not source.is_file()
            or source.stat().st_size > MAX_ASSET
        ):
            raise ValueError(f"Missing, unsupported or oversized file · {source.name}")
        key = "data/" + file_id(source) + suffix
        if key.startswith("data/missing:"):
            raise FileNotFoundError(source.name)
        blobs[key] = source
        return key

    records = []
    for row in project.rows:
        source = None
        if row.direct or (not row.card and not row.reason.startswith("Ausgabe wählen")):
            source = add(row.path, FORMATS)
        records.append(
            dict(
                source=source,
                label=row.filename[:255],
                card=row.card,
                side=row.side,
                reason=row.reason,
                direct=row.direct,
                slot=row.slot,
                locked=row.locked,
                second_locked=row.second_locked,
                **{
                    name: add(getattr(row, name), formats)
                    for name, formats in FILES.items()
                },
            )
        )
    opt = project.options
    data = dict(
        format=FORMAT,
        version=SCHEMA,
        name=project.name,
        rows=records,
        link=canonical_link(project.link),
        medium=project.medium,
        printed=[asdict(item) for item in project.printed],
        exported=[asdict(item) for item in project.exported],
        pending=list(project.pending),
        settings=settings(opt),
        back=add(opt.back, FILES["back"]),
        profile=add(opt.profile, PROFILES),
        tuning=asdict(opt.calibration or Calibration()),
    )
    _validate(data)
    raw = json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")
    if (
        len(raw) > MAX_JSON
        or len(blobs) > MAX_FILES
        or sum(item.stat().st_size for item in blobs.values()) + len(raw) > MAX_TOTAL
    ):
        raise ValueError("Project too large")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        with ZipFile(temp, "w", allowZip64=True) as z:
            z.writestr("project.json", raw, compress_type=ZIP_DEFLATED, compresslevel=3)
            for key, src in blobs.items():
                with (
                    src.open("rb") as stream,
                    z.open(key, "w", force_zip64=True) as out,
                ):
                    checksum = hashlib.sha256()
                    while block := stream.read(1024 * 1024):
                        checksum.update(block)
                        out.write(block)
                if key[5:69] != checksum.hexdigest():
                    raise ValueError(f"File changed while saving · {src.name}")
        with ZipFile(temp) as z:
            if z.read("project.json") != raw or len(z.infolist()) != len(blobs) + 1:
                raise ValueError("Project integrity check failed")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return path


def load(path, root=None):
    """Load only typed references. User-controlled entry names never become extraction paths."""
    try:
        return _load(Path(path), Path(root) if root else HOME / "projects")
    except (
        BadZipFile,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        RecursionError,
        OverflowError,
        RuntimeError,
    ) as exc:
        raise ValueError("Invalid ProxyCraft project") from exc


def _load(path, root):
    root.mkdir(exist_ok=True, parents=True)
    with ZipFile(path) as archive, TemporaryDirectory(dir=root) as temp:
        info = archive.infolist()
        names = {m.filename for m in info}
        if (
            len(info) > MAX_FILES + 1
            or len(names) != len(info)
            or sum(m.file_size for m in info) > MAX_TOTAL
            or archive.getinfo("project.json").file_size > MAX_JSON
        ):
            raise ValueError("Invalid project size")
        for entry in info:
            if entry.filename != "project.json" and (
                entry.file_size > MAX_ASSET
                or not re.fullmatch(r"data/[a-f0-9]{64}\.[a-z0-9]{2,8}", entry.filename)
            ):
                raise ValueError("Invalid project asset")
            if (
                entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                or entry.flag_bits & 1
            ):
                raise ValueError("Unsupported project compression")
        with archive.open("project.json") as stream:
            raw = stream.read(MAX_JSON + 1)
        if len(raw) > MAX_JSON:
            raise ValueError("Project metadata too large")
        data = json.loads(raw, parse_constant=lambda _: None)
        _validate(data)
        found = {"project.json"}
        files = root / "assets"
        files.mkdir(exist_ok=True)

        def materialize(key, allowed):
            if key is None:
                return None
            if key not in names or Path(key).suffix not in allowed:
                raise ValueError("Missing or invalid project file")
            target = files / key[5:]
            if key in found:
                return target
            with archive.open(key) as src, (Path(temp) / "blob").open("wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)
            expected = key[5:69]
            with (Path(temp) / "blob").open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError("Damaged project asset")
            if file_id(target) != expected:
                os.replace(Path(temp) / "blob", target)
            found.add(key)
            return target

        rows = []
        bundle = root / "cards" / digest(data["rows"])[:24]
        for i, record in enumerate(data["rows"], 1):
            source = materialize(record["source"], FORMATS)
            if source is None:
                label = re.sub(
                    r'[<>:"/\\|?*\x00-\x1f]',
                    "_",
                    (record["card"] or {}).get("name", Path(record["label"]).stem),
                )[:75].strip(". ")
                label = re.sub(r"^\d{4} - ", "", label)
                source = bundle / f"{i:04} - {label}.json"
                card = dict(
                    record["card"] or {"name": label},
                    _proxycraft_side=record["side"],
                    _proxycraft_source=record["reason"],
                )
                if not source.exists() or read_json(source, None) != card:
                    write_json(source, card)
            rows.append(
                Entry(
                    source,
                    record["card"],
                    side=record["side"],
                    reason=record["reason"],
                    direct=record["direct"],
                    slot=record["slot"],
                    locked=record["locked"],
                    second_locked=record["second_locked"],
                    label=record["label"] if record["source"] is not None else "",
                    **{k: materialize(record[k], v) for k, v in FILES.items()},
                )
            )
        options = Options(
            **check_options(data["settings"]),
            profile=materialize(data["profile"], PROFILES),
            back=materialize(data["back"], FILES["back"]),
            calibration=Calibration(**data["tuning"]),
        )
        if found != names:
            raise ValueError("Unexpected project content")
    return Project(
        tuple(rows),
        options,
        tuple(Stamp.from_json(item) for item in data["printed"]),
        tuple(Stamp.from_json(item) for item in data["exported"]),
        canonical_link(data["link"]),
        data["medium"],
        tuple(data["pending"]),
        data["name"],
    )


def remember(path, templates=None, target=None, root=HOME):
    """Never adopt an arbitrary source directory from someone else's project."""
    data = read_json(root / "recent.json", [])
    path = str(Path(path).resolve())
    items = [
        item for item in data if isinstance(item, dict) and item.get("file") != path
    ]
    write_json(
        root / "recent.json",
        [
            {
                "file": path,
                "templates": str(templates or ""),
                "target": str(target or ""),
            },
            *items[:9],
        ],
    )


def recent(root=HOME):
    return [
        item
        for item in read_json(root / "recent.json", [])
        if isinstance(item, dict)
        and isinstance(item.get("file"), str)
        and Path(item["file"]).is_file()
    ]
