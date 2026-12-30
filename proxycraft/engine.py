"""PhotoCraft stdio adapter for Proxyshop templates. No Adobe runtime needed."""

import json
import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from proxycraft.catalog import (
    SETTINGS,
    face,
    locate,
    standard_frame,
    template_spec,
    type_label,
)
from proxycraft.assets import UPSCALE_MODES, art_window, artwork, reference, symbol
from proxycraft.fullart import reconstruct, typeset, footer
from proxycraft.quality import finish_art
from proxycraft.psd import compact

from proxycraft.frames.mtg import mana_symbol_map, non_italics_abilities
from proxycraft.frames.frame_logic import get_frame_details

ROOT = Path(__file__).resolve().parents[1]


def find_cli():
    """Prefer explicit choices, then check current and older Windows installers."""
    configured = os.environ.get("PHOTOCRAFT_CLI") or SETTINGS.get("cli")
    if configured:
        return configured
    programs = Path(os.getenv("ProgramFiles", "C:/Program Files"))
    local = Path(os.getenv("LOCALAPPDATA", Path.home())) / "Programs"
    for folder in (local, programs):
        for name in ("ArtCraft/PhotoCraft", "PhotoCraft"):
            candidate = folder / name / "photocraft-cli.exe"
            if candidate.is_file():
                return str(candidate)
    return shutil.which("photocraft-cli") or str(
        programs / "PhotoCraft/photocraft-cli.exe"
    )


CLI = find_cli()
COLORS = dict(W="#fffbd6", U="#b0d7ed", B="#c3b9b5", R="#f3a185", G="#a5cead")
GREY = "#cbc6c2"


@contextmanager
def session(template, art, dest):
    """Use a private child process. Do not talk to the user's open documents."""
    env = os.environ.copy()
    env.pop("PHOTOCRAFT_CONTROL_PORT", None)
    args = [
        CLI,
        "serve",
        "--automation-read-root",
        str(template.parent),
        "--automation-read-root",
        str(art.parent),
        "--automation-read-root",
        str(dest),
        "--automation-write-root",
        str(dest),
    ]
    proc = subprocess.Popen(
        args,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )

    def rpc(method, **params):
        payload = dict(id=1, method=method, params=params)
        proc.stdin.write((json.dumps(payload) + "\n").encode())
        proc.stdin.flush()
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("PhotoCraft wurde unerwartet beendet.")
        response = json.loads(line)
        if not response["ok"]:
            raise RuntimeError(
                f"{method} / {params.get('command', '')}  {response.get('error')}"
            )
        return response.get("result")

    try:
        yield rpc
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()


