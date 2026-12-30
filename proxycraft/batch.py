"""Sequential folder jobs for the desktop. No GUI or printer access."""

import json
import re
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from zipfile import is_zipfile

from PIL import Image, ImageOps

from proxycraft.catalog import (
    face,
    locate,
    printing,
    resolve,
    token_filename,
    match_token,
    search,
)
from proxycraft.engine import render, session, special_layout, validate
from proxycraft.sheets import SheetWriter, geometry, SLOTS, DUPLEX_GAP, reverse_slot
from proxycraft import render_cache
from proxycraft.layout import custom_back, placements, reposition, two_faces
from proxycraft.style import apply_style
from proxycraft.i18n import current, t, tr
from proxycraft.english import read_record, report_key

IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"}
FORMATS = IMAGES | {".pdf", ".pcraft", ".json"}
OUTPUT = re.compile(r"Proxy(?:shop|Craft)-\d{8}-\d{6}(?:-\d+)?$", re.I)
EXPORTED = re.compile(
    r"([a-z0-9]{2,8}) ([\w★+-]+) (en|de) (.+) - \d{3,4}ppi(?: \(\d+\))?$", re.I
)


@dataclass(frozen=True)
class Options:
    mode: str = "force"
    recursive: bool = False
    gap: float = 0
    vinyl: bool = True
    split: bool = False
    dpi: int = 2400
    lang: str = "en"
    upscale: str = "auto"
    layered: bool = False
    templates: Path | None = None
    bleed: bool = False
    keep_unmatched: bool = False
    duplex: bool = True
    online: bool = True
    sharpen: bool = True
    profile: Path | None = None
    color_transform: object = None
    standard_frames: bool = False
    cache: bool = False
    preset: str = "custom"
    modern: bool = False
    hide_flavor: bool = False
    back: Path | None = None
    calibration: object = None


@dataclass
class Result:
    folder: Path
    records: list
    pdfs: list
    stopped: bool = False

    @property
    def count(self):
        return sum("Platz" in r for r in self.records)


def scan(folder, recursive=False, rerender=False):
    """Use a stable snapshot. Ignore generated job folders and project companions."""
    folder = Path(folder)
    if not folder.is_dir():
        raise NotADirectoryError(str(folder))

    def walk(directory):
        for p in directory.iterdir():
            if (
                p.name.startswith(".")
                or p.is_symlink()
                or getattr(p, "is_junction", lambda: False)()
            ):
                continue
            if p.is_dir():
                if recursive and not OUTPUT.fullmatch(p.name):
                    yield from walk(p)
            elif p.suffix.lower() in FORMATS and p.is_file():
                yield p

    def key(p):
        return [
            int(s) if s.isdecimal() else s
            for s in re.split(r"(\d+)", str(p.relative_to(folder)).casefold())
        ], str(p)

    paths = sorted(walk(folder), key=key)
    pairs = {}
    for p in paths:
        if p.suffix.lower() in {".pcraft", ".png", ".pdf"}:
            pairs.setdefault(p.with_suffix(""), {})[p.suffix.lower()] = p
    ignore = set()
    for pair in pairs.values():
        if len(pair) < 2:
            continue
        # A newly edited sibling wins. Prefer the PDF for simultaneous exports.
        newest = max(p.stat().st_mtime for p in pair.values())
        if rerender and ".png" in pair:
            chosen = pair[".png"]
        else:
            candidates = [
                pair[s]
                for s in (".pdf", ".pcraft", ".png")
                if s in pair and newest - pair[s].stat().st_mtime <= 2
            ]
            chosen = candidates[0]
            if (
                chosen.suffix.lower() == ".pcraft"
                and len(candidates) > 1
                and not is_zipfile(chosen)
            ):
                chosen = candidates[1]
        ignore.update(p for p in pair.values() if p != chosen)
    return [p for p in paths if p not in ignore]


class Stopped(Exception):
    pass


def destination(target):
    base = "ProxyCraft-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    for n in range(10000):
        dest = Path(target) / (base if not n else f"{base}-{n}")
        try:
            dest.mkdir(parents=True)
            return dest
        except FileExistsError:
            continue
    raise FileExistsError(str(target))


def export_ready(p, index, out, progress, record, parts):
    ext = p.suffix.lower()
    if ext == ".pdf":
        record["Verfahren"] = "Einzel-PDF · unveränderte Farben"
        return p
    if ext == ".pcraft":
        progress("PhotoCraft-Projekt exportieren …")
        target = out / f"{index:04} - {p.stem[:84]}.png"
        from proxycraft.pdf import capture

        with TemporaryDirectory(dir=out) as folder:
            dest = Path(folder)
            with session(p, p, dest) as rpc:
                rpc("doc.open", path=str(p.resolve()))
                rpc("doc.save", path=str(dest / target.name))
                bg, data = capture(rpc, dest, None, progress)
            bg.rename(parts[0])
            parts[1].write_bytes(data)
            (dest / target.name).rename(target)
        record["Verfahren"] = "Projekt exportiert"
        return target
    record["Verfahren"] = "Fertige Karte"
    return p


