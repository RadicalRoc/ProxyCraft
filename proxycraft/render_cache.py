"""Reuse the actual base image and type overlay. A PNG alone loses editable PDF text."""

import json
import os
import re
import shutil
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from proxycraft.catalog import HOME, RENDER_FONTS, SETTINGS, face, font_path, locate
from proxycraft.ledger import digest, file_id
from proxycraft.quality import LIBRARY, identity

# Bump this identity only for changes that affect the rendered layers. A new
# desktop interface should not invalidate the 1.0 print and proof cache.
RENDER_VERSION = "1.0.0"
CACHE = HOME / "renders"
MAX_BYTES = 6 * 1024**3
_LOCK = threading.RLock()
_FLICKER = {
    "prices",
    "purchase_uris",
    "related_uris",
    "edhrec_rank",
    "penny_rank",
    "legalities",
    "rulings_uri",
    "scryfall_uri",
    "all_parts",
    "_proxycraft_source",
}
_KEEP = (
    "Bildquelle",
    "Skalierung",
    "Feinschärfung",
    "Schriftmaße",
    "Schrift",
    "Rasterebenen",
    "Umbruch",
    "Wortlaut",
    "Sonderrahmen",
    "Schriftkorrektur",
)


def _version(path):
    if not path:
        return None
    path = Path(path)
    try:
        s = path.stat()
        return [str(path), s.st_size, s.st_mtime_ns]
    except OSError:
        return None


def render_key(card, side, art, options):
    """Exclude imposition, PDF compression and post-render colour corrections."""
    from proxycraft.engine import CLI

    c = face(card, side)
    template = locate(c, options.templates)
    if not template and options.standard_frames:
        template = locate(c, options.templates, standard=True)
    inputs = [_version(template), _version(CLI)]
    # A portable build can load the same fonts from Windows that the source
    # build finds in its checkout. Invalidate only when their contents change.
    inputs.extend((name, file_id(font_path(name))) for name in RENDER_FONTS)
    if options.upscale != "off":
        folder = Path(SETTINGS.get("upscayl", "upscayl/resources"))
        inputs.append(_version(folder / "bin/upscayl-bin.exe"))
    if ident := identity(c):
        code, number = ident
        if not art:
            base = code + "-" + number + ("-back" if side else "")
            inputs.extend(_version(p) for p in sorted(LIBRARY.glob(base + ".*")))
        if SETTINGS.get("mtgjson"):
            inputs.append(
                _version(Path(SETTINGS["mtgjson"]) / (code.upper() + ".json"))
            )
        if SETTINGS.get("symbols"):
            inputs.extend(
                _version(p)
                for p in sorted(
                    (Path(SETTINGS["symbols"]) / code.upper()).glob("*.svg")
                )
            )
    raw = {k: v for k, v in card.items() if k not in _FLICKER}
    return digest(
        [
            RENDER_VERSION,
            raw,
            side,
            file_id(art),
            inputs,
            options.dpi,
            options.bleed,
            options.layered,
            options.upscale,
            options.sharpen,
            options.online,
            options.standard_frames,
            options.hide_flavor,
            options.modern,
            file_id(options.profile),
        ]
    )


def _cached(root):
    if not root.is_dir():
        return []
    return [
        p
        for p in root.iterdir()
        if re.fullmatch("[a-f0-9]{64}", p.name)
        and not p.is_symlink()
        and not getattr(p, "is_junction", lambda: False)()
        and p.is_dir()
    ]


def usage(root=None):
    total = 0
    with _LOCK:
        dirs = _cached(root or CACHE)
        for directory in dirs:
            for name in ("metadata.json", "base.png", "text.pdf"):
                try:
                    total += (directory / name).stat().st_size
                except OSError:
                    pass
    return len(dirs), total


def _discard(path):
    # Only ever remove the three exact files managed here, never a referenced output file.
    for name in ("metadata.json", "base.png", "text.pdf"):
        (path / name).unlink(missing_ok=True)
    path.rmdir()


def trim(limit=MAX_BYTES, root=None):
    used = 0
    with _LOCK:
        for directory in sorted(
            _cached(root or CACHE), key=lambda p: p.stat().st_mtime_ns, reverse=True
        ):
            try:
                entry_size = sum(f.stat().st_size for f in directory.iterdir())
                if used + entry_size > limit:
                    _discard(directory)
                else:
                    used += entry_size
            except OSError:
                continue


def _targets(png, layered):
    return [png, png.with_suffix(".pcraft")] if layered else [png]


def store(key, png, layered, parts, record, root=None):
    root = root or CACHE
    if "unvollständig" in record.get("Bildquelle", "") or not all(
        p.is_file() for p in parts
    ):
        return
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root) as work:
        source = Path(work) / "complete"
        source.mkdir()
        target = root / key
        metadata = {k: record[k] for k in _KEEP if k in record}
        for path, name in zip(parts, ["base.png", "text.pdf"]):
            shutil.copyfile(path, source / name)
        expected = [file_id(p) for p in [*_targets(png, layered), *parts]]
        data = {
            "key": key,
            "output": str(png.resolve()),
            "checksums": expected,
            "fields": metadata,
            "created": time.time(),
        }
        (source / "metadata.json").write_text(json.dumps(data), "utf-8")
        with _LOCK:
            if target.is_dir():
                _discard(target)
            source.rename(target)
    trim(root=root)


def preview(key, root=None):
    """Return a verified previous output for proofing, without making another copy."""
    folder = (root or CACHE) / key
    with _LOCK:
        try:
            data = json.loads((folder / "metadata.json").read_text("utf-8"))
            src = Path(data["output"])
            if (
                data["key"] != key
                or src.suffix.lower() != ".png"
                or not src.is_file()
                or file_id(src) != data["checksums"][0]
            ):
                return None
            os.utime(folder, None)
            return src
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            return None


def reuse(key, png, layered, parts, record, root=None):
    root = root or CACHE
    folder = root / key
    with _LOCK:
        if not folder.is_dir():
            return False
        made = []
        try:
            data = json.loads((folder / "metadata.json").read_text("utf-8"))
            src = Path(data["output"])
            if data["key"] != key or src.suffix.lower() != ".png":
                return False
            sources = [
                *_targets(src, layered),
                folder / "base.png",
                folder / "text.pdf",
            ]
            targets = [*_targets(png, layered), *parts]
            if any(path.exists() for path in targets):
                return False
            if not all(path.is_file() for path in sources) or data["checksums"] != [
                file_id(p) for p in sources
            ]:
                return False
            for source, target in zip(sources, targets):
                with source.open("rb") as stream, target.open("xb") as dest:
                    made.append(target)
                    shutil.copyfileobj(stream, dest, length=1024**2)
            record.update({k: data["fields"][k] for k in _KEEP if k in data["fields"]})
            record["Cache"] = "ProxyCraft"
            os.utime(folder, None)
            return True
        except (OSError, KeyError, TypeError, ValueError):
            for path in made:
                path.unlink(missing_ok=True)
            return False
