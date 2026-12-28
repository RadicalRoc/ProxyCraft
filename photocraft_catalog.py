"""Resolve printings and template families. Private artwork never leaves the machine."""

import hashlib
import json
import os
import re
import sys
import time
from threading import Lock
from functools import lru_cache
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ProxyshopPhotoCraft"
CONFIG = HOME / "settings.json"
if (HOME / "addons312").is_dir() and sys.version_info[:2] == (3, 12):
    sys.path.append(str(HOME / "addons312"))
import cv2
import numpy as np
from PIL import Image, ImageOps

SETTINGS = json.loads(CONFIG.read_text("utf8")) if CONFIG.exists() else {}
INDEX = HOME / "card_index.npz"
INDEX_URL = (
    "https://raw.githubusercontent.com/KarimLeexz/ManaMesh/"
    "72c99fefa47f480e5c1a93a4fe885d49e1c26458/card_index.npz"
)
INDEX_SHA = "d3feea29d9531f01e7ff5f62842f0bef84c51d015238d6188b2e62ea647078e9"
API = "https://api.scryfall.com"
_last = 0
_fetch_lock = Lock()


def fetch(url, kind="json", age=86400):
    global _last
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in (
        "api.scryfall.com",
        "cards.scryfall.io",
        "svgs.scryfall.io",
        "raw.githubusercontent.com",
    ):
        raise ValueError("Unbekannte Quelle für Kartendaten.")
    cache = HOME / "cache" / (hashlib.sha256(url.encode()).hexdigest() + "." + kind)
    if cache.exists() and time.time() - cache.stat().st_mtime < age:
        return cache.read_bytes()
    with _fetch_lock:
        time.sleep(max(0, 0.13 - (time.monotonic() - _last)))
        _last = time.monotonic()
    req = Request(
        url,
        headers={
            "User-Agent": "ProxyshopPhotoCraft/0.5.1 (github.com/RadicalRoc/Proxyshop)",
            "Accept": "application/json" if kind == "json" else "*/*",
        },
    )
    try:
        with urlopen(req, timeout=25) as f:
            data = f.read(24_000_001)
    except HTTPError as exc:
        if exc.code == 404:
            raise ValueError(
                "Keine passende Ausgabe gefunden. Name, Sprache oder Set prüfen."
            ) from exc
        raise
    except OSError:
        if cache.exists():
            return cache.read_bytes()
        raise
    if not data or len(data) > 24_000_000:
        raise ValueError("Ungültige Antwortgröße.")
    if kind == "json":
        json.loads(data)
    cache.parent.mkdir(parents=True, exist_ok=True)
    with _fetch_lock:
        temp = cache.with_suffix(cache.suffix + ".tmp-" + str(os.getpid()))
        temp.write_bytes(data)
        temp.replace(cache)
    return data


def api(path):
    return json.loads(fetch(API + path))


def printing(code, number, language="en"):
    code, number, language = [s.strip().lower() for s in (code, number, language)]
    if not re.fullmatch(r"[a-z0-9]{2,8}", code) or not re.fullmatch(r"[\w★+-]{1,14}", number):
        raise ValueError("Set und Sammlernummer prüfen.")
    if language not in ("de", "en"):
        raise ValueError("Sprache muss de oder en sein.")
    card = api(f"/cards/{code}/{quote(number)}/{language}")
    if (card["set"], card["collector_number"].lower(), card["lang"]) != (code, number, language):
        raise ValueError("Die angeforderte Ausgabe ist nicht verfügbar.")
    return card


def face(card, side=0):
    faces = card.get("card_faces")
    if not faces or not faces[0].get("image_uris"):
        return dict(card)
    other = faces[1 - side]
    result = {
        **card,
        **faces[side],
        "layout": card.get("layout", "normal"),
        "_side": side,
        "_other": other,
    }
    for key in (
        "power",
        "toughness",
        "printed_name",
        "printed_type_line",
        "printed_text",
        "flavor_text",
    ):
        if key not in faces[side]:
            result.pop(key, None)
    return result


def search(name, lang):
    name = name.replace('"', "").strip()
    if not name or len(name) > 200:
        raise ValueError("Bitte einen Kartennamen angeben.")
    query = f'!"{name}" lang:{lang} game:paper'
    url = (
        API
        + "/cards/search?"
        + urlencode(dict(q=query, unique="prints", order="released", dir="desc"))
    )
    cards = []
    for _ in range(8):
        try:
            page = json.loads(fetch(url))
        except ValueError:
            if cards:
                raise
            resolved = api("/cards/named?" + urlencode({"fuzzy": name}))
            if resolved["name"].casefold() == name.casefold():
                raise
            query = "oracleid:" + resolved["oracle_id"] + f" lang:{lang} game:paper"
            page = api(
                "/cards/search?"
                + urlencode(dict(q=query, unique="prints", order="released", dir="desc"))
            )
        cards.extend(page["data"])
        if not page["has_more"]:
            break
        url = page["next_page"]
    if not cards:
        raise ValueError("Keine Papierausgabe gefunden.")
    return cards