@dataclass(frozen=True)
class Entry:
    path: Path
    card: dict | None = None
    side: int = 0
    art: Path | None = None
    reason: str = "Fertige Karte"
    direct: bool = False
    # A slot is relative to the single-sided or the duplex run, starting at 0.
    slot: int | None = None
    back: Path | None = None
    second_art: Path | None = None
    locked: bool = False
    second_locked: bool = False
    label: str = ""

    @property
    def filename(self):
        """Display name only. File access always goes through path."""
        return self.label or self.path.name


def modal(entry):
    return two_faces(entry)


def paired_face(entry, side):
    if entry.side == side:
        return entry
    return replace(
        entry,
        side=side,
        art=entry.second_art,
        second_art=entry.art,
        locked=entry.second_locked,
        second_locked=entry.locked,
        direct=False,
    )


def restore_choices(logfile, paths, cancel, opt=None):
    """Match only this folder's files. Never open a source path supplied by a log."""
    from proxycraft.catalog import HOME

    indexes = defaultdict(deque)
    for index, path in enumerate(paths):
        indexes[path].append(index)
    wanted = {}
    recheck = False
    direct = set()
    restored = {}
    failed = []
    for line in Path(logfile).read_text("utf-8-sig").splitlines():
        row = read_record(line)
        if "Datei" not in row:
            continue
        p = Path(row["Datei"])
        if not indexes.get(p) or p.suffix.lower() not in FORMATS:
            continue
        index = indexes[p].popleft()
        parts = row.get("Ausgabe", "").split(" ", 3)
        if len(parts) == 4 and "Platz" in row:
            wanted[index] = (tuple(parts[:3]), parts[3])
            if row.get("Direkt") == "ja" and not (opt and opt.mode == "force"):
                direct.add(index)
        elif "Prüfen" in row or row.get("Verfahren") in (
            "Fertige Karte",
            "Original beibehalten",
        ):
            if opt and opt.mode == "force":
                recheck = True
                continue
            try:
                options = (
                    replace(opt, mode="auto")
                    if opt and opt.duplex and opt.mode != "ready"
                    else Options(mode="ready")
                )
                restored[index] = plan(p, options)
            except (OSError, ValueError):
                failed.append(p.name)
    if not wanted and not restored and not recheck:
        raise ValueError(
            "Keine passenden Eingabedateien. Zuerst den ursprünglichen Kartenordner wählen."
        )
    keys = {data[0] for data in wanted.values()}
    cached = {}
    for file in (HOME / "cache").glob("*.json"):
        if cancel.is_set():
            raise Stopped()
        if len(cached) == len(keys):
            break
        try:
            payload = json.loads(file.read_bytes())
            for card in payload.get("data", [payload]):
                if card.get("object") == "card":
                    key = card["set"], card["collector_number"], card["lang"]
                    if key in keys:
                        cached[key] = card
        except (ValueError, OSError, AttributeError, KeyError, TypeError):
            continue
    for index, (key, name) in wanted.items():
        p = paths[index]
        if cancel.is_set():
            raise Stopped()
        try:
            card = cached.get(key) or printing(*key)
            side = next(
                (
                    i
                    for i, f in enumerate(card.get("card_faces", []))
                    if name in (f.get("name"), f.get("printed_name"))
                ),
                0,
            )
            if name not in (card["name"], face(card, side)["name"]):
                raise ValueError("Abweichende Ausgabe")
            restored[index] = Entry(
                p, card, side, None, "Auswahl aus Protokoll", direct=index in direct
            )
        except Exception:
            failed.append(p.name)
    return restored, failed


