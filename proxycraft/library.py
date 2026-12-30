"""Illustration choices belong to a precise printing and face.

The library never makes a public search for a dropped filename. An approved
picture is stored at native size, independently of temporary online matches.
"""

from dataclasses import dataclass, replace
import hashlib
import io
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory

from PIL import Image

from proxycraft.batch import paired_face
from proxycraft.catalog import HOME, face, fetch, locate
from proxycraft.engine import special_layout
from proxycraft.i18n import t
from proxycraft.layout import two_faces
from proxycraft.ledger import digest, file_id
from proxycraft.media import read_json, write_json
from proxycraft.quality import IMAGE_ERRORS, native_ppi, remote, rgb, select
from proxycraft.style import apply_style, checked_crop, edit_face

STANDARD = 2552 / 1856
PIN_FILE = "illustrations.json"


@dataclass
class Choice:
    image: Image.Image
    source: str
    coverage: float = 1
    url: str = ""

    def __post_init__(self):
        if not (0 < self.coverage <= 1):
            raise ValueError("Invalid illustration coverage")

    @property
    def ppi(self):
        return native_ppi(self.image.size)

    @property
    def key(self):
        return self.image.size, hashlib.sha256(self.image.tobytes()).digest()

    @property
    def description(self):
        part = f"  ·  {self.coverage:.0%}" if self.coverage < 0.995 else ""
        return (
            f"{self.image.width} × {self.image.height} px  ·  ≈ {self.ppi} ppi" + part
        )


def identity(row, side):
    card = face(row.card, side)
    # A preference for one edition may not override a different imported illustration.
    return digest(
        [
            card.get(k) or ""
            for k in (
                "set",
                "collector_number",
                "lang",
                "id",
                "illustration_id",
                "name",
            )
        ]
        + [side]
    )


def archive(image, root=HOME):
    folder = root / "illustrations"
    folder.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=folder, delete=False) as handle:
        temp = Path(handle.name)
    try:
        # Keep a canonical RGB copy without source paths or EXIF location data.
        data = image.convert("RGB")
        data.info = {}
        data.save(temp, format="PNG", compress_level=3)
        dest = folder / (file_id(temp) + ".png")
        if not dest.is_file() or file_id(dest) != dest.stem:
            os.replace(temp, dest)
        return dest
    finally:
        temp.unlink(missing_ok=True)


def _records(root):
    data = read_json(root / PIN_FILE, {})
    return data if isinstance(data, dict) else {}


def _assign(row, side, path, locked, crop):
    attr = "art" if row.side == side else "second_art"
    flag = "locked" if row.side == side else "second_locked"
    updated = edit_face(row, side, crop=crop or [])
    return replace(updated, **{attr: path, flag: bool(locked)})


def choose(
    row, side, choice, root=HOME, *, crop=None, locked=True, remember=False, clear=False
):
    """Use a candidate only after approval. Saving a global preference is separate."""
    if not row.card or side not in (0, 1) or (side != row.side and not two_faces(row)):
        raise ValueError("Invalid card face")
    if choice is None:
        crop, locked, remember = None, False, False
    if crop:
        crop = checked_crop(crop)
    path = archive(choice.image, root) if choice else None
    result = _assign(row, side, path, locked, crop)
    if remember or clear:
        pins = _records(root)
        key = identity(row, side)
        if remember:
            pins[key] = dict(file=path.stem, locked=bool(locked), crop=crop)
        else:
            pins.pop(key, None)
        write_json(root / PIN_FILE, pins)
    return result


def preferred(row, side, root=HOME, pins=None):
    if not row.card:
        return None
    record = (_records(root) if pins is None else pins).get(identity(row, side))
    try:
        if not record or type(record["locked"]) is not bool:
            return None
        name = record["file"]
        if not re.fullmatch(r"[a-f0-9]{64}", name):
            return None
        path = root / "illustrations" / (name + ".png")
        if file_id(path) != name:
            return None
        return (
            path,
            record["locked"],
            checked_crop(record["crop"]) if record.get("crop") else None,
        )
    except (ValueError, TypeError, KeyError, OSError):
        return None


def apply_saved(rows, root=HOME):
    # Called only by new imports. Opening a project preserves its own embedded assets.
    pins = _records(root)
    if not pins:
        return rows
    result = []
    for row in rows:
        if row.card and not row.direct:
            for side in (0, 1) if two_faces(row) else (row.side,):
                selected = paired_face(row, side)
                if selected.art or selected.locked:
                    continue
                if found := preferred(row, side, root, pins):
                    row = _assign(row, side, *found)
        result.append(row)
    return result


