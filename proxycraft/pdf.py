"""Print PhotoCraft's live type at its original line breaks and glyph positions."""

import io
from functools import lru_cache

from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import DecodedStreamObject, DictionaryObject, RectangleObject
from reportlab.lib.rl_accel import escapePDF
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from proxycraft.catalog import font_path
from proxycraft.sheets import MM, DiskImage, Name, encode_image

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
    face = TTFont("PS-" + filename, str(font_path(filename)))
    pdfmetrics.registerFont(face)
    return face


def typeface(style):
    family = style["font_family"].lower()
    if family == "plantin mt pro":
        bold = style["weight"] >= 600
        if style["italic"]:
            return font_file(
                "PlantinMTProSemiBdIt.TTF" if bold else "PlantinMTProRgIt.TTF"
            )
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


def is_symbol(style):
    return style["font_family"].lower() in {"mana", "proxyglyph"}


def layout(cmd, layer, data):
    """Validate a complete layer before hiding any of its source pixels."""
    a, b, c, d, x, y = data["transform"]
    if (
        abs(b) + abs(c) > 0.0001
        or min(a, d) <= 0
        or data["orientation"] != "Horizontal"
    ):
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
            if is_symbol(style):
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
                    spans.append(
                        (current, string[first:j], xs[first:j], baseline, sx, sy, rgb)
                    )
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


def capture(rpc, dest, icon, progress, *, name_mask=None, color_transform=None):
    """Run after saving the project and PNG. Only the private session is changed."""
    doc = rpc("doc.inspect")
    w, h = doc["width"], doc["height"]
    data = io.BytesIO()
    canvas = None

    def cmd(command, **params):
        return rpc("engine.execute", command=command, params=params)

    hidden = []
    texts = 0
    skipped = []
    for layer in reversed(list(visible(doc["layers"]))):
        # Keep the rendered emblem (gradients, cut-outs, keylines) and the
        # complete mana cost, including the PSD layer effect, in the base.
        if layer["kind"] != "Type" or layer["name"] == "Mana Cost":
            continue
        info = cmd("type.info", layer=layer["id"])
        runs = info["runs"]
        if runs and all(is_symbol(r["style"]) for r in runs):
            continue
        try:
            spans = layout(cmd, layer, info)
        except ValueError as exc:
            skipped.append(f"{layer['name']} ({exc})")
            continue
        if not spans:
            continue
        if canvas is None:
            # Start with the actual card face. Otherwise ReportLab declares
            # an unused Helvetica resource before the first live glyph.
            canvas = Canvas(
                data,
                pagesize=(w, h),
                invariant=True,
                initialFontName=spans[0][0].fontName,
            )
            canvas.transform(1, 0, 0, -1, 0, h)
        if any(is_symbol(r["style"]) for r in runs):
            # Preserve inline mana at the original advances. Changing alpha
            # only, after reading all carets, keeps the paragraph layout intact.
            for run in runs:
                if not is_symbol(run["style"]) and run["end"] > run["start"]:
                    cmd(
                        "type.setStyle",
                        layer=layer["id"],
                        range=[run["start"], run["end"]],
                        color=[0, 0, 0, 0],
                    )
        else:
            hidden.append(layer["id"])
        # Live PDF type sits above the flattened artwork. Exclude the
        # foreground from just this layer, keeping every glyph selectable.
        clip_name = name_mask and layer["name"] == "Name"
        if clip_name:
            canvas.saveState()
            path = canvas.beginPath()
            path.rect(0, 0, w, h)
            path.moveTo(*name_mask[0])
            for point in name_mask[1:]:
                path.lineTo(*point)
            path.close()
            canvas.clipPath(path, stroke=0, fill=0, fillMode=0)  # even-odd
        for span in spans:
            if color_transform is not None:
                from PIL import Image, ImageCms

                pixel = Image.new(
                    "RGB", (1, 1), tuple(round(channel * 255) for channel in span[-1])
                )
                color = ImageCms.applyTransform(pixel, color_transform).getpixel((0, 0))
                span = (*span[:-1], tuple(channel / 255 for channel in color))
            write_span(canvas, *span)
        if clip_name:
            canvas.restoreState()
        texts += 1
    if canvas is not None:
        canvas.showPage()
        canvas.save()
    else:
        # A purely raster card needs an empty overlay with no type resources.
        with PdfWriter() as writer:
            writer.add_blank_page(width=w, height=h)
            writer.write(data)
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
