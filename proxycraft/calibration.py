"""Two-sided A4 calibration target in the same coordinate system as the print writer."""

import os
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageCms
from reportlab.lib import colors
from reportlab.pdfgen.canvas import Canvas

from proxycraft.i18n import t
from proxycraft.media import Calibration
from proxycraft.quality import printer_transform
from proxycraft.sheets import A4, MM, pixel_block
from proxycraft.typefaces import test_print_faces

INK = "#142c40"
TEAL = "#00776f"
LIGHT = "#dce8e7"
MUTED = "#4d687b"
MARKS = ((21, 57), (189, 57), (21, 249), (189, 249), (105, 140))
CHIPS = (
    (
        "#252937",
        "#65499b",
        "#525ac0",
        "#177dc5",
        "#00a4a8",
        "#48884c",
        "#a6c45f",
        "#ead252",
        "#f4a048",
        "#d85835",
        "#ae3159",
        "#b57091",
    ),
    (
        "#000000",
        "#121212",
        "#222222",
        "#404040",
        "#606060",
        "#808080",
        "#a0a0a0",
        "#bdbdbd",
        "#d8d8d8",
        "#e8e8e8",
        "#f3f3f3",
        "#ffffff",
    ),
)


def patches(tuning, vinyl, icc):
    image = Image.new("RGB", (len(CHIPS[0]), 2))
    image.putdata([tuple(bytes.fromhex(c[1:])) for row in CHIPS for c in row])
    result = Image.fromarray(tuning.colors(pixel_block(image, vinyl and not icc)))
    if icc:
        result = ImageCms.applyTransform(result, printer_transform(icc))
    return list(
        result.get_flattened_data()
        if hasattr(result, "get_flattened_data")
        else result.getdata()
    )