def match_print(path, candidates, side=0, limit=40):
    """Compare the complete face and the regions that distinguish similar printings."""
    import io
    from proxycraft.catalog import fetch, np

    if not candidates:
        return None
    # In very large series, check one gallery page and every related reprint
    # of those illustrations. A weak or inconclusive match stays unresolved.
    large = len(candidates) > limit
    if large:
        arts = {face(c, side).get("illustration_id") for c in candidates[:8]} - {None}
        candidates = [
            c for c in candidates if face(c, side).get("illustration_id") in arts
        ]
        if not candidates or len(candidates) > limit:
            return None

    def thumbnail(source):
        with Image.open(source) as image:
            image.draft("RGB", (976, 1360))
            image = ImageOps.exif_transpose(image)
            if abs(image.width / image.height - 3264 / 4440) < 0.005:
                dx, dy = (
                    round(image.width * 144 / 3264),
                    round(image.height * 144 / 4440),
                )
                image = image.crop((dx, dy, image.width - dx, image.height - dy))
            return np.asarray(image.convert("RGB").resize((488, 680)), dtype=np.int16)[
                6:-6, 6:-6
            ]

    try:
        sample = thumbnail(path)
        matches = []
        for c in candidates:
            url = face(c, side)["image_uris"]["normal"]
            ref = thumbnail(io.BytesIO(fetch(url, "jpg", 30 * 86400)))
            diff = np.abs(sample - ref)
            if diff.mean() <= 14:
                # The set icon and collector line distinguish many reprints.
                matches.append(
                    (
                        c,
                        ref,
                        diff.mean(),
                        diff[380:440, 395:].mean(),
                        diff[608:, :160].mean(),
                    )
                )
    except (ValueError, OSError, KeyError, IndexError):
        return None
    for card, ref, score, symbol, footer in matches:
        if large and (score > 5 or symbol > 8 or footer > 8):
            continue
        if score > 10 or symbol > 17 or footer > 17:
            continue
        for _, other, *_rest in matches:
            if other is ref:
                continue
            mask = np.max(np.abs(ref - other), axis=2) > 70
            if mask.sum() < 32:
                break
            mine = np.abs(sample[mask] - ref[mask]).mean()
            theirs = np.abs(sample[mask] - other[mask]).mean()
            if mine > 35 or theirs - mine < 35:
                break
        else:
            return card
    return None


def match_named_file(path, lang):
    """Use only numbered card labels known to the local catalogue."""
    from proxycraft.catalog import INDEX, index

    label = re.fullmatch(r"\d+\s*[-–]\s*(.+)", path.stem)
    if not label or not INDEX.is_file():
        return None
    name = label[1].strip()
    if name not in index()["names"]:
        return None
    cards = search(name, lang)
    return match_print(path, cards)


def match_modal_print(path, cards, side):
    """Distinguish reprints of the same art by comparing the parts that differ."""
    import io
    from proxycraft.catalog import fetch, np

    art = face(cards[0], side).get("illustration_id")
    candidates = [c for c in cards if face(c, side).get("illustration_id") == art]
    if not art or not 2 <= len(candidates) <= 8:
        return None

    def thumbnail(source):
        with Image.open(source) as image:
            image.draft("RGB", (840, 1170))
            return np.asarray(image.convert("RGB").resize((420, 585)), dtype=np.int16)[
                5:-5, 5:-5
            ]

    try:
        sample = thumbnail(path)
        refs = [
            thumbnail(
                io.BytesIO(
                    fetch(face(c, side)["image_uris"]["normal"], "jpg", 30 * 86400)
                )
            )
            for c in candidates
        ]
    except (ValueError, OSError, KeyError):
        return None
    scores = [np.abs(sample - ref).mean() for ref in refs]
    for i, ref in enumerate(refs):
        if scores[i] > 10:
            continue
        for other in refs:
            if other is ref:
                continue
            mask = np.max(np.abs(ref - other), axis=2) > 70
            if (
                mask.sum() < 32
                or np.abs(sample[mask] - ref[mask]).mean() > 18
                or np.abs(sample[mask] - other[mask]).mean() < 45
            ):
                break
        else:
            return candidates[i]
    return None


def detect_pair(p, opt):
    """Only override a ready image's placement when we can identify its printing."""
    from proxycraft.catalog import INDEX, index, recognize

    match = EXPORTED.fullmatch(p.stem)
    try:
        if match:
            # Don't query the service for ordinary exported PNGs when a
            # local face index can rule out a double-sided printing.
            if INDEX.is_file() and match[3] == "en":
                data = index()
                candidates = (
                    (data["names"] == match[4])
                    & (data["sets"] == match[1])
                    & (data["numbers"] == match[2])
                )
                possible = data["scryfall_ids"][candidates]
                if len(possible) and not any(
                    data["faces"][data["scryfall_ids"] == uid].any() for uid in possible
                ):
                    return Entry(p)
            c = printing(*match.groups()[:3])
            back = (c.get("card_faces") or [{}])[-1]
            side = int(
                match[4].casefold()
                in {str(back.get(k, "")).casefold() for k in ("name", "printed_name")}
            )
        else:
            if not INDEX.is_file() and not re.search(r"\[\w+\]\s*\{[^}]+\}", p.stem):
                return Entry(p)
            if not re.search(r"\[\w+\]\s*\{[^}]+\}", p.stem):
                uid, _, _ = recognize(p)
                data = index()
                if not data["faces"][data["scryfall_ids"] == uid].any():
                    return Entry(p)
            cards, side, note = resolve("", p, opt.lang)
            c = cards[0]
            if c.get("layout") == "modal_dfc" and note not in (
                "Artwork zugeordnet",
                "Ausgabe aus dem Dateinamen",
            ):
                c = match_modal_print(p, cards, side)
                if c is None:
                    return Entry(p, reason="MDFC · Ausgabe prüfen")
        if c.get("layout") == "modal_dfc":
            return Entry(p, c, side, reason="MDFC · Original", direct=True)
    except (ValueError, OSError, KeyError, IndexError):
        pass
    return Entry(p)


