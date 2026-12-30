"""Recover soft wraps from the chosen printing without replacing the input text."""

import io
import re
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont
from proxycraft.catalog import fetch, np
from proxycraft.pdf import font_file


@dataclass(frozen=True)
class Row:
    baseline: int
    width: int


@dataclass(frozen=True)
class Plan:
    text: str
    rows: tuple
    pixels: float
    flavor_only: bool = False


def ink_rows(pic, creature, cutoff=122, *, modal=False, punctuation=False):
    # The reference coordinate system is a 744 x 1040 trimmed Scryfall scan.
    if pic.width < 600 or abs(pic.width / pic.height - 744 / 1040) > 0.008:
        return ()
    gray = np.asarray(pic.convert("L").resize((744, 1040)))
    # Modal cards reserve the bottom line for the other face. Its dark
    # arrow and the thicker frame must not count as text or descenders.
    area = (gray[657:922, 62:681] if modal else gray[657:949, 58:687]) < cutoff
    if creature:
        area[260:, 510:] = False
    area[278:, 245:386] = False  # security stamp
    counts = area.sum(axis=1)
    on = np.flatnonzero(counts >= 10)
    rows = []
    for ys in np.split(on, np.flatnonzero(np.diff(on) > 2) + 1):
        if len(ys) < 6:
            continue
        # A closing quotation mark can be higher than every lower-case letter
        # on a short line. A complete em dash can be just one pixel high.
        columns = area[ys[0] : ys[-1] + 1].sum(axis=0)
        xs = np.flatnonzero(columns >= 2)
        if punctuation and len(xs):
            # Only extend near the word edge. Descenders of the previous
            # paragraph can otherwise double the width of a short attribution.
            stop = xs[-1] + 55
            if ys[-1] - ys[0] < 20:
                above = area[max(0, ys[0] - 8) : ys[-1] + 1, :stop]
                xs = np.flatnonzero(above.sum(axis=0) >= 2)
            ink = np.flatnonzero(columns[:stop])
            for stroke in np.split(ink, np.flatnonzero(np.diff(ink) > 1) + 1):
                if len(stroke) >= 22:
                    xs = np.union1d(xs, stroke)
        if not len(xs) or len(ys) > 36 or xs[0] > 56:
            return ()
        # Ignore descenders and the faint edge of a mana disc.
        solid = ys[counts[ys] >= max(10, counts[ys].max() * 0.32)]
        y = int(solid[-1]) + 658
        if rows and y - rows[-1].baseline < 21:
            return ()
        rows.append(Row(y, int(xs[-1] - (xs[0] if xs[0] < 38 else 8)) + 4))
    return tuple(rows) if len(rows) <= 11 else ()


def measures(text, runs):
    regular = font_file("PlantinMTProRg.TTF")
    italic = font_file("PlantinMTProRgIt.TTF")
    glyph = font_file("Proxyglyph.ttf")
    fonts = [regular] * len(text)
    for match in re.finditer(r"\([^()]+\)", text):
        fonts[match.start() : match.end()] = [italic] * len(match[0])
    for run in runs:
        first, last = run["start"], run["end"]
        font = (
            glyph
            if run.get("font") == "Proxyglyph"
            else italic
            if run.get("italic")
            else regular
        )
        fonts[first:last] = [font] * (last - first)
    advances = [0.0]
    for font, char in zip(fonts, text):
        advances.append(
            advances[-1] + (0 if char == "\n" else font.stringWidth(char, 1))
        )
    return advances