@lru_cache(maxsize=1)
def index():
    # ManaMesh v1 format. Numeric arrays only. Never load pickled objects.
    if not INDEX.exists():
        data = fetch(INDEX_URL, "npz", 365 * 86400)
        if hashlib.sha256(data).hexdigest() != INDEX_SHA:
            raise ValueError("Bildindex konnte nicht verifiziert werden.")
        INDEX.write_bytes(data)
    if hashlib.sha256(INDEX.read_bytes()).hexdigest() != INDEX_SHA:
        raise ValueError("Unerwarteter Bildindex.")
    with np.load(INDEX, allow_pickle=False) as raw:
        return {
            key: raw[key] for key in ("hashes", "sets", "numbers", "names", "faces", "scryfall_ids")
        }


def fingerprint(gray):
    tile = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
    spectrum = cv2.dct(cv2.GaussianBlur(tile, (0, 0), 1.0))[:16, :16].reshape(-1)
    return np.packbits(spectrum > np.median(spectrum[1:]))


def features(path):
    with Image.open(path) as im:
        im.draft("RGB", (1400, 1400))
        thumb = ImageOps.exif_transpose(im)
        thumb.thumbnail((1500, 1500))
        gray = np.asarray(thumb.convert("L"))
    h, w = gray.shape
    if min(w, h) < 50 or gray.std() < 5:
        raise ValueError("Für einen Bildvergleich fehlen erkennbare Details.")

    def crop(a, b, c, d):
        return gray[round(b * h) : round(d * h), round(a * w) : round(c * w)]

    windows = [
        gray,
        crop(0.01, 0.01, 0.99, 0.99),
        crop(0.02, 0.015, 0.98, 0.98),
        crop(0.075, 0.115, 0.925, 0.55),
        crop(0.11, 0.135, 0.89, 0.55),
    ]
    # Wider originals are often cropped at the sides for the printed frame.
    for ratio in (1.39, 1.35):
        xx, yy = max(0, (1 - ratio * h / w) / 2), max(0, (1 - w / h / ratio) / 2)
        for margin in (0, 0.025, 0.06):
            windows.append(
                crop(
                    xx + margin * (1 - 2 * xx),
                    yy + margin * (1 - 2 * yy),
                    1 - xx - margin * (1 - 2 * xx),
                    1 - yy - margin * (1 - 2 * yy),
                )
            )
    return np.stack([fingerprint(w) for w in windows])


def recognize(path):
    codes = features(path)
    db = index()
    ranks = np.full(len(db["names"]), 257, dtype=np.int16)
    for code in codes:
        diff = np.bitwise_count(db["hashes"] ^ code).sum(axis=1, dtype=np.int16)
        np.minimum(ranks, diff, out=ranks)
    order = np.argsort(ranks)
    i = int(order[0])
    best = int(ranks[i])
    if best > 67:
        raise ValueError("Artwork nicht sicher erkannt. Bitte Kartennamen ergänzen.")
    near = [int(j) for j in order[:30] if ranks[j] <= best + 7]
    if len({str(db["names"][j]) for j in near}) > 1:
        raise ValueError("Das Bild passt zu mehreren Karten. Bitte Namen ergänzen.")
    return (str(db["scryfall_ids"][i]), int(db["faces"][i]), best)


def resolve(name, art, lang="en"):
    """Return all candidate printings, selected face and an explicit confidence note."""
    if art:
        match = re.search(r"\[([a-zA-Z0-9]{2,8})\]\s*\{([\w★+-]+)\}", Path(art).stem)
        if match and not name:
            return [printing(*match.groups(), lang)], 0, "Ausgabe aus dem Dateinamen"
    found = None
    side = 0
    if art:
        try:
            uid, side, distance = recognize(art)
            found = api("/cards/" + uid)
        except (ValueError, OSError) as exc:
            if not name:
                raise ValueError(f"{exc} Eine Suche per Namen ist möglich.") from exc
    if found and not name:
        name = found["name"]
    cards = search(name, lang)
    if found and found.get("oracle_id") == cards[0].get("oracle_id"):
        artwork = face(found, side).get("illustration_id")
        same = [c for c in cards if artwork and face(c, side).get("illustration_id") == artwork]
        if same:
            same.sort(
                key=lambda c: (
                    c.get("set") == "plst",
                    bool(c.get("promo")),
                    template_spec(face(c, side)) == "reference",
                )
            )
            rest = [c for c in cards if c not in same]
            reason = (
                "Artwork zugeordnet"
                if len(same) == 1
                else f"Gleiches Artwork in {len(same)} Drucken · Auswahl prüfen"
            )
            return same + rest, side, reason
    cards.sort(
        key=lambda c: (
            template_spec(face(c)) == "reference",
            c.get("set") == "plst" or bool(c.get("promo")),
            "surgefoil" in c.get("promo_types", []),
        )
    )
    reason = (
        "Eindeutiger Druck"
        if len(cards) == 1
        else f"{len(cards)} Drucke · Vorschlag nach Vorlage und Datum"
    )
    if art:
        reason = "Nur Namenssuche · " + reason
    return cards, 0, reason