def plan(p, opt):
    ext = p.suffix.lower()
    document = ext in (".pdf", ".pcraft")
    force = opt.mode == "force"
    if document and force and not EXPORTED.fullmatch(p.stem):
        tag = re.search(r"\[([a-zA-Z0-9]{2,8})\]\s*\{([\w★+-]+)\}", p.stem)
        if tag:
            return Entry(
                p,
                printing(*tag.groups(), opt.lang),
                reason="Ausgabe aus dem Dateinamen",
            )
        return Entry(p, reason="Ausgabe wählen · Projekt oder PDF")
    if document and not force:
        if (
            opt.mode != "ready"
            and opt.duplex
            and (
                EXPORTED.fullmatch(p.stem) or re.search(r"\[\w+\]\s*\{[^}]+\}", p.stem)
            )
        ):
            return detect_pair(p, opt)
        return Entry(p, reason=ext[1:].upper())
    art = None
    side = 0
    if ext == ".json":
        card = json.loads(p.read_text("utf-8-sig"))
        if isinstance(card, dict) and "_proxycraft_source" in card:
            reason = str(card.pop("_proxycraft_source"))
            side = int(card.pop("_proxycraft_side", 0))
            if reason.startswith("Ausgabe wählen"):
                return Entry(p, reason=reason)
            if side not in (0, 1) or (side and len(card.get("card_faces", [])) != 2):
                raise ValueError("Ungültige Kartenseite in der Druckliste.")
        elif opt.mode == "ready":
            raise ValueError("JSON benötigt Automatik oder Neurendern.")
        else:
            reason = "Kartendaten"
        if (
            not isinstance(card, dict)
            or not card.get("name")
            or not card.get("type_line")
        ):
            raise ValueError("Keine einzelne Karte im Scryfall-Format.")
    else:
        ready = True
        if not document:
            with Image.open(p) as im:
                w, h = im.size
                if im.getexif().get(274) in (5, 6, 7, 8):
                    w, h = h, w
                try:
                    geometry(w, h)
                except ValueError:
                    ready = False
        if opt.mode == "ready" or (opt.mode == "auto" and ready):
            if not ready:
                raise ValueError("Keine fertige Karte im Format 63 × 88 mm.")
            if opt.mode == "auto" and (hint := token_filename(p)):
                try:
                    matched = match_token(p, search(hint, opt.lang))
                    if matched:
                        return Entry(
                            p,
                            matched,
                            matched.get("_token_side", 0),
                            reason="Druckbild abgeglichen",
                            direct=True,
                        )
                except (ValueError, OSError):
                    pass  # An offline gallery must not block printing a ready file.
            return (
                detect_pair(p, opt) if opt.mode == "auto" and opt.duplex else Entry(p)
            )
        match = EXPORTED.fullmatch(p.stem)
        if match:
            code, num, lang, name = match.groups()
            card = printing(code, num, lang)
            for i, f in enumerate(card.get("card_faces", [])[:2]):
                if name.casefold() in {
                    str(f.get(k, "")).casefold() for k in ("name", "printed_name")
                }:
                    side = i
            reason = "ProxyCraft-Dateiname"
        else:
            try:
                cards, side, reason = resolve("", p, opt.lang)
            except (ValueError, OSError) as exc:
                if force:
                    if ready and isinstance(exc, ValueError):
                        matched = match_named_file(p, opt.lang)
                        if matched:
                            return Entry(p, matched, reason="Druckbild abgeglichen")
                    return Entry(p, reason=f"Ausgabe wählen · {exc}")
                if ready and opt.keep_unmatched:
                    return Entry(p, reason="Original beibehalten")
                raise
            if (
                force
                and ready
                and reason.startswith(("Gleiches Artwork", "Nur Namenssuche"))
            ):
                candidates = cards
                if reason.startswith("Gleiches Artwork"):
                    art_id = face(cards[0], side).get("illustration_id")
                    candidates = [
                        c
                        for c in cards
                        if art_id and face(c, side).get("illustration_id") == art_id
                    ]
                matched = match_print(p, candidates, side)
                if matched:
                    return Entry(p, matched, side, reason="Druckbild abgeglichen")
            if (
                not force
                and ready
                and opt.duplex
                and cards[0].get("layout") == "modal_dfc"
                and reason.startswith("Gleiches Artwork")
            ):
                matched = match_modal_print(p, cards, side)
                if matched:
                    return Entry(
                        p, matched, side, reason="MDFC · Druckbild abgeglichen"
                    )
            if reason not in (
                "Artwork zugeordnet",
                "Ausgabe aus dem Dateinamen",
                "Eindeutiger Druck",
                "Druckbild abgeglichen",
            ):
                if force:
                    return Entry(p, reason=f"Ausgabe wählen · {reason}")
                if ready and opt.keep_unmatched:
                    if opt.duplex and cards[0].get("layout") == "modal_dfc":
                        return Entry(p, reason="MDFC · Ausgabe prüfen")
                    return Entry(p, reason="Original beibehalten")
                raise ValueError(
                    f"{reason}. Bitte das Motiv mit [SET] {{Nummer}} kennzeichnen."
                )
            card = cards[0]
        if not ready:
            art = p
    if art and (card.get("full_art") or card.get("border_color") == "borderless"):
        # A matched original illustration identifies the edition. Never replace
        # the entire face with a rectangular artwork on top of its lettering.
        if reason != "Artwork zugeordnet":
            raise ValueError(
                "Randloses Motiv – die gewünschte Originalausgabe in der Vorschau auswählen."
            )
        art = None
    return Entry(p, card, side, art, reason)