def match_lines(text, runs, rows):
    """Match whole words to the measured widths. Keep all explicit paragraph breaks."""
    words = list(re.finditer(r"\S+", text))
    if not rows or not len(rows) <= len(words) <= 170 or len(text) > 1400:
        return None
    if text.strip() != text or re.search(r"\s{2,}", text):
        return None
    advances = measures(text, runs)
    total = advances[-1] - (len(rows) - 1 - text.count("\n")) * 0.24
    if total <= 0 or len(rows) < text.count("\n") + 1:
        return None
    size = sum(row.width for row in rows) / total
    # Very short Oracle aliases can mimic a plausible wrap at a font
    # size too large for the actual printed baseline spacing.
    pitch = min((b.baseline - a.baseline for a, b in zip(rows, rows[1:])), default=size)
    if not 22 <= size <= 42 or pitch < size * 0.85:
        return None
    states = {0: (0.0, ())}
    for i, row in enumerate(rows):
        new = {}
        for start, (cost, breaks) in states.items():
            for j in range(start, len(words) - (len(rows) - i - 1)):
                if j > start and text[words[j].start() - 1] == "\n":
                    break
                width = (
                    advances[words[j].end()] - advances[words[start].start()]
                ) * size
                error = (width - row.width) / max(200, row.width)
                if error > 0.105:
                    break
                if error < -0.105:
                    continue
                score = cost + error**2
                if j + 1 not in new or score < new[j + 1][0]:
                    new[j + 1] = (score, breaks + (words[j].end(),))
        states = new
    if len(words) not in states:
        return None
    score, breaks = states[len(words)]
    if score / len(rows) > 0.0016:
        return None
    result = list(text)
    for pos in breaks[:-1]:
        result[pos] = "\n"
    return Plan("".join(result), rows, size)


def printing_plan(card, text, runs, *, exact=False):
    urls = card.get("image_uris", {})
    url = urls.get("png") or urls.get("large")
    if not url or card.get("_custom_text") or card.get("frame") != "2015":
        return None
    try:
        data = fetch(url, "png", 30 * 86400)
        with Image.open(io.BytesIO(data)) as pic:
            samples = []
            for cutoff, punctuation in (
                (122, False),
                (84, False),
                (122, True),
                (84, True),
            ):
                rows = ink_rows(
                    pic,
                    "power" in card,
                    cutoff,
                    modal=card.get("layout") == "modal_dfc",
                    punctuation=punctuation,
                )
                if not rows or sum(row.width > 617 for row in rows) > len(rows) / 2:
                    continue
                plan = (
                    match_lines(text, runs, rows)
                    if exact
                    else recover(text, runs, rows, card)
                )
                if plan:
                    return plan
                samples.append(rows)
            if exact:
                return None
            for rows in samples:
                plan = flavor_plan(card, text, rows)
                if plan:
                    return plan
            return None
    except (OSError, ValueError):
        return None


def flavor_plan(card, text, rows):
    """Match only the suffix if the Oracle wording differs from the printing."""
    flavor = card.get("flavor_text", "")
    if not flavor or not text.endswith("\n" + flavor):
        return None
    gaps = [
        i for i in range(1, len(rows)) if rows[i].baseline - rows[i - 1].baseline >= 53
    ]
    if len(gaps) != 1:
        return None
    plan = match_lines(
        flavor, [dict(start=0, end=len(flavor), italic=True)], rows[gaps[0] :]
    )
    if plan and plan.pixels >= 26:
        return Plan(text[: -len(flavor)] + plan.text, plan.rows, plan.pixels, True)
    return None


def recover(text, runs, rows, card):
    plan = match_lines(text, runs, rows)
    if plan or not rows or card.get("lang") != "en" or card.get("printed_text"):
        return plan
    # Some older printings use the full name instead of a short name or
    # "this creature". Only use it to measure. Never change the input wording.
    name = card.get("name", "")
    if not name:
        return None
    short = name.partition(",")[0]
    for term in (
        short if short != name else "",
        "this creature",
        "this artifact",
        "this enchantment",
    ):
        if not term:
            continue
        match = re.search(r"\b" + re.escape(term) + r"\b", text, re.I)
        if not match or any(r["start"] <= match.start() < r["end"] for r in runs):
            continue
        a, b = match.span()
        if text[a:].startswith(name):
            continue
        delta = len(name) - (b - a)
        shifted = [
            dict(r, start=r["start"] + delta, end=r["end"] + delta)
            if r["start"] >= b
            else r
            for r in runs
        ]
        plan = match_lines(text[:a] + name + text[b:], shifted, rows)
        if plan and plan.text[a : a + len(name)] == name:
            return Plan(
                plan.text[:a] + text[a:b] + plan.text[a + len(name) :],
                rows,
                plan.pixels,
            )
    return None