def template_spec(c):
    if c.get("_reference"):
        return "reference"
    kind = c.get("type_line", "")
    layout = c.get("layout", "normal")
    effects = set(c.get("frame_effects", []))
    frame = c.get("frame", "2015")
    side = "back" if c.get("_side") else "front"
    if (
        "Planeswalker" in kind
        and layout == "normal"
        and c.get("loyalty")
        and frame == "2015"
        and not effects
        and c.get("border_color") == "black"
        and not c.get("full_art")
        and len(c.get("printed_text", c.get("oracle_text", "")).strip().splitlines()) in (3, 4)
    ):
        return "pw"
    if (
        c.get("border_color") in ("borderless", "silver", "gold", "white")
        or c.get("full_art")
        or c.get("textless")
        or effects & {"showcase", "inverted", "enchantment", "shatteredglass", "nyxtouched"}
        or any(t in kind for t in ("Planeswalker", "Battle", "Saga", "Class —"))
    ):
        return "reference"
    if layout in ("transform", "modal_dfc") and c.get("_other"):
        return ("tf-" if layout == "transform" else "mdfc-") + side
    if layout not in ("normal", "mutate"):
        return "reference"
    if frame in ("1993", "1997"):
        return "normal-classic"
    if "miracle" in effects:
        return "miracle"
    if frame in ("2003", "future"):
        return "reference"
    if "extendedart" in effects:
        return "normal-extended"
    if "miracle" in effects or "Miracle" in c.get("keywords", []):
        return "miracle"
    if "Snow" in kind.split(" — ")[0].split():
        return "snow"
    if layout == "mutate":
        return "mutate"
    if (
        "universesbeyond" in effects
        or "universesbeyond" in c.get("promo_types", [])
        or c.get("set")
        in "40k who pip ltr ltc fin fic msh msc spm spe om1 om2 acr acd tmt tmc tla tle".split()
    ):
        return "UniversesBeyond"
    return "normal"


def locate(card, folder=None):
    spec = template_spec(card)
    if spec == "reference":
        return None
    roots = [Path(folder)] if folder else []
    roots.extend(Path(p) for p in SETTINGS.get("templates", []))
    roots += [ROOT / "templates"]
    for root in roots:
        path = root / (spec + ".psd")
        if path.is_file():
            return path
    if card.get("image_uris"):
        return None
    raise FileNotFoundError(f"{spec}.psd fehlt. Bitte den Vorlagenordner auswählen.")


def label(c):
    return f"{c['set'].upper()} {c['collector_number']}  ·  {c.get('set_name', '')}  ·  {c.get('released_at', '')}"


def type_label(c):
    if c.get("printed_type_line"):
        return c["printed_type_line"]
    line = c["type_line"]
    if c.get("lang") != "de":
        return line
    words = {
        "Instant": "Spontanzauber",
        "Sorcery": "Hexerei",
        "Land": "Land",
        "Creature": "Kreatur",
        "Artifact": "Artefakt",
        "Enchantment": "Verzauberung",
        "Artifact Creature": "Artefaktkreatur",
        "Enchantment Creature": "Verzauberungskreatur",
        "Artifact Land": "Artefaktland",
        "Basic Land": "Standardland",
        "Snow Land": "Verschneites Land",
        "Basic Snow Land": "Verschneites Standardland",
        "Equipment": "Ausrüstung",
        "Plains": "Ebene",
        "Island": "Insel",
        "Swamp": "Sumpf",
        "Mountain": "Gebirge",
        "Forest": "Wald",
        "Human": "Mensch",
        "Wizard": "Zauberer",
        "Dragon": "Drache",
        "God": "Gott",
        "Elf": "Elf",
        "Warrior": "Krieger",
        "Knight": "Ritter",
        "Rogue": "Räuber",
    }
    head, sep, sub = line.partition(" — ")
    legend = head.startswith("Legendary ")
    head = head.removeprefix("Legendary ")
    prefix = ""
    if legend:
        prefix = (
            "Legendäres "
            if head in ("Land", "Artifact", "Artifact Land")
            else "Legendärer "
            if head == "Planeswalker"
            else "Legendäre "
        )
    return prefix + words.get(head, head) + sep + " ".join(words.get(t, t) for t in sub.split())
