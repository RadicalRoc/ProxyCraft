"""Three offline single-card PDFs for testing the first sheet at actual size."""

import hashlib
from dataclasses import replace
from io import BytesIO

from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

from proxycraft.batch import Entry, Options
from proxycraft.calibration import CHIPS
from proxycraft.i18n import t
from proxycraft.media import PRESETS
from proxycraft.project import Project
from proxycraft.sheets import MM
from proxycraft.typefaces import test_print_faces

INK = "#10283b"
MUTED = "#52677a"
PAPER = "#fffcf4"
WHITE = "#ffffff"


def sample_pdf(index, title):
    stream = BytesIO()
    heading, body = test_print_faces()
    canvas = Canvas(
        stream,
        pagesize=(63 * MM, 88 * MM),
        invariant=True,
        pageCompression=1,
        initialFontName=body,
    )
    canvas.setTitle(title)
    canvas.setAuthor("ProxyCraft")
    primary = ("#076464", "#112744", "#664213")[index]
    accent = ("#83f7e9", "#35e7d4", "#ffca62")[index]

    def text(x, y, value, size=8, *, color=INK, font=body, right=False):
        size = min(
            size, size * (53 * MM) / max(0.01, canvas.stringWidth(value, font, size))
        )
        canvas.setFont(font, size)
        canvas.setFillColor(HexColor(color))
        draw = canvas.drawRightString if right else canvas.drawString
        draw(x * MM, (88 - y) * MM, value)

    def bar(x, y, w, h, color):
        canvas.setFillColor(HexColor(color))
        canvas.rect(x * MM, (88 - y - h) * MM, w * MM, h * MM, stroke=0, fill=1)

    bar(0, 0, 63, 88, PAPER)
    bar(0, 0, 63, 29, primary)
    bar(5, 6, 2.1, 2.1, accent)
    text(9, 8, "PROXYCRAFT", 7.5, font=heading, color=WHITE)
    text(58, 8, f"0{index + 1} / 03", 7.5, color=accent, right=True)
    text(5, 23, title, 23, font=heading, color=WHITE)

    if index == 0:
        text(6.5, 40, "50 mm", 14, font=heading)
        bar(6.5, 53, 50, 0.2, INK)
        for mm in range(51):
            height = 5 if mm % 10 == 0 else (3 if mm % 5 == 0 else 1.6)
            bar(6.5 + mm - 0.08, 53 - height, 0.16, height, INK)
        for mm in range(0, 51, 10):
            text(6.5 + mm - 0.8, 57.5, str(mm), 6.5, color=MUTED)
        prompt = t("Measure from 0 to 50 at 100%.", "Von 0 bis 50 bei 100 % messen.")
    elif index == 1:
        for i in range(12):
            bar(5 + i % 6 * 9, 34 + i // 6 * 9, 8.35, 8.35, CHIPS[0][i])
            bar(5 + i * 4.5, 54, 4.5, 6, CHIPS[1][i])
        prompt = t("Check the light and dark steps.", "Helle und dunkle Stufen prüfen.")
    else:
        text(5, 47, "Aa", 37, font=heading)
        text(56.5, 46, "Aa", 31, font=body, right=True, color=primary)
        for i, size in enumerate((6, 8, 10)):
            text(
                5,
                53 + 4.4 * i,
                f"{size} pt   Aa Bb 0123456789",
                size,
                font=body,
            )
        prompt = t("Compare the three sizes.", "Die drei Schriftgrößen prüfen.")

    text(5, 70, prompt, 8.4)
    bar(5, 76, 53, 0.28, primary)
    text(5, 82, "63 × 88 mm", 7.5, color=MUTED)
    text(
        58,
        82,
        t("PRINT TEST", "PROBEDRUCK"),
        7.5,
        font=heading,
        color=primary,
        right=True,
    )
    canvas.showPage()
    canvas.save()
    return stream.getvalue()


def sample_project(root, options=None, medium=""):
    """Build a reproducible local project. No network or external renderer."""
    rows = []
    for i, title in enumerate(
        (t("Scale", "Maßstab"), t("Color", "Farbe"), t("Type", "Schrift"))
    ):
        data = sample_pdf(i, title)
        folder = root / "samples" / hashlib.sha256(data).hexdigest()[:16]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{title}.pdf"
        if not path.is_file():
            with path.open("xb") as file:
                file.write(data)
        elif path.read_bytes() != data:
            raise ValueError(
                t("Sample file was modified.", "Die Beispieldatei wurde verändert.")
            )
        rows.append(Entry(path, direct=True))
    opt = replace(
        options or Options(),
        mode="ready",
        preset="print",
        gap=2,
        profile=None,
        back=None,
        split=False,
        vinyl=False,
        online=False,
        **PRESETS["print"],
    )
    return Project(tuple(rows), opt, medium=medium, name=t("Print test", "Probedruck"))