def headline_fit(reference, info, kind, cmd, layer):
    """Match the Beleren outline against the actual printed title or type line.
    Coordinates below are in the 744 x 1040 trimmed reference, not PSD pixels.
    """
    from proxycraft.catalog import font_path, cv2

    if len(info["lines"]) != 1 or len(info["runs"]) != 1 or len(info["text"]) < 3:
        return None
    style = info["runs"][0]["style"]
    if style["font_family"].lower() != "beleren proxy" or style["italic"]:
        return None
    a, b, c, d, x, y = info["transform"]
    if b or c or a <= 0 or d <= 0 or not info["text"].strip():
        return None
    baseline = (y + d * info["lines"][0]["baseline"] - 144) / 4
    left, top, right, bottom = info["bounds"]
    start = (left - 144) / 4
    w = (right - left) / 4
    h = (bottom - top) / 4
    if not (
        (55 <= start <= 70 or (kind == "name" and 113 <= start <= 129))
        and 36 <= w <= 630
        and 14 <= h <= 48
        and abs(baseline - (92 if kind == "name" else 626)) <= 9
    ):
        return None
    # Use PhotoCraft's shaped positions, including kerning. The default
    # Pillow layout engine on Windows may not have HarfBuzz available.
    font = ImageFont.truetype(
        str(font_path("BelerenProxy-Bold.ttf")),
        round(style["size_pt"] * info["pxPerPt"] * d * style["vertical_scale"]),
    )

    mask = Image.new("L", (round(4 * w) + 120, round(4 * h) + 90))
    draw = ImageDraw.Draw(mask)
    ratio = a * style["horizontal_scale"] / (d * style["vertical_scale"])
    for i, char in enumerate(info["text"]):
        caret = cmd("type.caret", layer=layer, index=i)["segment"][0][0]
        draw.text(
            (40 + (caret - left) / ratio, 40 + y - top),
            char,
            font=font,
            fill=255,
            anchor="ls",
        )
    if not mask.getbbox():
        return None
    mask = np.array(mask.crop(mask.getbbox()))

    def match(width, height):
        model = cv2.resize(mask, (width, height), interpolation=cv2.INTER_AREA)
        x0 = round(start) - 7
        y0 = round((top - 144) / 4) - 8
        window = reference[y0 : y0 + height + 15, x0 : x0 + width + 15]
        score = cv2.matchTemplate(window, model, cv2.TM_CCOEFF_NORMED)
        _, quality, _, (u, v) = cv2.minMaxLoc(score)
        return quality, width, height, u + x0, v + y0

    best = max(match(n, round(h)) for n in range(round(w * 0.94), round(w * 1.06) + 1))
    best = max(match(best[1], n) for n in range(round(h * 0.93), round(h * 1.08) + 1))
    quality, width, height, u, v = best
    if quality < 0.76 or abs(u - start) > 5 or abs(v - (top - 144) / 4) > 6:
        return None
    return width / w, height / h, u, v


def fit_headline(cmd, layer, info, card, kind, limit):
    if card.get("_custom_text") or card.get("frame") != "2015":
        return False
    urls = card.get("image_uris", {})
    url = urls.get("png") or urls.get("large")
    if not url:
        return False
    try:
        with Image.open(io.BytesIO(fetch(url, "png", 30 * 86400))) as pic:
            if pic.width < 600 or abs(pic.width / pic.height - 744 / 1040) > 0.008:
                return False
            gray = np.asarray(pic.convert("L").resize((744, 1040)))
            ref = (
                gray
                if card.get("layout") == "modal_dfc" and card.get("_side")
                else 255 - gray
            )
        fit = headline_fit(ref, info, kind, cmd, layer)
    except (OSError, ValueError):
        return False
    if not fit:
        return False
    sx, sy, u, v = fit
    style = info["runs"][0]["style"]
    h = style["horizontal_scale"] * 100
    vertical = style["vertical_scale"] * 100
    cmd(
        "type.setStyle",
        layer=layer,
        horizontalScale=h * sx,
        verticalScale=vertical * sy,
    )
    new = cmd("type.info", layer=layer)
    x0, y0, x1, y1 = new["bounds"]
    dx = round(144 + 4 * u - x0)
    dy = round(144 + 4 * v - y0)
    if x1 + dx > limit or len(new["lines"]) != 1 or abs(dx) > 24 or abs(dy) > 30:
        cmd("type.setStyle", layer=layer, horizontalScale=h, verticalScale=vertical)
        return False
    cmd("type.edit", layer=layer, move=[dx, dy])
    return True