def prepare(entry, index, out, opt, progress, record, check, parts):
    if opt.mode == "force" and (not entry.card or entry.direct):
        raise ValueError("Immer alle neu rendern benötigt eine Edition.")
    if not entry.card or entry.direct:
        source = export_ready(entry.path, index, out, progress, record, parts)
        if entry.direct and entry.card:
            c = face(entry.card, entry.side)
            record.update(
                Ausgabe=" ".join(
                    c[k] for k in ("set", "collector_number", "lang", "name")
                ),
                Direkt="ja",
            )
        if entry.reason == "Original beibehalten":
            record["Verfahren"] = entry.reason
        return source
    card, side, art, reason = entry.card, entry.side, entry.art, entry.reason
    check()
    c = face(card, side)
    ident = " ".join(
        str(c.get(k, "")) for k in ("set", "collector_number", "lang", "name")
    ).strip()
    record.update(Verfahren=reason, Ausgabe=ident)
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", ident)[:100].strip(". ")
    suffix = 0
    while True:
        target = out / (
            f"{stem} - {opt.dpi}ppi" + (f" ({suffix})" if suffix else "") + ".png"
        )
        if not target.exists() and not target.with_suffix(".pcraft").exists():
            break
        suffix = max(2, suffix + 1)

    if opt.mode == "force":
        card = dict(card, _raster=False)
    cache_key = None
    if opt.cache and parts:
        cache_key = render_cache.render_key(card, side, art, opt)
        if render_cache.reuse(cache_key, target, opt.layered, parts, record):
            progress("Cache · " + ident)
            return target
    result = render(
        card,
        None,
        art,
        target,
        layered=opt.layered,
        progress=progress,
        dpi=opt.dpi,
        upscale=opt.upscale,
        side=side,
        folder=opt.templates,
        bleed=opt.bleed,
        print_parts=parts,
        online=opt.online,
        sharpen=opt.sharpen,
        color_transform=opt.color_transform,
        standard_frames=opt.standard_frames,
    )[0]
    if cache_key:
        try:
            render_cache.store(cache_key, result, opt.layered, parts, record)
        except OSError:
            progress("Cache nicht verfügbar")
    return result


def add_face(writer, entry, index, out, opt, progress, record, check):
    parts = (
        writer.directory / f"{index}-base.png",
        writer.directory / f"{index}-type.pdf",
    )

    def track(message):
        if message.startswith("Motiv · "):
            record["Bildquelle"] = message[8:]
        elif message.startswith("Feinschärfung"):
            record["Feinschärfung"] = "Illustration"
        elif message.startswith("Upscayl") or "ohne KI" in message:
            record["Skalierung"] = message
        elif message.startswith("Sonderrahmen"):
            record["Sonderrahmen"] = message
        elif message.startswith("Hybrid-PDF"):
            record["Schrift"] = message
        elif message.startswith("Schriftkorrektur"):
            record["Schriftkorrektur"] = message
        elif message.startswith(
            (
                "Zeilen nach Druckvorlage",
                "Flavortext nach Druckvorlage",
                "Automatischer Zeilenumbruch",
            )
        ):
            record["Umbruch"] = message
        elif message.startswith("Schrift nach Druckvorlage · "):
            record["Schriftmaße"] = ", ".join(
                filter(None, [record.get("Schriftmaße"), message.split(" · ")[-1]])
            )
        elif message == "Wortlaut der Druckvorlage":
            record["Wortlaut"] = "Druckvorlage"
        elif message.startswith("Im PDF gerastert"):
            record["Rasterebenen"] = message
        elif "Textebenen" in message or "gerastert" in message:
            record.setdefault("Schrift", message)
        progress(message)

    source = prepare(entry, index, out, opt, track, record, check, parts)
    if source != entry.path:
        record["Export"] = source.name
    progress("A4 aufbereiten …")
    if parts[1].exists():
        ppi = writer.append(*parts)
        parts[0].unlink()
        return ppi
    return writer.append(source)