def viewport(size, center=(0.5, 0.5), zoom=1, ratio=STANDARD):
    """Normalised crop for a fill aperture, with no up-front resampling."""
    w, h = size
    if not w or not h or ratio <= 0:
        raise ValueError("Invalid illustration size")
    z = max(1, min(8, zoom))
    width, height = min(1, ratio * h / w) / z, min(1, w / h / ratio) / z
    width = max(0.041, width)
    height = max(0.041, height)
    x = max(0, min(1 - width, center[0] - width / 2))
    y = max(0, min(1 - height, center[1] - height / 2))
    return [x, y, min(1, x + width), min(1, y + height)]


def _reference(card, art, options, dest):
    extracted = None
    ratio = STANDARD
    if not locate(card, options.templates):
        _, data = special_layout(
            card, art, dest, options.templates, options.standard_frames
        )
        if data:
            _, extracted, window = data
            if not window:
                raise ValueError(
                    t(
                        "This layout has no separate illustration window.",
                        "Dieses Layout hat kein separates Bildfenster.",
                    )
                )
            ratio = window[2] * 744 / (window[3] * 1040)
    return extracted, ratio


def _scan(card, extracted):
    data = (
        extracted.read_bytes()
        if extracted
        else fetch(card["image_uris"]["art_crop"], "jpg", 30 * 86400)
    )
    image = rgb(io.BytesIO(data))
    return image, data


def _active(item, card, opt, extracted):
    if item.art:
        return Choice(rgb(item.art), t("Project artwork", "Projektmotiv"))
    im, provider = select(card, opt.online, extracted, cached_only=True)
    coverage = re.search(r"Teilmotiv (\d+)%", provider)
    return Choice(im, provider, max(0.01, int(coverage[1]) / 100) if coverage else 1)


def choices(row, side, opt, root=HOME, *, search=False, cancel=None):
    item = paired_face(apply_style(row, opt), side)
    card = face(item.card, side)
    options = []
    ids = set()

    def append(candidate):
        key = candidate.key
        if key not in ids:
            ids.add(key)
            options.append(candidate)

    reason = ""
    with TemporaryDirectory() as tmp:
        extracted, ratio = _reference(card, item.art, opt, Path(tmp))
        append(_active(item, card, opt, extracted))
        if preference := preferred(row, side, root):
            append(
                Choice(rgb(preference[0]), t("Saved favorite", "Gespeicherter Favorit"))
            )
        if extracted or card.get("image_uris", {}).get("art_crop"):
            ref, data = _scan(card, extracted)
            append(
                Choice(
                    ref,
                    t("Frame crop", "Rahmenausschnitt") if extracted else "Scryfall",
                )
            )
            if item.art or search:
                try:
                    im, source = select(card, True, extracted, cached_only=True)
                    append(Choice(im, source))
                except IMAGE_ERRORS:
                    pass
            if search:

                def offer(image, provider, url, coverage):
                    append(Choice(image, provider, coverage, url))

                found, why = remote(
                    card, ref, data, refresh=True, offer=offer, cancel=cancel
                )
                if found is None:
                    reason = why
    return options, ratio, reason


def low_quality(row, side, opt, threshold=400, *, cancel=None):
    """Skip pinned, custom and high-quality faces before contacting any extra provider."""
    if not row.card or row.direct:
        return "skip", None, None
    selected = paired_face(apply_style(row, opt), side)
    card = face(selected.card, side)
    if (
        selected.art
        or selected.locked
        or card.get("_crop")
        or (cancel and cancel.is_set())
    ):
        return "skip", None, None
    with TemporaryDirectory() as tmp:
        try:
            extracted, _ = _reference(card, None, opt, Path(tmp))
        except ValueError:
            return "manual", None, None
        current = _active(selected, card, replace(opt, online=True), extracted)
        if current.ppi >= threshold and current.coverage >= 0.995:
            return "good", None, None
        if cancel and cancel.is_set():
            return "skip", None, None
        ref, data = _scan(card, extracted)
        best = None

        def offer(image, source, url, coverage):
            nonlocal best
            item = Choice(image, source, coverage, url)
            # Do not silently trade intact edges for a higher pixel count.
            if coverage + 0.005 < current.coverage:
                return
            if item.ppi < current.ppi * 1.04 and not (
                current.coverage < 0.995
                and coverage >= 0.995
                and item.ppi >= current.ppi
            ):
                return
            if best is None or item.ppi * coverage**0.5 > best.ppi * best.coverage**0.5:
                best = item

        _, reason = remote(card, ref, data, refresh=True, offer=offer, cancel=cancel)
        if best:
            return "offer", current, best
        return (
            ("incomplete" if reason == "Suche unvollständig" else "same"),
            current,
            None,
        )