def target(tuning=Calibration(), *, medium="Vinyl", vinyl=True, icc=None):
    stream = BytesIO()
    heading, body = test_print_faces()
    canvas = Canvas(stream, pagesize=A4, pageCompression=1, initialFontName=body)
    canvas.setTitle(
        t("ProxyCraft printer calibration", "ProxyCraft Druckerkalibrierung")
    )
    canvas.setAuthor("ProxyCraft")

    def text(x, y, value, size=10, bold=False, color=INK, align="left", limit=166):
        font = heading if bold else body
        value = value.encode("cp1252", "replace").decode("cp1252")
        measure = canvas.stringWidth(value, font, size)
        if measure > limit * MM:
            size *= limit * MM / measure
        canvas.setFont(font, size)
        canvas.setFillColor(colors.HexColor(color))
        draw = {
            "center": canvas.drawCentredString,
            "right": canvas.drawRightString,
        }.get(align, canvas.drawString)
        draw(x * MM, (297 - y) * MM, value)

    def line(x, y, r, b, weight=0.15, color=INK):
        canvas.setLineWidth(weight * MM)
        canvas.setStrokeColor(colors.HexColor(color))
        canvas.line(x * MM, (297 - y) * MM, r * MM, (297 - b) * MM)

    def rectangle(x, y, w, h, weight=0.14, color=INK, fill=False):
        canvas.setStrokeColor(colors.HexColor(color))
        canvas.setLineWidth(weight * MM)
        canvas.rect(
            x * MM, (297 - y - h) * MM, w * MM, h * MM, stroke=1, fill=int(fill)
        )

    def ring(x, y, r):
        canvas.setStrokeColor(colors.HexColor(TEAL))
        canvas.setLineWidth(0.16 * MM)
        canvas.circle(x * MM, (297 - y) * MM, r * MM)

    def mark(x, y, back):
        if back:
            for r in (1, 2, 3):
                ring(x, y, r)
            for k in range(-8, 9):
                size = 0.9 if k % 2 == 0 else 0.45
                line(x + k / 2, y - size, x + k / 2, y + size, 0.1, TEAL)
                line(x - size, y + k / 2, x + size, y + k / 2, 0.1, TEAL)
        else:
            line(x - 5, y, x + 5, y, 0.28, "#000000")
            line(x, y - 5, x, y + 5, 0.28, "#000000")

    def rulers():
        line(55, 78, 155, 78)
        line(47, 90, 47, 190)
        for k in range(101):
            size = 3 if not k % 10 else 1.8 if not k % 5 else 0.9
            line(55 + k, 78, 55 + k, 78 - size, 0.12)
            line(47, 90 + k, 47 - size, 90 + k, 0.12)
            if k % 10 == 0:
                text(55 + k, 73.4, str(k), 7.3, align="center")
                text(42, 91 + k, str(k), 7.3, align="right")
        text(
            105,
            84,
            t("Width   /   100 mm", "Breite   /   100 mm"),
            8,
            True,
            TEAL,
            "center",
        )
        text(
            47,
            196,
            t("Height   /   100 mm", "Höhe   /   100 mm"),
            8,
            True,
            TEAL,
            "center",
        )

    for back in (False, True):
        canvas.saveState()
        sx, sy, dx, dy = tuning.matrix(back)
        canvas.transform(sx, 0, 0, sy, dx * MM, dy * MM)
        text(16, 19, "ProxyCraft", 12, True, TEAL)
        text(
            194,
            19,
            (
                "02    /    " + t("BACK", "RÜCKSEITE")
                if back
                else "01    /    " + t("FRONT", "VORDERSEITE")
            ),
            9,
            True,
            MUTED,
            "right",
        )
        line(16, 23, 194, 23, 0.32, TEAL)
        title = (
            t("Align the reverse side", "Rückseite ausrichten")
            if back
            else t("Check print size and colour", "Druckgröße und Farbe prüfen")
        )
        text(16, 34, title, 20, True)
        text(
            16,
            42,
            t(
                "A4 portrait   /   Actual size 100%   /   Duplex, flip on long edge   /   No scaling",
                "A4 Hochformat   /   Tatsächliche Größe 100 %   /   Duplex, lange Kante   /   Keine Anpassung",
            ),
            10,
            False,
            MUTED,
        )
        for x, y in MARKS:
            mark(210 - x if back else x, y, back)
        for i, (x, y) in enumerate(MARKS[:4]):
            text(210 - x if back else x, y + 9, "ABCD"[i], 7, True, MUTED, "center")
        text(
            105,
            58,
            (
                "ICC"
                if icc
                else t("Vinyl correction", "Vinylkorrektur")
                if vinyl
                else t("No vinyl correction", "Ohne Vinylkorrektur")
            )
            + "    /    "
            + medium[:50],
            9,
            True,
            MUTED,
            "center",
            135,
        )
        rectangle(73.5, 96, 63, 88, 0.13, TEAL if back else INK)
        text(105, 106, "63 × 88 mm", 12, True, TEAL, "center")
        text(105, 112, t("Trim size", "Schnittmaß"), 8, False, MUTED, "center")
        if not back:
            rulers()
            text(
                105,
                164,
                t("Measure corner to corner", "Von Kante zu Kante messen"),
                9,
                True,
                INK,
                "center",
            )
            text(
                105,
                171,
                t(
                    "Do not cut before testing the back.",
                    "Vor der Rückseitenprüfung nicht schneiden.",
                ),
                8,
                False,
                MUTED,
                "center",
                57,
            )
            text(
                105,
                206,
                t("Colour and neutral scale", "Farben und Graustufen"),
                10,
                True,
                INK,
                "center",
            )
            for n, p in enumerate(patches(tuning, vinyl, icc)):
                x, y = 27 + 13 * (n % 12), 211 + 10 * (n // 12)
                canvas.setFillColorRGB(*(v / 255 for v in p))
                rectangle(x, y, 12.7, 9.7, 0.06, LIGHT, True)
            text(
                105,
                238,
                t(
                    "Enter the two measured 100 mm lengths in the printer settings.",
                    "Beide gemessenen 100-mm-Strecken in der Druckerkalibrierung eintragen.",
                ),
                10,
                True,
                TEAL,
                "center",
                145,
            )
            text(
                105,
                249,
                t(
                    "Use the same stock, driver settings and profile as for the cards.",
                    "Wie bei den Karten dasselbe Material, Druckerprofil und dieselben Treibereinstellungen verwenden.",
                ),
                8.5,
                False,
                MUTED,
                "center",
                144,
            )
        else:
            text(
                105,
                77,
                t(
                    "Look through the sheet from the back.",
                    "Das Blatt von hinten gegen Licht halten.",
                ),
                13,
                True,
                INK,
                "center",
            )
            text(
                105,
                85,
                t(
                    "Match letters A–D. The black crosses on the front should fall in the green rings.",
                    "Buchstaben A–D zuordnen. Die schwarzen Kreuze der Vorderseite sollen mittig in den grünen Ringen liegen.",
                ),
                9,
                False,
                MUTED,
                "center",
            )
            text(105, 133, "-Y", 8, True, TEAL, "center")
            text(105, 149, "+Y", 8, True, TEAL, "center")
            text(114, 141, "+X", 8, True, TEAL)
            text(96, 141, "-X", 8, True, TEAL, "right")
            text(
                105,
                164,
                t("Rings every 1 mm", "Ringe im Abstand von 1 mm"),
                9,
                True,
                INK,
                "center",
            )
            text(
                105,
                171,
                t("Small ticks every 0.5 mm", "Kleine Striche alle 0,5 mm"),
                8,
                False,
                MUTED,
                "center",
            )
            text(
                105,
                201,
                t(
                    "Move the rings towards the crosses",
                    "Die Ringe zu den Kreuzen verschieben",
                ),
                12,
                True,
                TEAL,
                "center",
            )
            for j, caption in enumerate(
                (
                    t(
                        "X moves right (+) or left (-). Y moves down (+) or up (-).",
                        "X verschiebt nach rechts (+) oder links (-). Y verschiebt nach unten (+) oder oben (-).",
                    ),
                    t(
                        "If the cross is 1 mm to the right of the ring centre, add +1 mm to X.",
                        "Liegt das Kreuz 1 mm rechts vom Ringmittelpunkt, bei X 1 mm addieren.",
                    ),
                    t(
                        "Check size first. Use the average offset across all five targets.",
                        "Zuerst die Größe prüfen. Den mittleren Versatz der fünf Zielmarken verwenden.",
                    ),
                    t(
                        "Print the adjusted test sheet again before printing a full deck.",
                        "Den korrigierten Testbogen erneut drucken, bevor das ganze Deck gedruckt wird.",
                    ),
                )
            ):
                text(105, 213 + j * 9, caption, 9, False, INK, "center", 141)
        line(16, 264, 194, 264, 0.22, LIGHT)
        text(
            16,
            272,
            f"X  {tuning.scale_x:g} %      Y  {tuning.scale_y:g} %        /        "
            + t("Back", "Rückseite")
            + f"    X  {tuning.back_x:+g} mm    Y  {tuning.back_y:+g} mm",
            9,
            True,
        )
        text(
            16,
            279,
            t("Brightness", "Helligkeit")
            + f"  {tuning.brightness:g} %      "
            + t("Contrast", "Kontrast")
            + f"  {tuning.contrast:g} %      "
            + t("Saturation", "Sättigung")
            + f"  {tuning.saturation:g} %",
            8.5,
            False,
            MUTED,
        )
        canvas.restoreState()
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


def write_target(path, *args, **kwargs):
    data = target(*args, **kwargs)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return path