def add_pair(fronts, backs, entry, index, out, opt, progress, record, check):
    faces = entry.card.get("card_faces") or []
    if len(faces) != 2 or not all(f.get("image_uris") for f in faces):
        raise ValueError("MDFC benötigt zwei vollständige Druckseiten.")
    pos = len(fronts.items)
    back_record = {}
    try:
        for side, writer, row in [(0, fronts, record), (1, backs, back_record)]:
            check()
            progress("MDFC · " + ("Rückseite" if side else "Vorderseite"))
            folder = out / (
                t("Backs", "Rueckseiten") if side else t("Fronts", "Vorderseiten")
            )
            folder.mkdir(exist_ok=True, parents=True)
            selected = paired_face(entry, side)
            add_face(
                writer,
                selected,
                index,
                folder,
                replace(opt, bleed=True) if side else opt,
                progress,
                row,
                check,
            )
            if "Export" in row:
                row["Export"] = str(Path(folder.name) / row["Export"])
    except Exception:
        # A failed second face must never displace later pairs.
        for writer in (fronts, backs):
            while len(writer.items) > pos:
                spool, _ = writer.items.pop()
                writer.overlays.pop(spool, None)
        raise
    for key in (
        "Bildquelle",
        "Skalierung",
        "Feinschärfung",
        "Sonderrahmen",
        "Schrift",
        "Cache",
        "Schriftkorrektur",
        "Umbruch",
        "Schriftmaße",
        "Rasterebenen",
        "Wortlaut",
    ):
        if key in back_record:
            record[key + " Rückseite"] = back_record[key]
    record["Rückseite"] = back_record.get("Ausgabe", faces[1]["name"])
    if entry.direct:
        record["Ausgabe"] = (
            " ".join(str(entry.card[k]) for k in ("set", "collector_number", "lang"))
            + " "
            + faces[entry.side]["name"]
        )
        record["Direkt"] = "ja"
    if "Export" in back_record:
        record["Export Rückseite"] = back_record["Export"]
    record["Platz"] = (
        f"MDFC {pos // SLOTS + 1} · Platz {pos % SLOTS + 1} ↔ {reverse_slot(pos % SLOTS) + 1}"
    )


class EditionsRequired(ValueError):
    def __init__(self, entries):
        self.entries = entries
        self.missing = [i for i, e in enumerate(entries) if not e.card]
        super().__init__(f"Offene Editionen · {len(self.missing)}")


def force_entries(paths, opt, notify, check):
    """Resolve the whole job before creating any files, including old direct choices."""
    entries = []
    for i, item in enumerate(paths):
        check()
        if isinstance(item, Entry) and item.card:
            entry = replace(
                item,
                direct=False,
                reason="Edition übernommen" if item.direct else item.reason,
            )
        elif isinstance(item, Entry) and item.reason.startswith("Ausgabe wählen"):
            entry = item
        else:
            notify(i, "Edition prüfen …")
            path = item.path if isinstance(item, Entry) else Path(item)
            try:
                entry = plan(path, opt)
            except (OSError, ValueError, KeyError, IndexError) as exc:
                entry = Entry(path, reason=f"Ausgabe wählen · {exc}")
        entries.append(entry)
    check()
    if any(not entry.card for entry in entries):
        raise EditionsRequired(entries)
    return entries


class FrameReview(ValueError):
    def __init__(self, entries, issues, can_replace):
        self.entries = entries
        self.issues = issues
        self.can_replace = can_replace
        super().__init__(f"Rahmen prüfen · {len(issues)}")


def check_frames(entries, opt, notify, check):
    """Detect incompatible frames before an expensive desktop render starts."""
    alternate, blocked = {}, {}
    checked = {}
    for i, entry in enumerate(entries):
        entry = apply_style(entry, opt)
        sides = (0, 1) if opt.duplex and modal(entry) else (entry.side,)
        for side in sides:
            check()
            part = paired_face(entry, side)
            card = face(dict(part.card, _raster=False), side)
            label = card.get("name", entry.path.stem)
            try:
                validate(card)
                if locate(card, opt.templates):
                    continue
                # The same immutable snapshot often occurs dozens of times
                # for basic lands. Never reuse a result across card faces.
                key = (id(part.card), side, part.art)
                if key not in checked:
                    notify(i, "Sonderrahmen prüfen …")
                    with TemporaryDirectory() as temp:
                        replacement, _ = special_layout(
                            card, part.art, Path(temp), opt.templates, standard=True
                        )
                    checked[key] = bool(replacement)
                if checked[key] and not opt.standard_frames:
                    alternate[i] = label
            except (ValueError, KeyError, OSError, IndexError) as exc:
                blocked[i] = f"{label} · {exc}"
    check()
    if blocked or alternate:
        raise FrameReview(entries, blocked or alternate, not blocked)


