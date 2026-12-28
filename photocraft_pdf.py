"""Print PhotoCraft's live type at its original line breaks and glyph positions."""

import io
from functools import lru_cache

from PIL import Image
from photocraft_catalog import ROOT, cv2, np
from photocraft_sheets import DiskImage, MM, Name, encode_image
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import DecodedStreamObject, DictionaryObject, RectangleObject
from reportlab.lib.rl_accel import escapePDF
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

FONTS = {
    "beleren proxy": "BelerenProxy-Bold.ttf",
    "beleren small caps": "Beleren Small Caps.ttf",
    "gotham": "Gotham-Medium.otf",
    "proxyglyph": "Proxyglyph.ttf",
    "matrix": "Matrix-Bold.ttf",
    "magic:the gathering": "MagictheGathering.TTF",
    "magic: the gathering": "MagictheGathering.TTF",
    "mana": "mana.ttf",
}


@lru_cache(maxsize=24)
def font_file(filename):
    face = TTFont("PS-" + filename, str(ROOT / "fonts" / filename))
    pdfmetrics.registerFont(face)
    return face


def typeface(style):
    family = style["font_family"].lower()
    if family == "plantin mt pro":
        bold = style["weight"] >= 600
        if style["italic"]:
            return font_file("PlantinMTProSemiBdIt.TTF" if bold else "PlantinMTProRgIt.TTF")
        return font_file("PlantinMTProBold.TTF" if bold else "PlantinMTProRg.TTF")
    if family not in FONTS:
        raise ValueError(f"Schrift {family}")
    return font_file(FONTS[family])


def visible(layers):
    for layer in layers:
        if not layer["visible"] or not layer["opacity"]:
            continue
        if layer["kind"] == "Group":
            yield from visible(layer["children"])
        else:
            yield layer


def layout(cmd, layer):
    """Validate a complete layer before hiding any of its source pixels."""
    data = cmd("type.info", layer=layer["id"])
    a, b, c, d, x, y = data["transform"]
    if abs(b) + abs(c) > 0.0001 or min(a, d) <= 0 or data["orientation"] != "Horizontal":
        raise ValueError("gedrehte Schrift")
    unit = data["pxPerPt"]
    spans = []
    for line in data["lines"]:
        for run in data["runs"]:
            lo = max(run["start"], line["start"])
            hi = min(run["end"], line["end"])
            if hi <= lo:
                continue
            style = run["style"]
            string = data["text"][lo:hi].rstrip("\r\n")
            if not string.strip():
                continue
            font = typeface(style)
            faces = []
            for ch in string:
                selected = font
                if not font.face.charToGlyph.get(ord(ch)):
                    # Preserve the spelling of artist credits (e.g. Šukys).
                    # Leave the layer intact if no suitable glyph exists.
                    if layer["name"] != "Artist":
                        raise ValueError("fehlendes Schriftzeichen")
                    for filename in ("BelerenProxy-Bold.ttf", "Gotham-Medium.otf"):
                        selected = font_file(filename)
                        if selected.face.charToGlyph.get(ord(ch)):
                            break
                    else:
                        raise ValueError("fehlendes Schriftzeichen")
                faces.append(selected)
            size = style["size_pt"] * unit
            sx = size * a * style["horizontal_scale"]
            sy = size * d * style["vertical_scale"]
            baseline = y + d * (line["baseline"] - style["baseline_shift_pt"] * unit)
            rgb = style["color"]["c"][:3]
            # Query actual advances, including kerning, overprinted mana glyphs
            # and tracking. Wrapped lines share a caret at the break.
            xs = [
                x + a * line["x0"]
                if i == line["start"]
                else cmd("type.caret", layer=layer["id"], index=i)["segment"][0][0]
                for i in range(lo, lo + len(string))
            ]
            first = 0
            for j, current in enumerate(faces, 1):
                if j == len(faces) or faces[j] is not current:
                    spans.append((current, string[first:j], xs[first:j], baseline, sx, sy, rgb))
                    first = j
    return spans


def write_span(canvas, font, string, xs, baseline, sx, sy, rgb):
    # One PDF text array per styled span, with ToUnicode via ReportLab's
    # dynamic TrueType subsets. TJ corrections are in thousandths of an em.
    canvas.setFillColorRGB(*rgb)
    offset = 0
    for subset, encoded in font.splitString(string, canvas._doc):
        name = font.getSubsetInternalName(subset, canvas._doc)
        commands = []
        first = 0
        residual = 0
        for j in range(len(encoded) - 1):
            k = j + offset
            actual = (xs[k + 1] - xs[k]) * 1000 / sx
            residual += font.stringWidth(string[k], 1000) - actual
            if abs(residual) >= 0.5:
                delta = round(residual)
                commands.append(f"({escapePDF(encoded[first : j + 1])}) {delta}")
                first = j + 1
                residual -= delta
        commands.append(f"({escapePDF(encoded[first:])})")
        canvas.addLiteral(
            f"BT {name} {sy:.6f} Tf {sx / sy:.8f} 0 0 -1 {xs[offset]:.5f} {baseline:.5f} Tm "
            f"[{' '.join(commands)}] TJ ET"
        )
        offset += len(encoded)


