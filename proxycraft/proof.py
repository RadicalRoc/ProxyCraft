"""Print proofing in the coordinate system of a trimmed 744 × 1040 scan.

Pixel measurements are review hints, never authorization to replace the user's
text with a scan. The compositor performs the hard bounds check on live text.
"""

from dataclasses import dataclass
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from PIL import Image

from proxycraft.assets import reference
from proxycraft.batch import paired_face
from proxycraft.catalog import face, np
from proxycraft.engine import render
from proxycraft.i18n import t
from proxycraft.layout import two_faces
from proxycraft.style import apply_style
from proxycraft.wrap import ink_rows

SIZE = (744, 1040)
BODY = (56, 652, 689, 951)
HEAD = (53, 48, 691, 108)


@dataclass(frozen=True)
class Readout:
    rows: tuple = ()
    height: float = 0


@dataclass(frozen=True)
class Report:
    original: Readout
    proof: Readout
    flags: tuple = ()
    areas: tuple = ()

    @property
    def clear(self):
        return not self.flags

    def summary(self):
        if self.flags:
            return "  ·  ".join(describe(k) for k in self.flags)
        return t(
            "No conspicuous differences measured",
            "Keine auffälligen Abweichungen gemessen",
        )

    def metrics(self):
        def stat(item):
            return f"{len(item.rows)}  /  {item.height:g} px" if item.rows else "–"

        return (
            t(
                "Lines / median ink height at scan size",
                "Zeilen / mittlere Schrifthöhe im Scan",
            )
            + "     "
            + stat(self.original)
            + "     →     "
            + stat(self.proof)
        )


def describe(flag):
    return {
        "manual": t("Check this layout manually", "Dieses Layout manuell prüfen"),
        "wrap": t("Different line breaks", "Anderer Zeilenumbruch"),
        "size": t("Check type size", "Schriftgröße prüfen"),
        "shift": t("Check text position", "Textposition prüfen"),
        "edge": t("Possible clipping", "Text evtl. abgeschnitten"),
        "title": t("Check headline", "Kartenname prüfen"),
        "empty": t("No body text to compare", "Kein Regeltext zum Abgleich"),
    }[flag]


def trimmed(image, limit=2976):
    """Match the compositor's 144 px per edge bleed, independently of resolution."""
    w, h = image.size
    bleed = abs(w / h - 3264 / 4440) < 0.004
    box = (
        (w * 144 / 3264, h * 144 / 4440, w * 3120 / 3264, h * 4296 / 4440)
        if bleed
        else (0, 0, w, h)
    )
    width = min(limit, round(box[2] - box[0]))
    height = round(width * SIZE[1] / SIZE[0])
    if not bleed and (w, h) == (width, height):
        return image.convert("RGB")
    if image.mode in ("P", "1"):
        image = image.convert("RGB")
    return image.resize((width, height), Image.Resampling.LANCZOS, box=box).convert(
        "RGB"
    )


def measure(image, card):
    if image.width < 600:
        return Readout()
    gray = image.convert("L").resize(SIZE)
    pixels = np.asarray(gray)
    for cutoff in (122, 84, 65, 155):
        lines = ink_rows(
            gray,
            "power" in card,
            cutoff,
            modal=card.get("layout") == "modal_dfc",
            punctuation=True,
        )
        if not lines or sum(r.width > 617 for r in lines) > len(lines) / 2:
            continue
        heights = []
        for row in lines:
            y = row.baseline
            band = (pixels[y - 26 : y + 6, 70:672] < cutoff).sum(axis=1)
            ys = np.flatnonzero(band >= max(7, band.max() * 0.22))
            if len(ys):
                ys = np.split(ys, np.flatnonzero(np.diff(ys) > 2) + 1)
                block = max(ys, key=len)
                if len(block) >= 6:
                    heights.append(int(block[-1] - block[0] + 1))
        return Readout(lines, float(median(heights)) if heights else 0)
    return Readout()


def _head(pic):
    # Exclude the frame and mana cost. Ignore non-standard and inverted title bars.
    crop = np.asarray(pic.convert("L").resize(SIZE))[55:103, 67:475] < 105
    if crop.mean() > 0.28 or crop.mean() < 0.012:
        return None
    cols = np.flatnonzero(crop.sum(axis=0) >= 3)
    rows = np.flatnonzero(crop.sum(axis=1) >= 6)
    # There may be a horizontal frame line below the title.
    rows = max(np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1), key=len)
    if len(cols) < 24 or not (13 <= len(rows) <= 40):
        return None
    return int(rows[0]), int(rows[-1]), int(cols[-1])