def pair_label(pos):
    return f"MDFC {pos // SLOTS + 1} · Platz {pos % SLOTS + 1} ↔ {reverse_slot(pos % SLOTS) + 1}"


def write_records(log, records):
    en = current() == "en"

    def field(key, value):
        label = report_key(key) if en else key
        # Preserve source paths, printing metadata and the card's original language.
        if key not in ("Datei", "Ausgabe", "Rückseite", "Export", "Export Rückseite"):
            value = tr(value)
        return f"{label} = {value}"

    for record in records:
        print("   |   ".join(field(k, v) for k, v in record.items()), file=log)
    log.flush()


def run(
    paths,
    target,
    opt=Options(),
    notify=lambda *args: None,
    cancel=None,
    *,
    preflight=False,
):
    """notify(index, message) is called from the worker. Index -1 means the PDF phase."""
    if opt.mode not in {"auto", "ready", "render", "force"} or not paths:
        raise ValueError("Modus und Eingabeordner prüfen.")
    cancel = cancel or Event()

    def check():
        if cancel.is_set():
            raise Stopped()

    if opt.mode == "force":
        paths = force_entries(paths, opt, notify, check)
        if preflight:
            check_frames(paths, opt, notify, check)
    if opt.profile:
        if opt.mode != "force":
            raise ValueError(
                "ICC-Ausgabe benötigt den vollständigen Neusatz aller Karten."
            )
        from proxycraft.quality import printer_transform

        opt = replace(opt, vinyl=False, color_transform=printer_transform(opt.profile))
    job = Result(destination(target), [], [])
    out = job.folder / t("Cards", "Karten")
    out.mkdir()
    logged = False
    with (job.folder / t("Print report.txt", "Protokoll.txt")).open(
        "w", encoding="utf-8-sig"
    ) as log:

        def flag(value):
            return t("on", "an") if value else t("off", "aus")

        print(
            "A4 · 63 × 88 mm · "
            + t("Gap", "Abstand")
            + f" {opt.gap:g} mm · Vinyl {flag(opt.vinyl)} · {opt.dpi} ppi"
            + (
                t(" · Re-render all cards", " · Immer alle neu rendern")
                if opt.mode == "force"
                else ""
            )
            + (
                t(
                    " · Standard frame fallback allowed",
                    " · Standardrahmen als Ersatz erlaubt",
                )
                if opt.standard_frames
                else ""
            )
            + (" · ICC " + opt.profile.name if opt.profile else "")
            + t(" · Additional sources ", " · Zusätzliche Bildquellen ")
            + flag(opt.online)
            + t(" · Sharpening ", " · Feinschärfung ")
            + flag(opt.sharpen),
            file=log,
        )
        if opt.calibration:
            c = opt.calibration
            print(
                t("Scale", "Maßstab")
                + f" {c.scale_x:g} × {c.scale_y:g} % · "
                + t("Back shift", "Versatz hinten")
                + f" {c.back_x:+g} / {c.back_y:+g} mm · "
                + t(
                    "Brightness / contrast / saturation",
                    "Helligkeit / Kontrast / Sättigung",
                )
                + f" {c.brightness:g} / {c.contrast:g} / {c.saturation:g} %",
                file=log,
            )
        try:
            with TemporaryDirectory(dir=job.folder) as temp:
                config = dict(
                    vinyl=opt.vinyl,
                    check=check,
                    color_transform=opt.color_transform,
                    calibration=opt.calibration,
                    preset=opt.preset,
                )
                sheet = SheetWriter(temp, gap=opt.gap, **config)
                fronts, backs = [
                    SheetWriter(Path(temp) / name, gap=DUPLEX_GAP, **config)
                    for name in ("front", "back")
                ]
                for writer in (fronts, backs):
                    writer.directory.mkdir()
                placed = []
                for i, path in enumerate(paths):
                    check()
                    p = path.path if isinstance(path, Entry) else Path(path)
                    record = {"Datei": str(p)}

                    def progress(message):
                        check()
                        notify(i, message)

                    progress("Prüfen …")
                    try:
                        entry = apply_style(
                            path if isinstance(path, Entry) else plan(p, opt), opt
                        )
                        if opt.duplex and entry.reason == "MDFC · Ausgabe prüfen":
                            raise ValueError(
                                "MDFC mit mehreren Drucken. Vor dem Wenden die Ausgabe wählen."
                            )
                        if opt.duplex and modal(entry):
                            add_pair(
                                fronts,
                                backs,
                                entry,
                                i + 1,
                                out,
                                opt,
                                progress,
                                record,
                                check,
                            )
                        elif back := custom_back(entry, opt):
                            if back.suffix.lower() not in IMAGES | {".pdf"}:
                                raise ValueError("Invalid card back")
                            backs.append(back)
                            try:
                                add_face(
                                    fronts,
                                    entry,
                                    i + 1,
                                    out,
                                    opt,
                                    progress,
                                    record,
                                    check,
                                )
                            except Exception:
                                backs.items.pop()
                                raise
                            record["Rückseite"] = back.name
                            record["Platz"] = pair_label(len(fronts.items) - 1)
                        else:
                            ppi = add_face(
                                sheet, entry, i + 1, out, opt, progress, record, check
                            )
                            pos = len(sheet.items) - 1
                            record["Platz"] = (
                                f"Bogen {pos // SLOTS + 1} · Platz {pos % SLOTS + 1}"
                            )
                            if ppi:
                                record["Platz"] += f" · {ppi} ppi"
                        placed.append((entry, record))
                        status = record["Platz"]
                        if record["Verfahren"] == "Original beibehalten":
                            status = "Original · " + status
                        if "gerastert" in record.get("Schrift", ""):
                            status = "Raster · " + status
                        elif "Textebenen" in record.get("Schrift", ""):
                            status = "Text · " + status
                        notify(i, status)
                    except Stopped:
                        raise
                    except Exception as exc:
                        record["Prüfen"] = (
                            " ".join(str(exc).split()) or type(exc).__name__
                        )
                        notify(i, "Prüfen · " + record["Prüfen"])
                    job.records.append(record)
                check()
                cells = placements([entry for entry, _ in placed], opt)
                for (_, row), (duplex, pos) in zip(placed, cells):
                    if duplex:
                        row["Platz"] = pair_label(pos)
                    else:
                        row["Platz"] = re.sub(
                            r"^Bogen \d+ · Platz \d+",
                            f"Bogen {pos // SLOTS + 1} · Platz {pos % SLOTS + 1}",
                            row["Platz"],
                        )
                normal = [pos for pair, pos in cells if not pair]
                paired = [pos for pair, pos in cells if pair]
                reposition(sheet, normal)
                reposition(fronts, paired)
                reposition(backs, paired)
                write_records(log, job.records)
                logged = True
                if opt.mode == "force" and job.count != len(paths):
                    print(
                        t(
                            "No PDF created. Review the failed cards.",
                            "Keine Druck-PDF erstellt. Fehlgeschlagene Karten prüfen.",
                        ),
                        file=log,
                    )
                    return job
                count = len(sheet.items)
                step = SLOTS if opt.split else max(1, count)
                for start in range(0, count, step):
                    name = (
                        t("Sheet", "Bogen") + f"-{start // SLOTS + 1:03}.pdf"
                        if opt.split
                        else t("Print-sheets-A4.pdf", "Druckboegen-A4.pdf")
                    )
                    notify(-1, name + " schreiben …")
                    pdf = job.folder / name
                    sheet.save(pdf, sheet.items[start : start + step])
                    job.pdfs.append(pdf)
                    print(name, file=log)
                if fronts.items:
                    print(
                        t(
                            "Duplex · A4 portrait · 100% · odd pages front, even pages back · flip on long edge · 4 mm gap, 2 mm back allowance · cut from front",
                            "MDFC · A4 hoch · 100 % · ungerade Seiten vorn, gerade hinten · an langer Kante wenden, oben bleibt oben · 4 mm Abstand, hinten 2 mm Reserve · vorn schneiden",
                        ),
                        file=log,
                    )
                    step = SLOTS if opt.split else len(fronts.items)
                    for start in range(0, len(fronts.items), step):
                        name = (
                            f"MDFC-{start // SLOTS + 1:03}.pdf"
                            if opt.split
                            else "MDFC-A4.pdf"
                        )
                        notify(-1, name + " schreiben …")
                        pdf = job.folder / name
                        fronts.save(
                            pdf,
                            fronts.items[start : start + step],
                            reverse=backs,
                            first=start,
                        )
                        job.pdfs.append(pdf)
                        print(name, file=log)
        except Stopped:
            if not logged:
                write_records(log, job.records)
            job.stopped = True
            print(
                t(
                    "Stopped. Only the PDFs listed above were completed.",
                    "Abgebrochen. Nur die oben genannten PDFs wurden fertiggestellt.",
                ),
                file=log,
            )
        except Exception as exc:
            if not logged:
                write_records(log, job.records)
            print(t("Job failed –", "Auftrag fehlgeschlagen –"), tr(str(exc)), file=log)
            raise
        if not any(out.iterdir()):
            out.rmdir()
    return job
