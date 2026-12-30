"""MTG Proxy Studio's A4 geometry and vinyl correction, with streamed image objects."""

import io
import math
import shutil
import zlib
from pathlib import Path

from proxycraft.catalog import np
from PIL import Image, ImageCms, ImageOps
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject as Name,
    NumberObject as Number,
    StreamObject,
)

MM = 72 / 25.4
A4 = (210 * MM, 297 * MM)
SLOTS = 9
DUPLEX_GAP = 4


def reverse_slot(i):
    """Turn portrait A4 over its long edge. Reflect locations, never glyphs."""
    return i + 2 - 2 * (i % 3)


def slot(i, gap=0):
    """Top left corner of the trim box, millimetres from the upper left."""
    return round(10.5 - gap + (63 + gap) * (i % 3), 2), round(
        16.5 - gap + (88 + gap) * ((i % 9) // 3), 2
    )


def geometry(width, height):
    ratio = width / height
    if abs(ratio - 3264 / 4440) < 0.0025:
        scale = max(63 / (width * 2976 / 3264), 88 / (height * 4152 / 4440))
    elif abs(ratio - 63 / 88) < 0.006:
        scale = max(63 / width, 88 / height)
    else:
        raise ValueError(
            f"{width} × {height} px passen nicht zum Kartenformat 63 × 88 mm."
        )
    return width * scale, height * scale, round(25.4 / scale)


def card_pdf(path):
    doc = PdfReader(str(path))
    if doc.is_encrypted or len(doc.pages) != 1:
        raise ValueError("Für PDF-Import wird eine ungeschützte Einzelkarte benötigt.")
    page = doc.pages[0]
    if page.rotation:
        page.transfer_rotation_to_content()
    trim = page.trimbox
    w, h = float(trim.width), float(trim.height)
    if min(w, h) <= 0 or abs(63 * h / w - 88) > 0.1:
        raise ValueError("PDF ist keine Einzelkarte im Verhältnis 63 × 88 mm.")
    if page.get("/Annots") or (page.get("/Group") and page["/Group"].get("/I") == True):
        raise ValueError(
            "Einzelkarte bitte ohne Anmerkungen und isolierte Transparenz exportieren."
        )
    page.cropbox = trim
    return page


def pixel_block(im, vinyl):
    """Match the original studio's VinylOutput calculation, including alpha over black."""
    px = np.asarray(im)
    rgb = px[:, :, :3]
    if vinyl:
        r, g, b = rgb.astype(np.int16).transpose(2, 0, 1)

        def smooth(v):
            t = np.clip(v, 0.0, 1.0)
            return t * t * (3 - 2 * t)

        blend = 0.14 * smooth((b - r - 6) / 46.0) * smooth((b - g + 30) / 36.0)
        y = 0.2126 * r + 0.7152 * g + 0.0722 * b
        rgb = np.stack(
            [np.floor(v + (y - v) * blend + 0.5) for v in (r, g, b)], axis=-1
        ).astype(np.uint8)
    if px.shape[2] == 4:
        rgb = ((rgb.astype(np.uint16) * px[:, :, 3:] + 127) // 255).astype(np.uint8)
    return rgb


def square_corners(rgb, first, w, h):
    # Old rounded scans sometimes contain opaque white wedges. Only touch the
    # outer 2.8 mm if the adjacent border is black. Preserve white-border art.
    radius = round(w * 2.8 / 63)
    if not radius or (first >= radius and first + len(rgb) <= h - radius):
        return rgb
    rgb = rgb.copy()
    for block in (rgb, rgb[:, ::-1]):
        rows = np.minimum(
            np.arange(first, first + len(rgb)),
            h - 1 - np.arange(first, first + len(rgb)),
        )
        ys = np.flatnonzero(rows < radius)
        for i in ys:
            edge = block[i, :radius]
            if block[i, radius : radius + 5].max() > 68:
                continue
            dark = np.flatnonzero(edge.max(axis=1) < 70)
            if len(dark) and dark[0] > 0 and edge[0].min() > 170:
                edge[: dark[0]] = 0
    return rgb


def encode_image(
    path, spool, vinyl, check, color_transform=None, calibration=None, jpeg=0
):
    with Image.open(path) as src:
        im = ImageOps.exif_transpose(src) if src.getexif().get(274, 1) != 1 else src
        w, h = im.size
        width, height, ppi = geometry(w, h)
        mode = "RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB"
        profile = im.info.get("icc_profile")
        transform = None
        if profile:
            transform = ImageCms.buildTransformFromOpenProfiles(
                ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                ImageCms.createProfile("sRGB"),
                im.mode if im.mode in ("CMYK", "L") else mode,
                mode,
            )
        # Disk spooling bounds memory to one decoded card plus a small strip.
        compressor = zlib.compressobj(2)
        compact = Image.new("RGB", (w, h)) if jpeg else None
        with spool.open("wb") as stream:
            for top in range(0, h, 128):
                check()
                band = im.crop((0, top, w, min(h, top + 128)))
                if not transform or band.mode not in ("CMYK", "L"):
                    band = band.convert(mode)
                if transform:
                    band = ImageCms.applyTransform(band, transform)
                data = pixel_block(band, vinyl)
                if width < 64:
                    data = square_corners(data, top, w, h)
                if calibration:
                    data = calibration.colors(data)
                if color_transform is not None:
                    data = np.asarray(
                        ImageCms.applyTransform(Image.fromarray(data), color_transform)
                    )
                if compact is not None:
                    compact.paste(Image.fromarray(data), (0, top))
                    continue
                # TIFF horizontal differencing, 8-bit RGB. Lossless at native resolution.
                delta = np.empty(data.shape, np.uint8)
                delta[:, 0] = data[:, 0]
                np.subtract(data[:, 1:], data[:, :-1], out=delta[:, 1:])
                stream.write(compressor.compress(delta))
            if compact is None:
                stream.write(compressor.flush())
            else:
                compact.save(stream, format="JPEG", quality=jpeg, subsampling=0)
    return w, h, width, height, ppi


class DiskImage(StreamObject):
    def __init__(self, path, w, h):
        super().__init__()
        self.path = path
        self.update(
            {
                Name("/Type"): Name("/XObject"),
                Name("/Subtype"): Name("/Image"),
                Name("/ColorSpace"): Name("/DeviceRGB"),
                Name("/BitsPerComponent"): Number(8),
                Name("/Width"): Number(w),
                Name("/Height"): Number(h),
                Name("/Filter"): Name("/FlateDecode"),
                Name("/DecodeParms"): DictionaryObject(
                    {
                        Name("/Predictor"): Number(2),
                        Name("/Columns"): Number(w),
                        Name("/Colors"): Number(3),
                        Name("/BitsPerComponent"): Number(8),
                    }
                ),
            }
        )

        if self.path.suffix == ".jpg":
            del self[Name("/DecodeParms")]
            self[Name("/Filter")] = Name("/DCTDecode")

    def write_to_stream(self, stream, encryption_key=None):
        self[Name("/Length")] = Number(self.path.stat().st_size)
        DictionaryObject.write_to_stream(self, stream)
        stream.write(b"\nstream\n")
        with self.path.open("rb") as source:
            shutil.copyfileobj(source, stream, 1024 * 1024)
        stream.write(b"\nendstream")


def occupied(count):
    return range(count) if isinstance(count, int) else count


def cuts(count, gap):
    xs, ys = set(), set()
    for i in occupied(count):
        x, y = slot(i, gap)
        xs.update((x, round(x + 63, 2)))
        ys.update((y, round(y + 88, 2)))
    return sorted(xs), sorted(ys)


def outer_ticks(count, gap):
    """Keep the trim marks next to the occupied rows and columns, even for one card."""
    xs, ys = cuts(count, gap)
    if not xs:
        return
    for x in xs:
        for y in (ys[0] - 2.9, ys[-1] + 1.6):
            yield x, y, x, y + 1.3
    for y in ys:
        for x in (xs[0] - 2.9, xs[-1] + 1.6):
            yield x, y, x + 1.3, y


def marks(count, gap):
    lines = ["q 0.52 G 0.075 w 0 J"]
    for x0, y0, x1, y1 in outer_ticks(count, gap):
        lines.append(f"{x0:.2f} {y0:.2f} m {x1:.2f} {y1:.2f} l S")
    return lines + ["Q"]


def inner_ticks(count, gap):
    """White trim ticks in millimetres, only at actual neighbouring cards."""
    # Move the strokes out into the printed bleed as space becomes available.
    # Shared cuts use one pair of ticks. With a gutter each edge gets its own.
    outside = min(1.0, gap / 2)
    inside = 1.15 - outside
    cells = set(occupied(count))
    for i in sorted(cells):
        x, y = slot(i, gap)
        if i % 3 < 2 and i + 1 in cells:
            for edge in sorted({round(x + 63, 2), slot(i + 1, gap)[0]}):
                yield edge, y - outside, edge, y + inside
                yield edge, y + 88 - inside, edge, y + 88 + outside
        if i + 3 in cells:
            for edge in sorted({round(y + 88, 2), slot(i + 3, gap)[1]}):
                yield x - outside, edge, x + inside, edge
                yield x + 63 - inside, edge, x + 63 + outside, edge


def white_marks(count, gap):
    """Opaque vector strokes on top of all images, type and imported PDFs."""
    if len(occupied(count)) < 2:
        return b""
    width = 0.06 if 0 < gap <= 0.1 else 0.10
    lines = [f"q {MM:.10f} 0 0 {-MM:.10f} 0 {A4[1]:.9f} cm 1 G {width:.2f} w 0 J"]
    for x0, y0, x1, y1 in inner_ticks(count, gap):
        lines.append(f"{x0:.2f} {y0:.2f} m {x1:.2f} {y1:.2f} l")
    if len(lines) == 1:
        return b""
    return ("\n".join(lines) + "\nS Q\n").encode("ascii")


class SheetWriter:
    """One spool per job. A bad input never occupies a slot."""

    def __init__(
        self,
        directory,
        vinyl=True,
        check=lambda: None,
        gap=0,
        color_transform=None,
        calibration=None,
        preset="custom",
    ):
        if not 0 <= gap <= 4:
            raise ValueError("Zwischenraum muss zwischen 0 und 4 mm liegen.")
        self.gap = round(gap, 1)
        self.directory = Path(directory)
        self.color_transform = color_transform
        self.vinyl = vinyl and color_transform is None
        self.check = check
        self.items = []
        self.overlays = {}
        self.calibration = calibration
        self.jpeg = {"preview": 88, "print": 96}.get(preset, 0)

    def append(self, path, overlay=None):
        path = Path(path)
        if path.suffix.lower() == ".pdf":
            card_pdf(path)
            self.items.append((path, None))
            return None
        spool = self.directory / (
            f"{len(self.items):06}" + (".jpg" if self.jpeg else ".flate")
        )
        dims = encode_image(
            path,
            spool,
            self.vinyl,
            self.check,
            self.color_transform,
            self.calibration,
            self.jpeg,
        )
        if overlay is not None:
            self.overlays[spool] = overlay
        self.items.append((spool, dims))
        return dims[-1]

    def page(self, writer, items, back=False):
        page = writer.add_blank_page(width=A4[0], height=A4[1])
        objects = DictionaryObject()
        page[Name("/Resources")] = DictionaryObject({Name("/XObject"): objects})
        commands = [f"q {MM:.10f} 0 0 {-MM:.10f} 0 {A4[1]:.9f} cm 0 g"]
        bleed = self.gap / 2 if back else min(1, self.gap / 2)
        used = {i: item for i, item in enumerate(items) if item is not None}
        positions = {i: slot(reverse_slot(i) if back else i, self.gap) for i in used}
        for x, y in positions.values():
            commands.append(
                f"{x - bleed:.2f} {y - bleed:.2f} {63 + 2 * bleed:.2f} {88 + 2 * bleed:.2f} re f"
            )
        vectors = []
        for i, (path, dims) in used.items():
            x, y = positions[i]
            if dims is None:
                commands.append(f"q 1 g {x} {y} 63 88 re f Q")
                vectors.append((path, x, y))
                continue
            w, h, width, height, ppi = dims
            name = Name(f"/Card{i}")
            objects[name] = writer._add_object(DiskImage(path, w, h))
            commands.append(
                f"q {x - bleed:.2f} {y - bleed:.2f} {63 + 2 * bleed:.2f} {88 + 2 * bleed:.2f} re W n "
                f"{width:.8f} 0 0 {-height:.8f} {x + (63 - width) / 2:.8f} {y + 44 + height / 2:.8f} cm {name} Do Q"
            )
        if not back:
            commands.extend(marks(used.keys(), self.gap))
        commands.append("Q")
        content = DecodedStreamObject()
        content.set_data(("\n".join(commands) + "\n").encode("ascii"))
        page[Name("/Contents")] = writer._add_object(content)
        # Keep the large image disk-backed. Only the small text PDF enters
        # pypdf's page merger, using the same placement as the background.
        for i, (path, dims) in used.items():
            if path not in self.overlays:
                continue
            w, h, width, height, _ = dims
            x, y = positions[i]
            overlay = PdfReader(io.BytesIO(self.overlays[path].read_bytes())).pages[0]
            clip_x = max(0, (width - 63) / 2 - bleed) * w / width
            clip_y = max(0, (height - 88) / 2 - bleed) * h / height
            overlay.cropbox.lower_left = (clip_x, clip_y)
            overlay.cropbox.upper_right = (w - clip_x, h - clip_y)
            transform = (
                Transformation()
                .scale(width * MM / w, height * MM / h)
                .translate(
                    (x + (63 - width) / 2) * MM, (297 - y - 44 - height / 2) * MM
                )
            )
            page.merge_transformed_page(overlay, transform, expand=False)
        for path, x, y in vectors:
            card = card_pdf(path)
            box = card.trimbox
            transform = (
                Transformation()
                .translate(-float(box.left), -float(box.bottom))
                .scale(63 * MM / float(box.width), 88 * MM / float(box.height))
                .translate(x * MM, (297 - y - 88) * MM)
            )
            page.merge_transformed_page(card, transform, expand=False)
        if not back and len(used) > 1:
            ticks = DecodedStreamObject()
            ticks.set_data(white_marks(used.keys(), self.gap))
            base = page.raw_get("/Contents")
            streams = base.get_object()
            layers = ArrayObject(
                streams if isinstance(streams, ArrayObject) else [base]
            )
            layers.append(writer._add_object(ticks))
            page[Name("/Contents")] = layers
        if self.calibration:
            sx, sy, dx, dy = self.calibration.matrix(back)
            if (sx, sy, dx, dy) != (1, 1, 0, 0):
                page.add_transformation(
                    Transformation().scale(sx, sy).translate(dx * MM, dy * MM)
                )

    def save(self, path, items=None, *, reverse=None, first=0):
        items = self.items if items is None else items
        if reverse is not None and (
            len(self.items) != len(reverse.items)
            or self.items[first : first + len(items)] != items
            or self.gap != reverse.gap
            or [item is None for item in self.items]
            != [item is None for item in reverse.items]
        ):
            raise ValueError("MDFC-Seiten passen nicht zusammen.")
        if not items:
            raise ValueError("Keine druckfähige Karte.")
        if path.exists():
            raise FileExistsError(path)
        writer = PdfWriter()
        writer.add_metadata({"/Title": "ProxyCraft · 63 × 88 mm"})
        temp = path.with_suffix(".part")
        try:
            for i in range(0, len(items), SLOTS):
                self.check()
                self.page(writer, items[i : i + SLOTS])
                if reverse is not None:
                    self.check()
                    reverse.page(
                        writer,
                        reverse.items[first + i : first + min(i + SLOTS, len(items))],
                        back=True,
                    )
            with temp.open("xb") as stream:
                writer.write(stream)
            with temp.open("rb") as stream:
                doc = PdfReader(stream)
                if len(doc.pages) != math.ceil(len(items) / SLOTS) * (
                    2 if reverse is not None else 1
                ) or any(
                    abs(float(p.mediabox.width) - A4[0]) > 0.01
                    or abs(float(p.mediabox.height) - A4[1]) > 0.01
                    for p in doc.pages
                ):
                    raise ValueError("A4-Prüfung fehlgeschlagen.")
            self.check()
            temp.rename(path)
        finally:
            writer.close()
            temp.unlink(missing_ok=True)