def trace_symbol(canvas, file, bounds):
    """Trace the final, cropped rarity emblem, including cut-outs and keylines."""
    with Image.open(file) as im:
        src = np.asarray(im.convert("RGBA"))
    x, y, w, h = bounds
    height, width = src.shape[:2]
    opaque = src[:, :, 3] >= 128
    if not opaque.any():
        return False
    rgb = src[:, :, :3]
    # The silhouette goes underneath all inks so adjacent shapes share no
    # unpainted hairlines. Keep tiny antialiasing fringes out of the palette.
    palette, counts = np.unique(rgb[opaque].reshape(-1, 3), axis=0, return_counts=True)
    colors = palette[counts.argsort()[::-1][:12]]

    def paint(mask, color):
        outlines, _ = cv2.findContours(
            mask.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE
        )
        path = canvas.beginPath()
        for outline in outlines:
            if len(outline) < 3:
                continue
            for i, (px, py) in enumerate(cv2.approxPolyDP(outline, 0.65, True)[:, 0]):
                point = x + w * (px + 0.5) / width, y + h * (py + 0.5) / height
                (path.lineTo if i else path.moveTo)(*point)
            path.close()
        canvas.setFillColorRGB(*(color / 255))
        canvas.drawPath(path, fill=1, stroke=0, fillMode=0)

    # Do not posterize a continuous-tone symbol.
    if sum(sorted(counts, reverse=True)[:12]) < 0.8 * opaque.sum():
        return False
    paint(opaque, colors[0])
    for color in colors[1:]:
        mask = opaque & np.all(rgb == color, axis=2)
        if mask.sum() > 0.001 * opaque.sum():
            paint(mask, color)
    return True


def capture(rpc, dest, icon, progress):
    """Run after saving the project and PNG. Only the private session is changed."""
    doc = rpc("doc.inspect")
    w, h = doc["width"], doc["height"]
    data = io.BytesIO()
    canvas = Canvas(data, pagesize=(w, h), invariant=True)
    canvas.transform(1, 0, 0, -1, 0, h)

    def cmd(command, **params):
        return rpc("engine.execute", command=command, params=params)

    hidden = []
    texts = 0
    skipped = []
    for layer in reversed(list(visible(doc["layers"]))):
        if layer["kind"] == "Type":
            try:
                spans = layout(cmd, layer)
            except ValueError as exc:
                skipped.append(f"{layer['name']} ({exc})")
                continue
            if not spans:
                continue
            for span in spans:
                write_span(canvas, *span)
            texts += 1
        elif icon and layer["name"] == icon.stem:
            if not trace_symbol(canvas, icon, layer["bounds"]):
                continue
        else:
            continue
        hidden.append(layer["id"])
    canvas.showPage()
    canvas.save()
    if skipped:
        progress("Im PDF gerastert · " + ", ".join(skipped))
    if texts:
        progress(f"Hybrid-PDF · {texts} Textebenen")
    else:
        progress("PDF · Schrift bereits gerastert")
    if hidden:
        cmd("layer.setProps", layers=hidden, visible=False)
    background = dest / "print-base.png"
    rpc("doc.save", path=str(background))
    return background, data.getvalue()


def save_card(path, background, overlay):
    """One print-ready PDF. TrimBox stays 63 × 88 mm even with bleed."""
    spool = background.with_suffix(".flate")
    w, h, width, height, _ = encode_image(background, spool, False, lambda: None)
    if width < 64:
        width, height = 63, 88
    W, H = width * MM, height * MM
    writer = PdfWriter()
    page = writer.add_blank_page(width=W, height=H)
    page.trimbox = RectangleObject(
        ((W - 63 * MM) / 2, (H - 88 * MM) / 2, (W + 63 * MM) / 2, (H + 88 * MM) / 2)
    )
    image = writer._add_object(DiskImage(spool, w, h))
    page[Name("/Resources")] = DictionaryObject(
        {Name("/XObject"): DictionaryObject({Name("/Card"): image})}
    )
    content = DecodedStreamObject()
    content.set_data(f"q {W:.8f} 0 0 {H:.8f} 0 0 cm /Card Do Q\n".encode("ascii"))
    page[Name("/Contents")] = writer._add_object(content)
    page.merge_transformed_page(
        PdfReader(io.BytesIO(overlay)).pages[0], Transformation().scale(W / w, H / h)
    )
    with path.open("xb") as f:
        writer.write(f)
    writer.close()
