"""PhotoCraft stdio adapter for Proxyshop normal.psd. No Adobe runtime needed."""
import json
import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

os.environ["PROXYSHOP_BACKEND"] = "photocraft"
from src.frame_logic import get_frame_details
from src.enums.mtg import mana_symbol_map

ROOT = Path(__file__).resolve().parent
CLI = (os.environ.get("PHOTOCRAFT_CLI") or shutil.which("photocraft-cli")
       or str(Path(os.getenv("ProgramFiles", "C:/Program Files")) / "PhotoCraft/photocraft-cli.exe"))
COLORS = dict(W="#fffbd6", U="#b0d7ed", B="#c3b9b5", R="#f3a185", G="#a5cead")
GREY = "#cbc6c2"


@contextmanager
def session(template, art, dest):
    """Use a private child process. Do not talk to the user's open documents."""
    env = os.environ.copy()
    env.pop("PHOTOCRAFT_CONTROL_PORT", None)
    args = [CLI, "serve", "--automation-read-root", str(template.parent),
            "--automation-read-root", str(art.parent), "--automation-write-root", str(dest)]
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def rpc(method, **params):
        payload = dict(id=1, method=method, params=params)
        proc.stdin.write((json.dumps(payload) + "\n").encode())
        proc.stdin.flush()
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("PhotoCraft wurde unerwartet beendet.")
        response = json.loads(line)
        if not response["ok"]:
            raise RuntimeError(f"{method} / {params.get('command', '')}  {response.get('error')}")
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
        ink = "#{:02x}{:02x}{:02x}".format(13 + ink_index % 5,
                                             13 + (ink_index // 5) % 5,
                                             13 + (ink_index // 25) % 5)
        colors = [ink] * len(glyphs)
        if len(glyphs) > 1:
            colors[0] = COLORS.get(parts[0], GREY)
        if len(glyphs) == 4:
            colors[1] = COLORS.get(parts[1], GREY)
        for glyph, color in zip(glyphs, colors):
            runs.append(dict(start=len(result), end=len(result)+1, font="Proxyglyph",
                             fontStyle="Regular", italic=False, color=color))
            result += glyph
    return result, runs


def validate(card):
    if not isinstance(card, dict) or not card.get("name") or not card.get("type_line"):
        raise ValueError("Kartenname und Typzeile fehlen oder sind ungültig.")
    if card.get("layout", "normal") != "normal" or card.get("card_faces"):
        raise ValueError("Diese Version unterstützt nur einseitige Karten im normalen Layout.")
    if any(t in card["type_line"] for t in ("Planeswalker", "Battle", "Saga", "Class —")):
        raise ValueError("Für diese Karte ist eine eigene Vorlage nötig.")
    if ("power" in card) != ("toughness" in card):
        raise ValueError("Stärke und Widerstand bitte zusammen angeben.")
    if "Creature" in card["type_line"] and "power" not in card:
        raise ValueError("Stärke und Widerstand fehlen.")
    styled(card.get("mana_cost", ""))
    styled(card.get("printed_text", card.get("oracle_text", "")))


def child(group, name):
    matches = [layer for layer in group if layer["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"Ebene {name!r} fehlt oder ist mehrdeutig. Bitte normal.psd verwenden.")
    return matches[0]


def compose(rpc, card, art):
    def cmd(command, **params):
        return rpc("engine.execute", command=command, params=params)

    doc = rpc("doc.inspect")
    if (doc["width"], doc["height"], doc["resolution"]) != (3264, 4440, 1200):
        raise ValueError("Erwartet wird Proxyshop normal.psd mit 3264 × 4440 Pixeln und 1200 ppi.")
    layers = doc["layers"]
    labels = child(layers, "Text and Icons")["children"]
    frame = get_frame_details(card)
    kind = card["type_line"]
    pt = "power" in card
    legend = "Legendary" in kind
    land = "Land" in kind.split(" — ")[0].split()
    show, hide = [], [child(layers, "Legal")["id"]]

    def choose(group, name):
        items = child(layers, group)["children"]
        if name:
            show.append(child(items, name)["id"])
        hide.extend(i["id"] for i in items if i["visible"] and i["name"] != name)

    choose("Background", frame["background"])
    choose("Name & Title Boxes", frame["twins"])
    choose("Pinlines & Textbox", None if land else frame["pinlines"])
    choose("Land Pinlines & Textbox", frame["pinlines"] if land else None)
    choose("PT Box", frame["twins"] if pt else None)
    choose("Legendary Crown", frame["pinlines"] if legend else None)
    if legend:
        borders = child(layers, "Border")["children"]
        hide.append(child(borders, "Normal Border")["id"])
        show.append(child(borders, "Legendary Border")["id"])

    def label(name, enabled=True):
        layer = child(labels, name)
        if layer["kind"] != "Type":
            raise ValueError(f"Keine Textebene für {name}")
        (show if enabled else hide).append(layer["id"])
        return layer["id"]

    name = label("Card Name")
    typ = label("Typeline")
    power = label("Power / Toughness", pt)
    cost = card.get("mana_cost", "")
    mana = label("Mana Cost", bool(cost))
    rules = card.get("printed_text", card.get("oracle_text", ""))
    flavor = card.get("flavor_text", "")
    body = label("Rules Text - " + ("Creature" if pt else "Noncreature"), bool(rules or flavor))
    cmd("layer.setProps", layers=hide, visible=False)
    cmd("layer.setProps", layers=show, visible=True)

    # type.info bounds are LTRB, unlike doc.inspect layer bounds (XYWH).
    def headline(layer, text, right):
        info = cmd("type.edit", layer=layer, text=text)
        x0, _, x1, _ = info["bounds"]
        if x1 > right:
            size = info["runs"][0]["style"]["size_pt"] * (right-x0-8) / (x1-x0)
            if size < 5.5:
                raise ValueError(f"Text zu lang für die Vorlage – {text}")
            cmd("type.setStyle", layer=layer, size=size)
            if cmd("type.info", layer=layer)["bounds"][2] > right:
                raise ValueError(f"Text läuft über – {text}")

    right = 2870
    if cost:
        text, runs = styled(cost)
        info = cmd("type.edit", layer=mana, text=text, runs=runs, name="Mana Cost")
        right = info["bounds"][0] - 50
    headline(name, card.get("printed_name", card["name"]), right)
    headline(typ, card.get("printed_type_line", kind), 2870)
    if pt:
        info = cmd("type.edit", layer=power, text=f"{card['power']}/{card['toughness']}")
        if info["bounds"][2] - info["bounds"][0] > 401:
            raise ValueError("Stärke/Widerstand passt nicht in die Vorlage.")

    if rules or flavor:
        text, runs = styled(rules)
        if flavor:
            if text:
                text += "\n"
            runs.append(dict(start=len(text), end=len(text)+len(flavor), italic=True))
            text += flavor
        info = cmd("type.edit", layer=body, text=text, runs=runs)
        top, bottom = 2794, 3800 if pt else 3940
        # Reflow with the engine's own font metrics, never guess from character count.
        for step in range(13):
            x0, y0, x1, y1 = info["bounds"]
            if (info["lines"] and info["lines"][-1]["end"] >= len(text.rstrip())
                    and y1-y0 <= bottom-top and x1 <= 2880 and x0 >= 365):
                break
            cmd("type.setStyle", layer=body, size=8.75-step*.25, leading=8.75-step*.25)
            info = cmd("type.info", layer=body)
        else:
            raise ValueError("Text passt nicht vollständig in das Textfeld.")
        cmd("type.edit", layer=body, move=[0, round((top+bottom-y0-y1)/2)])

    x, y, w, h = child(layers, "Art Frame")["bounds"]
    with Image.open(art) as im:
        if im.getexif().get(274, 1) != 1:
            raise ValueError("Bild bitte vorab in der richtigen Ausrichtung speichern.")
        scale = max((w+8)/im.width, (h+8)/im.height)
    cmd("layer.select", layer=child(layers, "Layer 1")["id"])
    rpc("doc.place", path=str(art), center=[x+w/2, y+h/2],
        scale=scale*100, fit=False, smartObject=False)


def render(card, template, art, output, layered=True, progress=lambda message: None):
    validate(card)
    template, art, output = (Path(p).expanduser().resolve() for p in (template, art, output))
    for file in (template, art):
        if not file.is_file():
            raise FileNotFoundError(f"Datei fehlt – {file}")
    if output.suffix.lower() != ".png":
        raise ValueError("Das Ausgabeziel muss eine PNG-Datei sein.")
    targets = [output] + ([output.with_suffix(".pcraft")] if layered else [])
    for path in targets:
        if path.exists():
            raise FileExistsError(f"Ausgabe existiert bereits – {path}")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        dest = Path(temp)
        with session(template, art, dest) as rpc:
            progress("PhotoCraft öffnet die Vorlage …")
            result = rpc("doc.open", path=str(template))
            if result.get("warnings"):
                raise RuntimeError("Importwarnung – " + str(result["warnings"]))
            progress("Rahmen, Texte und Illustration werden gesetzt …")
            compose(rpc, card, art)
            for target in reversed(targets):
                progress(f"Speichere {target.name} …")
                result = rpc("doc.save", path=str(dest / target.name))
                if target.suffix == ".pcraft" and result.get("warnings"):
                    raise RuntimeError(str(result["warnings"]))
        with Image.open(dest / output.name) as im:
            if im.size != (3264, 4440):
                raise ValueError("Unerwartete Ausgabegröße.")
            im.verify()
        for path in targets:
            if not (dest / path.name).stat().st_size:
                raise RuntimeError("Leere Ausgabedatei.")
        for path in targets:
            (dest / path.name).rename(path)
    return targets