def audit(original, proof, card):
    a = measure(original, card)
    b = measure(proof, card)
    flags = []
    areas = []

    def warn(kind, area=BODY):
        if kind not in flags:
            flags.append(kind)
        if area not in areas:
            areas.append(area)

    if not a.rows or not b.rows:
        if a.rows and not b.rows:
            # Empty white box following a readable scan is different from a dark frame.
            body = np.asarray(proof.convert("L").resize(SIZE))[662:919, 70:670]
            if (body < 110).mean() < 0.001:
                warn("edge")
        if not flags:
            text = card.get("printed_text", card.get("oracle_text")) or card.get(
                "flavor_text"
            )
            warn("manual" if text or (a.rows or b.rows) else "empty")
    else:
        if len(a.rows) != len(b.rows):
            warn("wrap")
            if len(b.rows) < len(a.rows) and all(
                abs(x.width - y.width) < 22 and abs(x.baseline - y.baseline) < 10
                for x, y in zip(a.rows, b.rows)
            ):
                warn("edge", (56, max(652, b.rows[-1].baseline), 689, 951))
        height_changed = (
            min(a.height, b.height) > 0
            and abs(a.height - b.height) >= 3
            and abs(b.height / a.height - 1) > 0.13
        )
        # Mana discs and an italic flourish can skew the visible ink height.
        # A true size change also affects the occupied widths or the wrap.
        if height_changed and (
            len(a.rows) != len(b.rows)
            or abs(median(y.width / x.width for x, y in zip(a.rows, b.rows)) - 1)
            > 0.045
        ):
            warn("size")
        if len(a.rows) == len(b.rows):
            ratios = [y.width / x.width for x, y in zip(a.rows, b.rows) if x.width > 80]
            if (
                ratios
                and abs(median(ratios) - 1) > 0.085
                and max(ratios) - min(ratios) < 0.08
            ):
                warn("size")
            for x, y in zip(a.rows, b.rows):
                region = (56, max(645, y.baseline - 34), 689, y.baseline + 9)
                if (
                    abs(x.width - y.width) > max(38, x.width * 0.105)
                    and "size" not in flags
                ):
                    warn("wrap", region)
                if abs(x.baseline - y.baseline) > 10:
                    warn("shift", region)
                if (
                    (y.width >= 619 and y.width - x.width > 20)
                    or (y.baseline >= 947 and y.baseline - x.baseline > 6)
                    or (y.baseline <= 674 and x.baseline - y.baseline > 6)
                ):
                    warn("edge", region)
    if card.get("frame") == "2015":
        first, second = _head(original), _head(proof)
        if (
            first
            and second
            and (
                abs(first[1] - second[1]) > 9
                or abs((first[1] - first[0]) - (second[1] - second[0])) > 8
                or (max(first[2], second[2]) < 402 and abs(first[2] - second[2]) > 54)
            )
        ):
            warn("title", HEAD)
    return Report(a, b, tuple(flags), tuple(areas))


def exported(workspace, index, side):
    record = workspace.last_positions.get(index)
    if not record or not workspace.ui.job:
        return None
    row = workspace.rows()[index]
    if two_faces(row) and workspace.ui.duplex.get():
        key = "Export Rückseite" if side else "Export"
    elif row.side == side:
        key = "Export"
    else:
        return None
    if record.get(key):
        path = workspace.ui.job.folder / "Karten" / record[key]
        if path.is_file():
            return path
    return None


def compare_face(row, side, opt, existing=None, *, dpi=900, metrics_only=False):
    """Render the same printing, art and style as a job, without editing the project."""
    item = paired_face(apply_style(row, opt), side)
    card = item.card
    if opt.mode == "force":
        card = dict(card, _raster=False)
    c = face(card, side)
    with TemporaryDirectory(prefix="proxycraft-proof-") as tmp:
        folder = Path(tmp)
        with Image.open(reference(c, folder)) as im:
            original = trimmed(im)
        if existing:
            path = existing
        elif item.direct:
            path = item.path
        else:
            path = render(
                card,
                None,
                item.art,
                folder / "preview.png",
                False,
                dpi=dpi,
                upscale=opt.upscale,
                side=side,
                folder=opt.templates,
                bleed=False,
                pdf=False,
                online=opt.online,
                sharpen=opt.sharpen,
                standard_frames=opt.standard_frames,
            )[0]
        with Image.open(path) as im:
            result = trimmed(im, 744 if metrics_only else 2976)
        report = audit(original, result, c)
        if metrics_only:
            return report
        return original, result, report


def visible_box(center, zoom):
    extent = 1 / max(1, min(8, zoom))

    def start(value):
        return max(0, min(1 - extent, value - extent / 2))

    x, y = map(start, center)
    return x, y, x + extent, y + extent


def detail(pic, box, size):
    source = tuple(v * pic.size[i % 2] for i, v in enumerate(box))
    return pic.resize(size, Image.Resampling.LANCZOS, box=source)