def apply_plan(cmd, body, plan, runs, box, creature):
    """Use one editable paragraph layer. Never change characters or run offsets."""
    text = plan.text
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    bx, by, bw, bh = box
    rows = plan.rows
    # At native template resolution the trim starts near (144,144).
    # One pixel in the 744px printing corresponds to four document pixels.
    info = cmd("type.edit", layer=body, text=text, runs=runs)
    for match in re.finditer(r"\([^()]+\)", text):
        if not any(r["start"] < match.end() and r["end"] > match.start() for r in runs):
            cmd(
                "type.setStyle",
                layer=body,
                range=list(match.span()),
                fontStyle="Italic",
                italic=True,
            )
    gaps = [b.baseline - a.baseline for a, b in zip(rows, rows[1:])]
    lead = min([round(plan.pixels)] + gaps)
    points = 4 / (info["pxPerPt"] * info["transform"][3])
    size = min(9.2, plan.pixels * points)
    cmd("type.setStyle", layer=body, spaceBefore=0, leading=lead * points, size=size)
    for start, gap in zip(starts[1:], gaps):
        if gap > lead:
            cmd(
                "type.setStyle",
                layer=body,
                range=[start, start + 1],
                spaceBefore=(gap - lead) * points,
            )
    for scale in (100, 98, 96, 94, 92, 90, 87):
        cmd("type.setStyle", layer=body, horizontalScale=scale)
        info = cmd("type.info", layer=body)
        lines = info["lines"]
        if [l["start"] for l in lines] != starts or lines[-1]["end"] != len(text):
            continue
        a, _, _, d, x, y = info["transform"]
        # Refine the average advance from the actual shaped lines. Ignore
        # short lines and outliers (mana, Oracle substitutions, P/T cutouts).
        ratios = [
            (row.width - 3) * 4 / (a * (line["x1"] - line["x0"]))
            for row, line in zip(rows, lines)
            if row.width > 300 and line["x1"] - line["x0"] > 0
        ]
        if len(ratios) >= 2 and scale == 100:
            factor = float(np.median(ratios))
            if 0.97 <= factor <= 1.03 and abs(factor - 1) > 0.004:
                cmd("type.setStyle", layer=body, horizontalScale=100 * factor)
                adjusted = cmd("type.info", layer=body)
                trial = adjusted["lines"]
                if (
                    [l["start"] for l in trial] == starts
                    and trial[-1]["end"] == len(text)
                    and adjusted["bounds"][2] - adjusted["bounds"][0] <= bw - 42
                ):
                    info, lines = adjusted, trial
                else:
                    cmd("type.setStyle", layer=body, horizontalScale=scale)
        x0, y0, x1, y1 = info["bounds"]
        dx = round(144 + 4 * 65 - x - a * lines[0]["x0"])
        # The 88 mm trim starts at y=141.5. ink_rows includes the
        # antialiased edge below the visual baseline in a 1040 px scan.
        dy = round(
            141.5
            + 4157 / 1040 * (rows[0].baseline - 0.5)
            - y
            - d * lines[0]["baseline"]
        )
        dx = min(dx, round(bx + bw - 36 - x1))
        if x0 + dx < bx + 6 or y1 - y0 > bh - 28:
            continue
        dy = min(dy, round(by + bh - 18 - y1))
        if creature:
            for line in lines:
                if x + dx + a * line["x1"] > 2420:
                    dy = min(
                        dy, round(3828 - y - d * (line["baseline"] + line["descent"]))
                    )
        if y0 + dy < by + 10:
            dy = round(by + 10 - y0)
        if creature and any(
            y + dy + d * (line["baseline"] + line["descent"]) > 3830
            and x + dx + a * line["x1"] > 2420
            for line in lines
        ):
            continue
        cmd("type.edit", layer=body, move=[dx, dy])
        return True
    cmd(
        "type.setStyle",
        layer=body,
        horizontalScale=100,
        spaceBefore=2.38,
        size=9,
        leading=9,
        fontStyle="Regular",
        italic=False,
    )
    return False