def styled(text):
    """Convert brace notation to Proxyglyph runs, leaving rules as editable type."""
    result = ""
    runs = []
    # PhotoCraft 0.24 composites repeated ink colours together. A single shared
    # black run can therefore end up *under* the next, differently coloured disc.
    ink_index = 0
    for token in re.split(r"(\{[^{}]+\})", text):
        if not token.startswith("{"):
            result += token
            continue
        if token not in mana_symbol_map:
            raise ValueError(f"Unbekanntes Symbol {token}")
        glyphs = mana_symbol_map[token]
        parts = token[1:-1].split("/")
        ink_index += 1
        ink = "#{:02x}{:02x}{:02x}".format(
            13 + ink_index % 5, 13 + (ink_index // 5) % 5, 13 + (ink_index // 25) % 5
        )
        colors = [ink] * len(glyphs)
        if len(glyphs) > 1:
            colors[0] = COLORS.get(parts[0], GREY)
        if len(glyphs) == 4:
            colors[1] = COLORS.get(parts[1], GREY)
        for glyph, color in zip(glyphs, colors):
            runs.append(
                dict(
                    start=len(result),
                    end=len(result) + 1,
                    font="Proxyglyph",
                    fontStyle="Regular",
                    italic=False,
                    color=color,
                )
            )
            result += glyph
    return result, runs


def printed_punctuation(text, card):
    """Use typographic apostrophes and paired English quotation marks.
    Each substitution is one codepoint so styled ranges stay valid.
    """
    if card.get("lang") != "en" or card.get("_custom_text"):
        return text
    text = re.sub(r"(?<=\w)'(?=\w)", "’", text)
    return re.sub(r'"([^"\n]+)"', r"“\1”", text)


def basic_watermark(cmd, body, rules, box):
    """Keep the MDD mana symbol in the frame, behind the editable flavor text."""
    bx, by, bw, bh = box
    symbol = re.search(r"Add (\{[WUBRG]\})", rules)[1]
    glyph = mana_symbol_map[symbol][-1]
    hue = {"U": "#045790", "R": "#ad2606", "G": "#175922", "W": "#987331"}.get(
        symbol[1], "#101010"
    )
    cmd("layer.select", layer=body)
    layer = cmd(
        "type.create",
        x=bx,
        y=by,
        text=glyph,
        name="Mana Watermark",
        font="Proxyglyph",
        fontStyle="Regular",
        size=61,
        color=hue,
    )["layer"]
    x0, y0, x1, y1 = cmd("type.info", layer=layer)["bounds"]
    cmd(
        "type.edit",
        layer=layer,
        move=[round(bx + (bw - x0 - x1) / 2), round(by + (bh - y0 - y1) / 2)],
    )
    cmd("layer.setProps", layer=layer, opacity=0.20 if symbol == "{B}" else 0.30)
    cmd("layer.moveTo", layer=layer, target=body, position="below")


def modal_label(other, lang):
    kind = type_label({**other, "lang": lang}).split(" — ")[0].split()[-1]
    if "power" in other and "toughness" in other:
        kind = f"{other['power']}/{other['toughness']} {kind}"
    cost = other.get("mana_cost")
    if not cost:
        rules = other.get("printed_text") or other.get("oracle_text", "")
        simple = re.search(r"^\{T\}: (?:Add |Erzeuge )\{[WUBRGC]\}\.$", rules, re.M)
        cost = simple[0] if simple else "".join(re.findall(r"\{[WUBRGC]\}", rules)[:3])
    return kind, cost


def styled_body(rules, flavor):
    text, runs = styled_rules(rules)
    if flavor:
        if text:
            text += "\n"
        runs.append(
            dict(
                start=len(text),
                end=len(text) + len(flavor),
                fontStyle="Italic",
                italic=True,
            )
        )
        text += flavor
    return text, runs


def styled_rules(source):
    """Style paragraphs before line matching. Keep mana runs disjoint."""
    text, runs = styled(source)
    slant = bytearray(len(text))

    def mark(start, end):
        slant[start:end] = b"\x01" * (end - start)

    depth = 0
    for i, c in enumerate(text):
        if c == "(":
            if depth == 0:
                opening = i
            depth += 1
        elif c == ")" and depth:
            depth -= 1
            if depth == 0:
                mark(opening, i + 1)
    # Ability and flavor words, including modal bullets, use Plantin Italic.
    # Do not italicize a keyword cost or a dash in the middle of prose.
    for m in re.finditer(r"^(?:(•) )?([^—\n]+?) — ", text, re.M):
        label = m[2]
        if (
            label in non_italics_abilities
            or label.isnumeric()
            or "villainous" in label.lower()
            or len(label) > 60
            or re.search(r"[.:;!?]", label)
            or (
                m[1]
                and not re.search(r"choose (?:one|two|three|any)|wähle", text, re.I)
            )
            or any(r["start"] < m.end(2) and r["end"] > m.start(2) for r in runs)
        ):
            continue
        mark(*m.span(2))
    for run in runs:
        slant[run["start"] : run["end"]] = bytes(run["end"] - run["start"])
    for match in re.finditer(rb"\x01+", slant):
        runs.append(
            dict(start=match.start(), end=match.end(), fontStyle="Italic", italic=True)
        )
    return text, sorted(runs, key=lambda r: r["start"])


def validate(card):
    if not isinstance(card, dict) or not card.get("name") or not card.get("type_line"):
        raise ValueError("Kartenname und Typzeile fehlen oder sind ungültig.")
    if (
        template_spec(card) == "reference"
        and not card.get("image_uris")
        and not card.get("card_faces")
    ):
        raise ValueError("Keine Referenz für das Sonderlayout vorhanden.")
    if (
        template_spec(card) == "reference"
        or card.get("card_faces")
        and "_side" not in card
    ):
        return
    if ("power" in card) != ("toughness" in card):
        raise ValueError("Stärke und Widerstand bitte zusammen angeben.")
    if "Creature" in card["type_line"] and "power" not in card:
        raise ValueError("Stärke und Widerstand fehlen.")
    styled(card.get("mana_cost", ""))
    styled(card.get("printed_text", card.get("oracle_text", "")))


def child(group, name):
    matches = [layer for layer in group if layer["name"] == name]
    if len(matches) != 1:
        raise ValueError(
            f"Ebene {name!r} fehlt oder ist mehrdeutig. Bitte Vorlage prüfen."
        )
    return matches[0]


def abilities(cmd, rpc, layers, card, rows, box):
    graphics = child(layers, "Loyalty Graphics")["children"]
    starting = child(graphics, "Starting Loyalty")["children"]
    cmd("type.edit", layer=child(starting, "Text")["id"], text=str(card["loyalty"]))
    _, top, _, h = box
    height = (h - 68) / len(rows)
    for i, line in enumerate(rows):
        center = top + 20 + height * (i + 0.5)
        match = re.match(r"^([+−-]?[0-9X]+):\s*", line)
        left = 680 if match else 525
        if match:
            cost = match.group(1).replace("−", "-")
            line = line[match.end() :]
            group = child(graphics, cost[0] if cost[0] in "+-" else "0")
            badge = cmd("layer.duplicate", layer=group["id"], name=f"Cost {i + 1}")[
                "layer"
            ]
            cmd("layer.setProps", layers=[badge], visible=True)
            branch = child(rpc("doc.inspect")["layers"], "Loyalty Graphics")["children"]
            parts = child(branch, f"Cost {i + 1}")["children"]
            _, y, _, bh = child(parts, "Symbol")["bounds"]
            cmd("type.edit", layer=child(parts, "Cost")["id"], text=cost)
            cmd("layer.translate", layer=badge, dx=0, dy=round(center - y - bh / 2))
        source = child(graphics, "Ability Text")["id"]
        layer = cmd("layer.duplicate", layer=source, name=f"Ability {i + 1}")["layer"]
        cmd("layer.setProps", layers=[layer], visible=True)
        text, runs = styled_rules(line)
        right = 2440 if i == len(rows) - 1 else 2860
        cmd(
            "type.edit",
            layer=layer,
            text=text,
            runs=runs,
            box=[left, top, right - left, 1800],
        )
        for step in range(19):
            size = 8.1 - step * 0.2
            cmd("type.setStyle", layer=layer, size=size, leading=size * 1.03)
            info = cmd("type.info", layer=layer)
            x0, y0, x1, y1 = info["bounds"]
            if (
                y1 - y0 <= height - 32
                and info["lines"]
                and info["lines"][-1]["end"] >= len(text.rstrip())
            ):
                cmd("type.edit", layer=layer, move=[0, round(center - (y0 + y1) / 2)])
                break
        else:
            raise ValueError(
                "Planeswalker-Fähigkeit zu lang. Originalansicht auswählen."
            )


def frame_layers(frame, ub, land, legend):
    """Select the combined textbox swatch separately from the legendary crown."""
    pinlines = frame["pinlines"]
    if not ub or land or frame["is_hybrid"]:
        return pinlines, []
    # In this PSD the split swatch paints the entire textbox and sides.
    # Preserve the original pinlines for the separate crown group.
    gold = frame["twins"] == "Gold"
    restore = ["Background"] if gold else []
    if legend or gold:
        restore.append("Name & Title Boxes")
    if legend:
        restore.extend(["Legendary Crown", "Border"])
    return "Gold" if gold else pinlines, restore


def wants_divider(card, rules, flavor):
    return bool(
        rules.strip()
        and flavor.strip()
        and card.get("frame", "2015") not in {"1993", "1997", "2003", "future"}
    )


def divider_offset(info, boundary, bounds):
    """Match the PSD divider to the reflowed text, including wrapped rules."""
    before = [line for line in info["lines"] if line["end"] <= boundary]
    after = [line for line in info["lines"] if line["start"] >= boundary]
    if not before or not after:
        return None
    left, right = before[-1], after[0]
    # The font descent includes unused space. Balance the visual gap
    # between the rules baseline and the ascenders of the italic line.
    center = (
        left["baseline"] + 0.15 * left["descent"] + right["baseline"] - right["ascent"]
    ) / 2
    matrix = info["transform"]
    _, dy, _, dh = bounds
    return round(matrix[5] + matrix[3] * center - dy - dh / 2)


def classic_credits(cmd, legal, card):
    """Reuse the centered, live type from normal-classic.psd."""
    group = legal["children"]
    code = card.get("set", "").upper()
    number = card.get("collector_number", "")
    artist = card.get("artist", "")
    width = child(group, "Collector Reference")["bounds"][2]
    # Keep both ends clear of a creature's power/toughness and promo star.
    limit = min(width, 1740 if "power" in card else 2150)
    cmd("layer.setProps", layer=legal["id"], visible=True)

    def put(role, value):
        layer = child(group, role)["id"]
        cmd("layer.setProps", layer=layer, visible=bool(value))
        if not value:
            return
        info = cmd("type.edit", layer=layer, text=value)
        left, _, right, _ = info["bounds"]
        if right - left > limit:
            size = info["runs"][0]["style"]["size_pt"] * limit / (right - left)
            cmd("type.setStyle", layer=layer, size=size)

    put("Artist", "Illus. " + artist if artist else "")
    put(
        "Set",
        f"{code} • {card.get('lang', 'en').upper()}" if code and not number else "",
    )
    put("Collector", f"{number} • {code}" if number and code else "")


def adjust_body(cmd, body, raw, box, creature, modal):
    """Apply point sizes and physical offsets to a live type layer, before resizing."""
    from proxycraft.style import checked_adjustment

    data = checked_adjustment(raw)
    if not data:
        return
    before = cmd("type.info", layer=body)
    values = {k: data[k] for k in ("size", "leading") if k in data}
    if values:
        cmd("type.setStyle", layer=body, **values)
    info = cmd("type.info", layer=body)
    dx, dy = [round(data.get(axis, 0) * 1200 / 25.4) for axis in ("x", "y")]
    x0, y0, x1, y1 = info["bounds"]
    bx, by, bw, bh = box
    if (
        not info["lines"]
        or info["lines"][-1]["end"] < before["lines"][-1]["end"]
        or x0 + dx < bx
        or x1 + dx > bx + bw
        or y0 + dy < by
        or y1 + dy > by + bh
        or (modal and y1 + dy > 3830)
    ):
        raise ValueError("Text passt nicht vollständig in das Textfeld.")
    if creature:
        a, _, _, d, x, y = info["transform"]
        for line in info["lines"]:
            if (
                x + dx + a * line["x1"] > 2420
                and y + dy + d * (line["baseline"] + line["descent"]) > 3830
            ):
                raise ValueError("Text überdeckt Stärke/Widerstand.")
    if dx or dy:
        cmd("type.edit", layer=body, move=[dx, dy])


def compose(
    rpc, card, art, template, dpi, icon_file, progress, *, sharpen=True, dest=None
):
    def cmd(command, **params):
        return rpc("engine.execute", command=command, params=params)

    doc = rpc("doc.inspect")
    if (doc["width"], doc["height"], doc["resolution"]) != (3264, 4440, 1200):
        raise ValueError(
            "Erwartet wird Proxyshop normal.psd mit 3264 × 4440 Pixeln und 1200 ppi."
        )
    layers = doc["layers"]
    outer = layers
    pw = template == "pw"
    if pw:
        rows = card.get("printed_text", card["oracle_text"]).strip().splitlines()
        branch = child(layers, "pw-" + str(len(rows)))
        cmd("layer.setProps", layers=[branch["id"]], visible=True)
        layers = branch["children"]
    labels = child(layers, "Text and Icons")["children"]
    frame = get_frame_details(card)
    kind = card["type_line"]
    pt = "power" in card
    legend = "Legendary" in kind
    land = "Land" in kind.split(" — ")[0].split()
    legal = child(outer, "Legal")
    show, hide = [], [] if template == "normal-classic" else [legal["id"]]

    def choose(group, name):
        items = child(layers, group)["children"]
        if name:
            show.append(child(items, name)["id"])
        hide.extend(i["id"] for i in items if i["visible"] and i["name"] != name)

    classic = template == "normal-classic"
    ub = template.lower() == "universesbeyond"
    modal = template.startswith("mdfc-")
    match_print = ub or modal or template.lower() == "normal"
    shift = template.startswith(("tf-", "mdfc-"))
    roots = {i["name"] for i in layers}
    if pw:
        choose("Background", frame["background"])
        choose("Name & Title Boxes", frame["twins"])
        choose("Pinlines", frame["pinlines"])
    elif classic:
        choose(
            "Land" if land else "Nonland",
            frame["pinlines"] if land else frame["background"],
        )
    else:
        choose("Background", frame["background"])
        choose("Name & Title Boxes", frame["twins"])
        pinlines, restore = frame_layers(frame, ub, land, legend)
        # Some Universes Beyond groups are visible but have zero opacity.
        transparent = [
            item["id"]
            for item in layers
            if item["name"] in restore and item["opacity"] == 0
        ]
        if transparent:
            cmd("layer.setProps", layers=transparent, opacity=1.0, visible=True)
        choose("Pinlines & Textbox", None if land else pinlines)
        if "Land Pinlines & Textbox" in roots:
            choose("Land Pinlines & Textbox", frame["pinlines"] if land else None)
        choose("PT Box", frame["twins"] if pt else None)
        if "Legendary Crown" in roots:
            choose("Legendary Crown", frame["pinlines"] if legend else None)
        if legend:
            borders = child(layers, "Border")["children"]
            hide.append(child(borders, "Normal Border")["id"])
            show.append(child(borders, "Legendary Border")["id"])
    for item in labels:
        if item["name"] in (
            "Expansion Symbol",
            "Card Name Shift" if not shift else "Card Name",
        ):
            hide.append(item["id"])
    if template.startswith("tf-"):
        icons = child(labels, "Transform")["children"]
        choices = child(icons, "Back" if card.get("_side") else "Front")["children"]
        icon = next(
            (i for i in choices if i["name"] in card.get("frame_effects", [])), None
        )
        if icon is None:
            icon = child(choices, "sunmoondfc")
        show.append(icon["id"])
    if modal:
        other = card["_other"]
        marker = child(labels, "MDFC Back" if card.get("_side") else "MDFC Front")[
            "children"
        ]
        for group, value in (
            ("Top", frame["twins"]),
            ("Bottom", get_frame_details(other)["twins"]),
        ):
            opts = child(marker, group)["children"]
            show.append(
                child(
                    opts, value if value in [i["name"] for i in opts] else "Colorless"
                )["id"]
            )
        other_kind, opposite = modal_label(other, card.get("lang"))
        left_marker = child(marker, "Left")["id"]
        left_info = cmd("type.edit", layer=left_marker, text=other_kind)
        value, styles = styled(opposite)
        right_marker = child(marker, "Right")["id"]
        cmd(
            "type.setStyle",
            layer=right_marker,
            font="Plantin MT Pro" if ":" in opposite else "Proxyglyph",
            fontStyle="Regular",
            weight=400,
            italic=False,
        )
        right_info = cmd("type.edit", layer=right_marker, text=value, runs=styles)
        x0, _, x1, _ = left_info["bounds"]
        limit = right_info["bounds"][0] - 25
        if value and x1 > limit and x1 > x0:
            size = left_info["runs"][0]["style"]["size_pt"] * (limit - x0) / (x1 - x0)
            if size > 0:
                cmd("type.setStyle", layer=left_marker, size=size)

    def label(name, enabled=True):
        layer = child(labels, name)
        if layer["kind"] != "Type":
            raise ValueError(f"Keine Textebene für {name}")
        (show if enabled else hide).append(layer["id"])
        return layer["id"]

    name = label("Card Name Shift" if shift else "Card Name")
    indicator = card.get("color_indicator", [])
    shifted = bool(indicator and "Color Indicator" in roots and not pw)
    if shifted:
        color = "".join(indicator)
        options = child(layers, "Color Indicator")["children"]
        pick = next((l for l in options if set(l["name"]) == set(color)), None)
        shifted = bool(pick)
        if pick:
            show.extend([child(layers, "Color Indicator")["id"], pick["id"]])
            hide.append(child(labels, "Typeline")["id"])
    typ = label("Typeline Shift" if shifted else "Typeline")
    power = None if pw else label("Power / Toughness", pt)
    cost = card.get("mana_cost", "")
    mana = label("Mana Cost", bool(cost))
    rules = card.get("printed_text", card.get("oracle_text", ""))
    flavor = card.get("flavor_text", "")
    if match_print:
        rules = printed_punctuation(rules, card)
        if flavor:
            flavor = printed_punctuation(flavor, card)
            card = dict(card, flavor_text=flavor)
    if pw:
        abilities(
            cmd, rpc, outer, card, rows, child(labels, "Textbox Reference")["bounds"]
        )
        rules = flavor = ""
    if template == "mutate":
        ability, _, rules = rules.partition("\n")
        text, runs = styled_rules(ability)
        layer = label("Mutate")
        mx, my, mw, mh = child(labels, "Mutate Reference")["bounds"]
        cmd(
            "type.edit",
            layer=layer,
            text=text,
            runs=runs,
            box=[mx + 42, my + 30, mw - 84, 1200],
        )
        for size in (7.25, 7, 6.75, 6.5, 6.25, 6, 5.75, 5.5):
            cmd("type.setStyle", layer=layer, size=size, leading=size)
            a, b, c, d = cmd("type.info", layer=layer)["bounds"]
            if d - b < mh - 50:
                cmd("type.edit", layer=layer, move=[0, round(my + (mh - b - d) / 2)])
                break
        else:
            raise ValueError("Mutationstext zu lang.")
    body = (
        None
        if pw
        else label(
            "Rules Text"
            if classic
            else "Rules Text - " + ("Creature" if pt else "Noncreature"),
            bool(rules or flavor),
        )
    )
    if hide:
        cmd("layer.setProps", layers=hide, visible=False)
    cmd("layer.setProps", layers=show, visible=True)

    if classic:
        classic_credits(cmd, legal, card)
    else:
        headlines = [name, typ] + ([power] if pt and power is not None else [])
        cmd(
            "type.setStyle",
            layers=headlines,
            font="Beleren Proxy",
            fontStyle="Bold",
            weight=700,
            italic=False,
        )
    if body is not None and (rules or flavor):
        settings = dict(size=9, leading=9) if ub else {}
        cmd(
            "type.setStyle",
            layer=body,
            font="Plantin MT Pro",
            fontStyle="Regular",
            weight=400,
            italic=False,
            **settings,
        )
    suffix = " Land" if land and classic else ""
    sx, sy, sw, sh = child(labels, "Expansion Reference" + suffix)["bounds"]
    if ub:
        sx, sw = sx + sw - 180, 180
    bx, by, bw, bh = child(labels, "Textbox Reference" + suffix)["bounds"]

    # type.info bounds are LTRB, unlike doc.inspect layer bounds (XYWH).
    def headline(layer, text, right):
        info = cmd("type.edit", layer=layer, text=text)
        x0, _, x1, _ = info["bounds"]
        if x1 > right:
            size = info["runs"][0]["style"]["size_pt"] * (right - x0 - 8) / (x1 - x0)
            if size < 5.5:
                raise ValueError(f"Text zu lang für die Vorlage – {text}")
            cmd("type.setStyle", layer=layer, size=size)
            if cmd("type.info", layer=layer)["bounds"][2] > right:
                raise ValueError(f"Text läuft über – {text}")

        if match_print:
            from proxycraft.wrap import fit_headline

            current = cmd("type.info", layer=layer)
            if layer == typ and icon_file:
                with Image.open(icon_file) as icon:
                    ink_width = 0.96 * min(sw, sh * icon.width / icon.height)
                right = sx + (sw - ink_width) / 2 - 24
            if fit_headline(
                cmd, layer, current, card, "name" if layer == name else "type", right
            ):
                progress(
                    "Schrift nach Druckvorlage · "
                    + ("Name" if layer == name else "Typzeile")
                )

    right = 2870
    if cost:
        text, runs = styled(cost)
        info = cmd("type.edit", layer=mana, text=text, runs=runs, name="Mana Cost")
        right = info["bounds"][0] - 50
    headline(name, card.get("printed_name", card["name"]), right)
    headline(typ, type_label(card), sx - 40 if icon_file else bx + bw - 35)
    if pt:
        info = cmd(
            "type.edit", layer=power, text=f"{card['power']}/{card['toughness']}"
        )
        if info["bounds"][2] - info["bounds"][0] > 401:
            raise ValueError("Stärke/Widerstand passt nicht in die Vorlage.")

    if rules or flavor:
        divider = next((item for item in labels if item["name"] == "Divider"), None)
        separate = bool(divider and not classic and wants_divider(card, rules, flavor))
        if divider:
            cmd("layer.setProps", layers=[divider["id"]], visible=separate)
        from proxycraft.wrap import printing_plan, apply_plan

        from proxycraft.printing import printed_candidate

        candidate = (
            printed_punctuation(printed_candidate(card, rules), card)
            if match_print
            else rules
        )
        box = (bx, by, bw, bh)
        # Try the edition-specific variant only with a full measured line match.
        # Any fallback, including a partial flavor match, uses the input wording.
        for wording in dict.fromkeys((candidate, rules)):
            text, runs = styled_body(wording, flavor)
            boundary = len(text) - len(flavor)
            plan = (
                printing_plan(card, text, runs, exact=wording != rules)
                if match_print
                else None
            )
            if (
                not plan
                or plan.flavor_only
                or not apply_plan(cmd, body, plan, runs, box, pt)
            ):
                continue
            if wording != rules:
                if not wording:
                    separate = False
                    if divider:
                        cmd("layer.setProps", layers=[divider["id"]], visible=False)
                    basic_watermark(cmd, body, rules, box)
                progress("Wortlaut der Druckvorlage")
            progress(f"Zeilen nach Druckvorlage · {len(plan.rows)} Zeilen")
            break
        else:
            partial = plan and plan.flavor_only
            if partial:
                text = plan.text
            info = cmd("type.edit", layer=body, text=text, runs=runs)
            if partial:
                cmd(
                    "type.setStyle",
                    layer=body,
                    range=[boundary, len(text)],
                    spaceBefore=0,
                )
                info = cmd("type.info", layer=body)
            if separate:
                cmd(
                    "type.setStyle",
                    layer=body,
                    range=[boundary, boundary + 1 if partial else len(text)],
                    spaceBefore=4.2,
                )
                info = cmd("type.info", layer=body)
            top, bottom = by + 40, by + bh - 45
            if not classic and (pt or template.startswith("mdfc-")):
                bottom -= 160
            # Reflow with the engine's own font metrics, never guess from character count.
            for step in range(13):
                x0, y0, x1, y1 = info["bounds"]
                if (
                    info["lines"]
                    and info["lines"][-1]["end"] >= len(text.rstrip())
                    and (
                        not partial
                        or step >= 10
                        or sum(line["start"] >= boundary for line in info["lines"])
                        == len(plan.rows)
                    )
                    and y1 - y0 <= bottom - top
                    and x1 <= bx + bw - 12
                    and x0 >= bx + 10
                ):
                    break
                cmd(
                    "type.setStyle",
                    layer=body,
                    size=8.75 - step * 0.25,
                    leading=8.75 - step * 0.25,
                )
                info = cmd("type.info", layer=body)
            else:
                raise ValueError("Text passt nicht vollständig in das Textfeld.")
            if partial and sum(
                line["start"] >= boundary for line in info["lines"]
            ) == len(plan.rows):
                progress("Flavortext nach Druckvorlage")
            else:
                progress("Automatischer Zeilenumbruch")
            cmd("type.edit", layer=body, move=[0, round((top + bottom - y0 - y1) / 2)])
        if adjustment := card.get("_type_adjust"):
            adjust_body(cmd, body, adjustment, box, pt, modal)
            progress(
                "Schriftkorrektur · "
                + " · ".join(f"{k} {v:g}" for k, v in adjustment.items())
            )
        if separate:
            info = cmd("type.info", layer=body)
            offset = divider_offset(info, boundary, divider["bounds"])
            if offset is not None:
                cmd(
                    "layer.translate",
                    layer=divider["id"],
                    dx=0,
                    dy=offset,
                )
            else:
                cmd("layer.setProps", layers=[divider["id"]], visible=False)

    layers = outer
    x, y, w, h = child(layers, "Art Frame")["bounds"]
    if pw and len(rows) == 4:
        h -= 284
    anchor = child(layers, "Layer 1")["id"]
    scale = dpi / 1200
    if dpi == 1200 and ub:
        cmd("layer.delete.hiddenLayers")
    if dpi != 1200:
        # Keep live type and artwork separate. Resize the visible frame composite
        # only, then place the full-resolution illustration and set icon.
        live = (
            [
                child(layers, "Loyalty Graphics")["id"],
                child(branch["children"], "Text and Icons")["id"],
            ]
            if pw
            else [child(layers, "Text and Icons")["id"]]
        )
        if classic:
            live.append(legal["id"])
        if pw:
            cmd("layer.moveTo", layer=live[1], target=branch["id"], position="above")
        for item in layers:
            if item["name"] == "BG":
                cmd("layer.setProps", layers=[item["id"]], visible=False)
        cmd("layer.delete.hiddenLayers")
        cmd("layer.setProps", layers=live + [anchor], visible=False)
        cmd("layer.mergeVisible")
        cmd("layer.setProps", layers=live + [anchor], visible=True)
        cmd(
            "image.imageSize",
            width=round(3264 * scale),
            height=round(4440 * scale),
            resolution=dpi,
            resample="lanczos",
        )
    cmd("layer.select", layer=anchor)
    with Image.open(art) as im:
        zoom = max((w + 8) / im.width, (h + 8) / im.height)
    if sharpen and dest is not None:
        progress("Feinschärfung · nur Illustration")
        # Match PhotoCraft's cover scale and central crop, retaining the same overscan.
        size = (round((w + 8) * scale), round((h + 8) * scale))
        art = finish_art(art, dest, dpi, size, True)
        zoom = 1 / scale
    rpc(
        "doc.place",
        path=str(art),
        center=[(x + w / 2) * scale, (y + h / 2) * scale],
        scale=zoom * scale * 100,
        fit=False,
        smartObject=False,
    )
    # Footer layers must sit above the frame even on backs without a set icon.
    cmd("layer.select", layer=typ)
    if icon_file:
        with Image.open(icon_file) as im:
            zoom = min(sw / im.width, sh / im.height) * 0.96
        rpc(
            "doc.place",
            path=str(icon_file),
            center=[(sx + sw / 2) * scale, (sy + sh / 2) * scale],
            scale=zoom * scale * 100,
            fit=False,
            smartObject=False,
        )


def dimensions(dpi, bleed):
    if bleed:
        return round(3264 * dpi / 1200), round(4440 * dpi / 1200)
    return round(63 * dpi / 25.4), round(88 * dpi / 25.4)


def credits(rpc, card, dpi):
    """Modern black footer. Keep the two columns clear of the P/T box and frame."""
    artist = card.get("artist", "")
    code = card.get("set", "").upper()
    number = card.get("collector_number", "")
    if not artist and not code:
        return
    lang = card.get("lang", "en").upper()
    year = card.get("released_at", "")[:4]
    mark = card.get("rarity", "")[:1].upper()
    if number.isdecimal() and year >= "2023":
        number = number.zfill(4)
    if card.get("promo"):
        mark = "P"

    def cmd(command, **params):
        return rpc("engine.execute", command=command, params=params)

    # Work in 300 ppi coordinates relative to the visible card, then fit
    # actual glyph advances so long artists stay in the left column.
    def place(role, value, x, y, limit, point, font="Gotham", style="Medium", track=0):
        if not value.strip():
            return
        layer = cmd(
            "type.create",
            x=(36 + x) * dpi / 300,
            y=(36 + y) * dpi / 300,
            text=value,
            name=role,
            font=font,
            fontStyle=style,
            size=point,
            color="#ffffff",
            tracking=track,
        )["layer"]
        width = cmd("type.info", layer=layer)["lines"][0]["x1"] * 300 / dpi
        if width > limit:
            cmd("type.setStyle", layer=layer, size=point * limit / width)

    place("Collector", f"{mark}  {number}".strip(), 48, 985, 259, 4.0, track=90)
    prefix = f"{code} • {lang}" if code else ""
    place("Edition", prefix, 48, 1004, 91, 3.8, track=45)
    x = 143 if prefix else 48
    if artist:
        place("Brush", "a", x, 1003, 20, 4.75, "Proxyglyph", "Regular")
        x += 23
    place("Artist", artist, x, 1004, 379 - x, 4.5, "Beleren Small Caps", "Bold")
    if year.isdecimal():
        if code in {"SPM", "SPE", "MSH", "MSC", "OM1", "OM2", "MAR"}:
            place("Rights", "© MARVEL", 443, 986, 126, 4.1, "Plantin MT Pro", "Regular")
        place(
            "Copyright",
            f"™ & © {year} Wizards of the Coast",
            443,
            1004,
            251,
            4.15,
            "Plantin MT Pro",
            "Regular",
        )


def special_layout(card, art, dest, folder=None, standard=False):
    """Share the exact same layout decision between print preview and export."""
    from proxycraft.special import rebuild

    ref = reference(card, dest)
    if card.get("_hidden_flavor"):
        card = dict(card, flavor_text=card["_hidden_flavor"])
    try:
        plan = reconstruct(card, ref, dest) if not art else None
        if plan:
            return None, (plan, None, None)
        parts = rebuild(card, ref, dest, styled_rules)
        if parts:
            return None, parts
        raise ValueError("Kein sicherer Neusatz für diese Ausgabe.")
    except ValueError as exc:
        if not standard_frame(card):
            raise
        if not standard:
            raise ValueError(
                "Kein sicherer Neusatz. „Standardrahmen als Ersatz“ aktivieren "
                "oder Ausgabe wechseln."
            ) from exc
        alternate = locate(card, folder, standard=True)
        if not alternate:
            raise ValueError(
                "Passende Standardvorlage fehlt. Vorlagenordner prüfen."
            ) from exc
        return alternate, None


def fallback(
    rpc,
    card,
    art,
    dest,
    dpi,
    mode,
    progress,
    *,
    online=True,
    sharpen=True,
    prepared=None,
):
    window = None
    extracted = None
    plan = None
    if card.get("_raster"):
        ref = reference(card, dest)
        window = art_window(card, ref) if art else None
        if art and not window:
            raise ValueError(
                "Sonderlayout ohne sicheres Bildfenster. Eigene Illustration abwählen."
            )
        progress("Originalausgabe mit gerasterter Schrift …")
    else:
        plan, extracted, window = prepared or special_layout(card, art, dest)[1]
        if window:
            progress("Sonderrahmen · separates Motiv")
        ref = plan[0]
        if footer(card, plan):
            progress("Sonderrahmen · Künstler und Copyright neu gesetzt")
        if not window:
            progress("Motiv · Full Art im Rahmen · Referenzauflösung")
        progress("Originalrahmen mit bearbeitbaren Textebenen …")
    k = dpi / 1200
    width, height = round(3264 * k), round(4440 * k)
    backing = dest / "Beschnitt.png"
    Image.new("RGB", (width, height), "black").save(backing, dpi=(dpi, dpi))
    rpc("doc.open", path=str(backing))
    with Image.open(ref) as im:
        zoom = max(2976 / im.width, 4152 / im.height)
        ww, hh = im.width * zoom, im.height * zoom
    rpc(
        "doc.place",
        path=str(ref),
        center=[width / 2, height / 2],
        scale=100 * zoom * k,
        fit=False,
        smartObject=False,
    )
    if plan and card.get("_hidden_flavor"):
        plan = (
            plan[0],
            [line for line in plan[1] if not line.role.startswith("Flavor")],
            plan[2],
        )
    name_mask = typeset(rpc, plan, width, height, ww * k, hh * k, dpi) if plan else None
    if window:
        x, y, w, h = window
        art = artwork(
            card, art, dest, mode, dpi, progress, online=online, extracted=extracted
        )
        if sharpen:
            progress("Feinschärfung · nur Illustration")
        file = finish_art(
            art, dest, dpi, (round(ww * w * k), round(hh * h * k)), sharpen
        )
        rpc(
            "doc.place",
            path=str(file),
            center=[
                width / 2 + (x + w / 2 - 0.5) * ww * k,
                height / 2 + (y + h / 2 - 0.5) * hh * k,
            ],
            scale=100,
            fit=False,
            smartObject=False,
        )
    return name_mask


def render(
    card,
    template,
    art,
    output,
    layered=True,
    progress=lambda message: None,
    dpi=2400,
    upscale="auto",
    side=0,
    folder=None,
    bleed=True,
    pdf=True,
    print_parts=None,
    online=True,
    sharpen=True,
    color_transform=None,
    standard_frames=False,
):
    if dpi not in range(300, 2401) or upscale not in UPSCALE_MODES:
        raise ValueError("Auflösung oder Upscaler ungültig.")
    card = face(card, side)
    validate(card)
    template = (
        Path(template).expanduser().resolve() if template else locate(card, folder)
    )
    art = Path(art).expanduser().resolve() if art else None
    output = Path(output).expanduser().resolve()
    for file in (template, art):
        if file and not file.is_file():
            raise FileNotFoundError(f"Datei fehlt – {file}")
    if output.suffix.lower() != ".png":
        raise ValueError("Das Ausgabeziel muss eine PNG-Datei sein.")
    targets = [output] + ([output.with_suffix(".pcraft")] if layered else [])
    if pdf and print_parts is None:
        targets.append(output.with_suffix(".pdf"))
    for path in targets:
        if path.exists():
            raise FileExistsError(f"Ausgabe existiert bereits – {path}")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        dest = Path(temp)
        icon_file = None
        prepared = None
        if not template and not card.get("_raster"):
            template, prepared = special_layout(
                card, art, dest, folder, standard_frames
            )
            if template:
                progress("Sonderrahmen · Standardrahmen mit gewählter Illustration")
        if template:
            progress("Set-Symbol und Illustration …")
            if not (
                card.get("layout") == "modal_dfc"
                and card.get("_side")
                and card.get("set") in {"mh3", "spm"}
            ):
                icon_file = symbol(card, dest)
            art = artwork(card, art, dest, upscale, dpi, progress, online=online)
            frame = get_frame_details(card)
            keep = {frame[k] for k in ("twins", "background", "pinlines")}
            if card.get("_other"):
                keep.update(["Colorless", get_frame_details(card["_other"])["twins"]])
            try:
                source = compact(template, dest / "frame.psd", keep)
            except ValueError:
                source = template
        else:
            if card.get("_type_adjust"):
                raise ValueError(
                    "Schriftkorrekturen benötigen eine passende PSD-Vorlage."
                )
            if art and prepared and not prepared[2]:
                raise ValueError(
                    "Sonderlayout ohne sicheres Bildfenster. Eigene Illustration abwählen."
                )
            source = dest / "original.png"
        name_mask = None
        with session(source, art or source, dest) as rpc:
            if template:
                progress("PhotoCraft öffnet " + template.name + " …")
                result = rpc("doc.open", path=str(source))
                warnings = result.get("warnings", [])
                if template.stem.lower() == "universesbeyond":
                    warnings = [s for s in warnings if "is not installed" not in s]
                if warnings:
                    raise RuntimeError("Importwarnung – " + str(warnings))
                progress(f"Rahmen, Satz und Illustration · {dpi} ppi …")
                compose(
                    rpc,
                    card,
                    art,
                    template.stem,
                    dpi,
                    icon_file,
                    progress,
                    sharpen=sharpen,
                    dest=dest,
                )
                if template.stem != "normal-classic":
                    credits(rpc, card, dpi)
            else:
                name_mask = fallback(
                    rpc,
                    card,
                    art,
                    dest,
                    dpi,
                    upscale,
                    progress,
                    online=online,
                    sharpen=sharpen,
                    prepared=prepared,
                )
            width, height = dimensions(dpi, bleed)
            if not bleed:
                fullw, fullh = dimensions(dpi, True)
                dx, dy = round((fullw - width) / 2), round((fullh - height) / 2)
                if name_mask:
                    name_mask = [(x - dx, y - dy) for x, y in name_mask]
                rpc(
                    "engine.execute",
                    command="image.crop",
                    params=dict(
                        x=dx,
                        y=dy,
                        width=width,
                        height=height,
                        deleteCroppedPixels=False,
                    ),
                )
            for target in reversed(targets):
                if target.suffix == ".pdf":
                    continue
                progress(f"Speichere {target.name} …")
                result = rpc("doc.save", path=str(dest / target.name))
                if target.suffix == ".pcraft" and result.get("warnings"):
                    raise RuntimeError(str(result["warnings"]))
            if pdf:
                from proxycraft.pdf import capture, save_card

                background, overlay = capture(
                    rpc,
                    dest,
                    icon_file,
                    progress,
                    name_mask=name_mask,
                    color_transform=color_transform,
                )
                if print_parts is None:
                    save_card(dest / targets[-1].name, background, overlay)
                else:
                    background.rename(print_parts[0])
                    print_parts[1].write_bytes(overlay)
        with Image.open(dest / output.name) as im:
            if (
                im.size != (width, height)
                or abs(im.info.get("dpi", (0,))[0] - dpi) > 0.1
            ):
                raise ValueError("Unerwartete Ausgabegröße oder Auflösung.")
            im.verify()
        for path in targets:
            if not (dest / path.name).stat().st_size:
                raise RuntimeError("Leere Ausgabedatei.")
        for path in targets:
            (dest / path.name).rename(path)
    return targets
