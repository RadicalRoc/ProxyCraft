"""Recover editable type on compatible borderless printings with white-on-dark type.

Matching uses the actual printing's ink rows, including optional reminder text.
Never guess line breaks from the card name or reuse a different edition's layout.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageFont
from photocraft_catalog import cv2, np, type_label


@dataclass
class Line:
    role: str
    text: str
    x: int
    baseline: int
    width: int
    size: float
    italic: int = -1
    font: str = ""
    color: str = "#ffffff"
    runs: list | None = None


def candidate(card):
    return (card.get("full_art") or card.get("border_color") == "borderless") and (
        "inverted" in card.get("frame_effects", [])
        and card.get("layout") == "normal"
        and not card.get("textless")
        and not card.get("_raster")
    )


@lru_cache(maxsize=3)
def font(file):
    return ImageFont.truetype(str(Path(__file__).parent / "fonts" / file), 100)


def paragraphs(c):
    rules = c.get("printed_text", c.get("oracle_text", "")).strip()
    if not rules or "{" in rules or "}" in rules:
        return
    flavor = c.get("flavor_text", "").strip()
    if flavor.startswith('"') and flavor.endswith('"'):
        flavor = "“" + flavor[1:-1] + "”"
    for variant in dict.fromkeys((rules, re.sub(r" *\([^()]+\)", "", rules).strip())):
        groups = [(s, False) for s in variant.splitlines() if s]
        if flavor:
            groups.extend((s, True) for s in flavor.splitlines() if s)
        yield groups


def wrap(groups, rows):
    """Fit complete words at one font size, respecting paragraph boundaries."""
    regular = font("PlantinMTProRg.TTF")
    italic = font("PlantinMTProRgIt.TTF")
    words = []
    for g, (s, flavor) in enumerate(groups):
        it = flavor
        for word in s.split():
            it = it or "(" in word
            f = italic if it else regular
            words.append((g, word, it, f.getlength(word) / 100, flavor))
            if ")" in word:
                it = False
    if not 0 < len(words) <= 140:
        return None
    space = regular.getlength(" ") / 100
    best = None
    for px in range(25, 42):
        states = {0: (0, [])}
        for y, width in rows:
            new = {}
            for start, (cost, lines) in states.items():
                length = 0
                for j in range(start, len(words)):
                    if words[j][0] != words[start][0]:
                        break
                    length += words[j][3] + (space if j != start else 0)
                    error = (length * px - width) / max(width, 210)
                    if error > 0.09:
                        break
                    if error < -0.09:
                        continue
                    score = cost + error**2
                    if j + 1 not in new or new[j + 1][0] > score:
                        new[j + 1] = (score, lines + [(start, j + 1)])
            states = new
        if len(words) in states:
            score, lines = states[len(words)]
            if best is None or score < best[0]:
                best = score, px, lines
    if not best or best[0] / len(rows) > 0.0017:
        return None
    score, px, lines = best
    result = []
    for i, ((a, b), (y, w)) in enumerate(zip(lines, rows)):
        segment = words[a:b]
        value = " ".join(v[1] for v in segment)
        where = next(
            (sum(len(v[1]) + 1 for v in segment[:n]) for n, v in enumerate(segment) if v[2]), -1
        )
        role = "Flavor" if segment[0][4] else "Rules"
        result.append(Line(f"{role} {i + 1:02}", value, 65, y, w, px, where))
    return score, result


def reconstruct(c, reference, dest):
    """Return no plan if a different frame, ink colour or wording fails the fit."""
    if not candidate(c):
        return None
    with Image.open(reference) as im:
        if im.height != 1040 or im.width not in (744, 745, 746):
            return None
        rgb = np.array(im.convert("RGB"))
    ink = rgb.min(2)
    bright = ink > 173
    name = c.get("printed_name") or c["name"]
    kind = type_label(c)
    special = c.get("set") == "pmei" and c.get("collector_number") == "2026-26"
    face = font("BelerenProxy-Bold.ttf")
    # Keep mana symbols, expansion symbol, border art and foil stamp untouched.
    mana = len(re.findall(r"\{[^}]+\}", c.get("mana_cost", "")))
    end = 688 - 39 * mana
    typ_end = 589 if c.get("set") in ("pmei", "lmar") else 622
    zones = [(59, 59, end, 101), (59, 595, typ_end, 635)]
    lines = []
    for role, value, (x, y, r, b), low, high in [
        ("Name", name, zones[0], 26, 36),
        ("Type", kind, zones[1], 22, 35),
    ]:
        area = bright[y:b, x:r]
        ys = np.flatnonzero(area.sum(axis=1) > max(15, area.sum(axis=1).max() * 0.39))
        if not len(ys) or not 10 <= ys[-1] - ys[0] <= 25:
            return None
        xs = np.flatnonzero(area[ys].sum(axis=0) > 1)
        if not len(xs) or xs[0] > 13:
            return None
        width = int(xs[-1] + x - 62)
        px = 100 * width / face.getlength(value)
        if not low <= px <= high:
            return None
        lines.append(Line(role, value, 63, int(ys[-1] + y + 1), width, px))
    area = bright[655:949, 60:684].copy()
    area[265:, 514:] = False
    area[280:, 246:369] = False
    on = np.flatnonzero(area.sum(axis=1) > 23)
    rows = []
    for ys in np.split(on, np.flatnonzero(np.diff(on) > 2) + 1):
        if len(ys) < 7:
            continue
        xs = np.flatnonzero(area[max(0, ys[-1] - 23) : ys[-1] + 1].sum(axis=0) > 1)
        if len(ys) > 30 or not len(xs) or xs[0] > 19:
            return None
        rows.append((int(ys[-1]) + 656, int(xs[-1]) - 1))
    if not rows or len(rows) > 10:
        return None
    if any(b[0] - a[0] < 24 for a, b in zip(rows, rows[1:])):
        return None
    matches = [result for groups in paragraphs(c) if (result := wrap(groups, rows))]
    if not matches:
        return None
    body = min(matches, key=lambda item: item[0])[1]
    lines.extend(body)
    for line in body:
        y = line.baseline
        zones.append(
            (59, max(655, y - round(0.77 * line.size)), min(685, 72 + line.width), min(y + 10, 951))
        )
    if "power" in c and "toughness" in c:
        pt = f"{c['power']}/{c['toughness']}"
        ys, xs = np.where(bright[934:975, 597:685])
        if len(xs) < 80 or not 25 <= np.ptp(ys) <= 35:
            return None
        w = int(np.ptp(xs)) + 5
        if not 35 <= 100 * w / face.getlength(pt) <= 45:
            return None
        lines.append(
            Line("Power and Toughness", pt, int(xs.min()) + 595, int(ys.max()) + 935, w, 40)
        )
        zones.append((595, 933, 684, 976))
    mask = np.zeros(ink.shape, np.uint8)
    for i, (x, y, r, b) in enumerate(zones):
        cutoff = 151 if i == 0 or y > 930 else 125
        mask[y:b, x:r] = (ink[y:b, x:r] > cutoff) * 255
    # The collector promo has a foreground element crossing the title bar.
    foreground = None
    if special:
        alpha = np.zeros_like(mask)
        cv2.fillPoly(
            alpha,
            [
                np.int32(
                    [
                        (391, 109),
                        (411, 87),
                        (421, 79),
                        (437, 72),
                        (450, 72),
                        (459, 75),
                        (466, 87),
                        (476, 109),
                    ]
                )
            ],
            255,
        )
        mask[alpha > 0] = 0
        foreground = dest / "Foreground.png"
        Image.fromarray(np.dstack((rgb, alpha))[56:111, 380:485]).save(foreground)
    mask[935:, 310:460] = 0
    mask = cv2.dilate(mask, np.ones((5, 5), np.uint8))
    clean = cv2.inpaint(rgb, mask, 5, cv2.INPAINT_TELEA)
    background = dest / "Frame.png"
    Image.fromarray(clean).save(background)
    return background, lines, foreground


def typeset(rpc, plan, width, height, ww, hh, dpi):
    background, lines, fg = plan
    with Image.open(background) as im:
        scale = ww / im.width
    left, top = (width - ww) / 2, (height - hh) / 2

    def cmd(command, **params):
        return rpc("engine.execute", command=command, params=params)

    for line in lines:
        body = line.role.startswith(("Rules", "Flavor"))
        fontname = "Plantin MT Pro" if body else "Beleren Proxy"
        info = cmd(
            "type.create",
            x=left + scale * line.x,
            y=top + scale * line.baseline,
            name=line.role,
            text=line.text,
            font=line.font or fontname,
            fontStyle="Regular" if body else "Bold",
            color=line.color,
            size=line.size * scale * 72 / dpi,
        )
        layer = info["layer"]
        if line.runs:
            cmd("type.edit", layer=layer, text=line.text, runs=line.runs)
        if line.italic >= 0:
            cmd(
                "type.setStyle",
                layer=layer,
                range=[line.italic, len(line.text)],
                fontStyle="Italic",
                italic=True,
            )
        detail = cmd("type.info", layer=layer)
        advance = detail["lines"][0]["x1"]
        stretch = line.width * scale / advance
        if not 0.82 < stretch < 1.19:
            raise ValueError(f"Schrift für {line.role} prüfen – unerwartete Laufweite.")
        cmd("type.setStyle", layer=layer, horizontalScale=100 * stretch)
        check = cmd("type.info", layer=layer)
        if abs(check["lines"][0]["x1"] - line.width * scale) > 2 or len(check["lines"]) != 1:
            raise ValueError(f"Schriftbreite für {line.role} prüfen.")
    if fg:
        rpc(
            "doc.place",
            path=str(fg),
            center=[left + scale * 432.5, top + scale * 83.5],
            scale=100 * scale,
            fit=False,
            smartObject=False,
        )
