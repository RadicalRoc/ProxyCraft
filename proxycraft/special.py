"""Rebuild measured special frames. Reject unknown geometry before placing any layer."""

import re
from PIL import Image
from proxycraft.catalog import cv2, np, type_label
from proxycraft.fullart import Line
from proxycraft.wrap import Row, match_lines


def rebuild(card, reference, dest, style):
    with Image.open(reference) as source:
        if source.height != 1040 or not 744 <= source.width <= 746:
            return None
        image = source.convert("RGB").resize((744, 1040))
    rgb = np.array(image)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    mask = np.zeros_like(gray)
    lines = []
    error = "Kein sicherer Neusatz für diese Ausgabe. Bitte eine andere Edition wählen."

    def read(box, white=False, cutoff=120):
        x, y, r, b = box
        area = gray[y:b, x:r]
        ink = area > 168 if white else area < cutoff
        mask[y:b, x:r] |= (area > 130 if white else area < 158).astype(np.uint8) * 255
        return ink

    def label(role, value, box, baseline, size, font="Beleren Proxy", white=False):
        x, y, r, b = box
        if role == "Type" and y == 859:
            # Halftone scans can have isolated dark dots everywhere. The
            # rightmost area belongs to the set symbol, not the type line.
            area = cv2.GaussianBlur(gray[y:b, x:r], (3, 3), 0.94)
            ink = area < min(118, np.median(area) * 0.68)
            mask[y:b, x:r] |= ink.astype(np.uint8) * 255
        else:
            ink = read(box, white)
        xs = np.flatnonzero(ink.sum(0) >= 2)
        ys = np.flatnonzero(ink.sum(1) >= 4)
        if not len(xs) or not len(ys) or not 13 <= np.ptp(ys) <= 41:
            raise ValueError(error)
        width = int(np.ptp(xs)) + 3
        if not 0.19 < width / (size * len(value)) < 1.15:
            raise ValueError(error)
        lines.append(
            Line(
                role,
                value,
                x + int(xs[0]) - 1,
                baseline,
                width,
                size,
                font=font,
                color="#ffffff" if white else "#171415",
            )
        )

    def block(value, box, role="Rules", centered=False):
        x, y, r, b = box
        text, runs = style(value)
        if role == "Flavor":
            runs = [dict(start=0, end=len(text), italic=True, fontStyle="Italic")]
        area = read(box)
        counts = area.sum(1)
        on = np.flatnonzero(counts >= 5)
        rows = []
        positions = []
        for ys in np.split(on, np.flatnonzero(np.diff(on) > 2) + 1):
            if len(ys) < 6:
                continue
            solid = ys[counts[ys] >= max(5, counts[ys].max() * 0.32)]
            xs = np.flatnonzero(area[ys[0] : ys[-1] + 1].sum(0) >= 2)
            if not len(xs) or len(ys) > 38:
                raise ValueError(error)
            # A fine em dash can be only one pixel high.
            if text.find("—") >= 0:
                xs = np.flatnonzero(area[ys[0] : ys[-1] + 1].sum(0) >= 1)
            start = int(xs[0])
            if not centered and start < 19:
                start = 2 if x == 378 else 6
            rows.append(Row(int(y + solid[-1] + 1), int(xs[-1]) - start + 3))
            positions.append(x + start)
        plan = match_lines(text, runs, rows)
        if not plan:
            raise ValueError(error + " (" + role + ")")
        pos = 0
        for part, row, left in zip(
            plan.text.splitlines(), rows, positions, strict=True
        ):
            end = pos + len(part)
            spans = [
                dict(s, start=max(0, s["start"] - pos), end=min(end, s["end"]) - pos)
                for s in runs
                if s["start"] < end and s["end"] > pos
            ]
            lines.append(
                Line(
                    f"{role} {len(lines)}",
                    part,
                    left,
                    row.baseline,
                    row.width,
                    plan.pixels,
                    font="Plantin MT Pro",
                    color="#171415",
                    runs=spans,
                )
            )
            pos = end + 1

    layout = card.get("layout")
    name = card.get("printed_name") or card["name"]
    kind = type_label(card)
    rules = card.get("printed_text", card.get("oracle_text", "")).strip()
    flavor = card.get("flavor_text", "").strip()
    pt = "power" in card and "toughness" in card
    edition = (card.get("set"), card.get("collector_number"))
    original = (
        card.get("lang") == "en"
        and not card.get("printed_text")
        and not card.get("_custom_text")
    )
    mana = len(re.findall(r"\{[^}]+\}", card.get("mana_cost", "")))
    if layout == "token" and not card.get("full_art") and not mana:
        # The dark and light token plaques use opposite ink colours.
        white = np.median(gray[64:93, 204:540]) < 150
        label("Name", name, (139, 59, 605, 102), 94, 43, "Beleren Small Caps", white)
        if original and edition == ("ttrc", "1"):
            rules = "This token can be used to represent a copy of something else."
        if rules or flavor:
            label("Type", kind, (59, 707, 583, 751), 741, 35)
            aperture = (31, 122, 713, 690)
            if rules:
                block(
                    rules,
                    (60, 776, 683, 869 if flavor else 924),
                    "Flavor" if edition == ("ttrc", "1") else "Rules",
                    edition == ("ttrc", "1"),
                )
            if flavor:
                # With no rules the entire box belongs to the quotation and attribution.
                if original:
                    flavor = re.sub(r'"([^"\n]+)"', r"“\1”", flavor)
                block(flavor, (60, 886 if rules else 775, 683, 933), "Flavor")
        else:
            label("Type", kind, (58, 859, 608, 901), 889, 35)
            aperture = (31, 122, 713, 839)
    elif layout == "class" and len(rules.splitlines()) == 6 and not flavor and not pt:
        aperture = (58, 118, 370, 870)
        label("Name", name, (59, 58, 684 - 39 * mana, 102), 93, 40)
        label("Type", kind, (59, 884, 615, 923), 917, 35)
        reminder, first, cost2, second, cost3, third = rules.splitlines()
        for value, top, end in [
            (reminder, 127, 201),
            (first, 214, 348),
            (second, 421, 565),
            (third, 636, 860),
        ]:
            block(value, (378, top, 681, end))
        for cost, level, baseline in [(cost2, 2, 398), (cost3, 3, 611)]:
            price, _, title = cost.partition(": ")
            if title != f"Level {level}" or not re.fullmatch(
                r"(\{[^}]+\}){1,4}", price
            ):
                raise ValueError(error)
            # Keep the original cost discs and divider, rebuild the level caption.
            label(
                f"Level {level}",
                title,
                (563, baseline - 24, 681, baseline + 4),
                baseline,
                30,
                "Plantin MT Pro",
            )
    elif layout == "normal" and edition == ("rav", "217") and original:
        label("Name", name, (61, 62, 555, 108), 99, 40, "Matrix")
        label("Type", kind, (67, 596, 615, 632), 627, 34, "Matrix")
        aperture = (63, 124, 676, 574)
        rules = (
            rules.replace("their hand", "his or her hand")
            .replace("mana value", "converted mana cost")
            .replace(
                ", then shuffle. Transmute only",
                ". Then shuffle your library. Play only",
            )
        )
        block(rules, (69, 660, 671, 925))
    elif (
        layout == "normal"
        and card.get("frame") == "2015"
        and set(card.get("frame_effects", [])) == {"enchantment"}
        and not card.get("full_art")
        and card.get("border_color") == "black"
        and rules
    ):
        label("Name", name, (60, 57, 684 - 39 * mana, 103), 94, 40)
        label("Type", kind, (60, 593, 606, 635), 624, 35)
        aperture = (58, 118, 686, 575)
        if original and edition == ("dsk", "136"):
            rules = rules.replace("this creature", name).replace("This creature", name)
        if flavor:
            # Only split at a verified blank band around the printed divider.
            if edition != ("tdc", "194"):
                raise ValueError(error)
            block(rules, (59, 657, 682, 837))
            block(flavor, (59, 851, 682, 928), "Flavor")
        else:
            block(rules, (59, 655, 682, 929 if pt else 937))
    else:
        return None
    if pt:
        label(
            "Power and Toughness",
            f"{card['power']}/{card['toughness']}",
            (598, 937, 682, 974),
            967,
            40,
        )
    cleaned = cv2.inpaint(
        rgb, cv2.dilate(mask, np.ones((5, 5), np.uint8)), 5, cv2.INPAINT_TELEA
    )
    x, y, r, b = aperture
    extracted = dest / "Artwork-crop.png"
    image.crop(aperture).save(extracted)
    cleaned[y + 1 : b - 1, x + 1 : r - 1] = 0
    background = dest / "Frame.png"
    Image.fromarray(cleaned).save(background)
    return (
        (background, lines, None),
        extracted,
        (x / 744, y / 1040, (r - x) / 744, (b - y) / 1040),
    )
