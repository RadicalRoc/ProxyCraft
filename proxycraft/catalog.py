"""Resolve printings and template families. Private artwork never leaves the machine."""

import hashlib
import json
import os
import re
import sys
import time
from functools import lru_cache
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
from proxycraft import __version__ as VERSION

USER_AGENT = f"ProxyCraft/{VERSION} (github.com/RadicalRoc/ProxyCraft)"
HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ProxyshopPhotoCraft"
CONFIG = HOME / "settings.json"
if (
    not getattr(sys, "frozen", False)
    and (HOME / "addons312").is_dir()
    and sys.version_info[:2] == (3, 12)
    and sys.prefix == sys.base_prefix
):
    sys.path.append(str(HOME / "addons312"))
import cv2
import numpy as np
from PIL import Image, ImageOps

try:
    SETTINGS = json.loads(CONFIG.read_text("utf-8-sig")) if CONFIG.exists() else {}
    if not isinstance(SETTINGS, dict):
        SETTINGS = {}
except (OSError, ValueError):
    SETTINGS = {}
APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else ROOT
DEFAULT_OUTPUT = (
    Path.home() / "Documents" / "ProxyCraft"
    if getattr(sys, "frozen", False)
    else ROOT / "out"
)

RENDER_FONTS = (
    "BelerenProxy-Bold.ttf",
    "Beleren Small Caps.ttf",
    "PlantinMTProRg.TTF",
    "PlantinMTProRgIt.TTF",
    "PlantinMTProBold.TTF",
    "PlantinMTProSemiBdIt.TTF",
    "Gotham-Medium.otf",
    "Proxyglyph.ttf",
    "mana.ttf",
    "MagictheGathering.TTF",
    "Matrix-Bold.ttf",
)


def font_path(filename, folder=None):
    """Find a user-supplied font by exact filename. Never substitute arbitrary typefaces."""
    location = folder if folder is not None else SETTINGS.get("fonts")
    roots = [Path(location)] if location else []
    roots.extend((APP_DIR / "fonts", ROOT / "fonts", HOME / "fonts"))
    if os.name == "nt":
        roots.extend(
            (
                Path(os.getenv("LOCALAPPDATA", Path.home()))
                / "Microsoft/Windows/Fonts",
                Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts",
            )
        )
    return next(
        (root / filename for root in roots if (root / filename).is_file()),
        roots[0] / filename,
    )


INDEX = HOME / "card_index.npz"
INDEX_URL = (
    "https://raw.githubusercontent.com/KarimLeexz/ManaMesh/"
    "72c99fefa47f480e5c1a93a4fe885d49e1c26458/card_index.npz"
)
INDEX_SHA = "d3feea29d9531f01e7ff5f62842f0bef84c51d015238d6188b2e62ea647078e9"
API = "https://api.scryfall.com"
_last = 0
_fetch_lock = Lock()


def cache_file(url, kind):
    return HOME / "cache" / (hashlib.sha256(url.encode()).hexdigest() + "." + kind)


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
    cache = cache_file(url, kind)
    if cache.exists() and time.time() - cache.stat().st_mtime < age:
        return cache.read_bytes()
    with _fetch_lock:
        time.sleep(max(0, 0.13 - (time.monotonic() - _last)))
        _last = time.monotonic()
    req = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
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
    code, number, language = (
        code.strip().lower(),
        number.strip(),
        language.strip().lower(),
    )
    if not re.fullmatch(r"[a-z0-9]{2,8}", code) or not re.fullmatch(
        r"[\w★+-]{1,14}", number
    ):
        raise ValueError("Set und Sammlernummer prüfen.")
    if language not in ("de", "en"):
        raise ValueError("Sprache muss de oder en sein.")
    # Scryfall's collector route is case-sensitive for The List ("SET-123").
    prefix, dash, remainder = number.partition("-")
    if code == "plst" and dash:
        number = prefix.upper() + dash + remainder
    try:
        card = api(f"/cards/{code}/{quote(number)}/{language}")
    except ValueError as exc:
        if number == number.lower() or getattr(exc.__cause__, "code", None) != 404:
            raise
        card = api(f"/cards/{code}/{quote(number.lower())}/{language}")
    if (card["set"], card["collector_number"].lower(), card["lang"]) != (
        code,
        number.lower(),
        language,
    ):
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


TOKEN_LAYOUTS = {"token", "double_faced_token"}
TOKEN_WORD = r"(?:tokens?|spielsteine?)"
TOKEN_ALIASES = {
    "schatz": "Treasure",
    "speise": "Food",
    "hinweis": "Clue",
    "kopie": "Copy",
    "gestaltwandler": "Shapeshifter",
    "soldat": "Soldier",
    "blut": "Blood",
    "eichhörnchen": "Squirrel",
}


def token_query(text):
    """Distinguish a request for a token from a card with the same name."""
    name = text.strip().replace('"', "")
    match = re.fullmatch(
        rf"{TOKEN_WORD}[\s:–-]+(.+)|(.+?)[\s:–-]+{TOKEN_WORD}", name, re.I
    )
    if match:
        name = (match[1] or match[2]).strip()
    return name, bool(match)


@lru_cache(maxsize=1)
def token_names():
    # Only use known labels for background lookups. Never send arbitrary filenames.
    names = set(
        "Treasure Food Clue Blood Copy Robot Shapeshifter Soldier Zombie Spirit Goblin Beast Saproling Squirrel Angel Demon Dragon Wolf Cat".casefold().split()
    )
    names.update(TOKEN_ALIASES)
    names.add("robot villain")
    for file in (HOME / "cache").glob("*.json"):
        try:
            payload = json.loads(file.read_bytes())
            for card in payload.get("data", [payload]):
                for part in card.get("all_parts", []):
                    if part.get("component") == "token":
                        names.add(part["name"].casefold())
                if card.get("layout") in TOKEN_LAYOUTS:
                    names.update(card["name"].casefold().split(" // "))
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            continue
    return names


def token_filename(path):
    name = re.sub(r"^\d+\s*[-–]\s*", "", Path(path).stem)
    base, explicit = token_query(name)
    if explicit or base.casefold() in token_names():
        return name
    return ""


def _prints(query):
    url = (
        API
        + "/cards/search?"
        + urlencode(dict(q=query, unique="prints", order="released", dir="desc"))
    )
    cards = []
    for _ in range(8):
        try:
            page = json.loads(fetch(url))
        except ValueError as exc:
            if cards or getattr(exc.__cause__, "code", None) != 404:
                raise
            return []
        cards.extend(page["data"])
        if not page["has_more"]:
            break
        url = page["next_page"]
    return cards


def _tokens(cards, name):
    results = []
    for c in cards:
        if c.get("layout") == "token":
            results.append(c)
        elif c.get("layout") == "double_faced_token":
            for i, f in enumerate(c.get("card_faces", [])):
                if any(
                    (f.get(key) or "").casefold() == name.casefold()
                    for key in ("name", "printed_name")
                ):
                    results.append(dict(c, _token_side=i))
    return results


def search(name, lang):
    name, explicit = token_query(name)
    if not name or len(name) > 200:
        raise ValueError("Bitte einen Kartennamen angeben.")
    alias = TOKEN_ALIASES.get(name.casefold(), name)
    # Scryfall excludes tokens by default. Keep normal cards first for ambiguous names.
    if not explicit:
        query = f'!"{name}" lang:{lang} game:paper'
        try:
            cards = _prints(query + " include:extras")
        except OSError:
            # Offline, earlier versions may have cached only the regular query.
            cards = _prints(query)
        regular = [
            c
            for c in cards
            if c.get("layout") not in TOKEN_LAYOUTS | {"art_series", "front_card"}
        ]
        tokens = _tokens(cards, name)
        themes = [c for c in cards if c.get("layout") == "front_card"]
        if regular or tokens or themes:
            return regular + tokens + themes
    if explicit or lang != "en" or alias != name:
        for language in dict.fromkeys((lang, "en")):
            key = alias if language == "en" else name
            tokens = _tokens(
                _prints(f'!"{key}" t:token lang:{language} game:paper'), key
            )
            if tokens:
                return tokens
    if explicit:
        raise ValueError(
            "Kein passender Spielstein gefunden. Englischen Token-Namen prüfen."
        )
    resolved = api("/cards/named?" + urlencode({"fuzzy": name}))
    if resolved["name"].casefold() != name.casefold():
        cards = _prints(
            "oracleid:" + resolved["oracle_id"] + f" lang:{lang} game:paper"
        )
        if cards:
            return cards
    raise ValueError("Keine Papierausgabe gefunden.")


def match_token(path, cards):
    """Compare a bounded preview page and reject uncertain or lookalike prints."""
    import io

    def thumbnail(source):
        with Image.open(source) as image:
            image.draft("RGB", (980, 1360))
            return np.asarray(image.convert("RGB").resize((488, 680)), dtype=np.int16)[
                6:-6, 6:-6
            ]

    def ref(c):
        return face(c, c.get("_token_side", 0))

    def score(c):
        url = ref(c)["image_uris"]["normal"]
        image = thumbnail(io.BytesIO(fetch(url, "jpg", 30 * 86400)))
        return float(np.abs(sample - image).mean()), image, c

    tokens = [c for c in cards if c.get("layout") in TOKEN_LAYOUTS]
    if not tokens:
        return None
    candidates = tokens[:8] + [c for c in cards if c.get("layout") == "front_card"][:1]
    try:
        sample = thumbnail(path)
        matches = [score(c) for c in candidates]
        best, image, card = min(matches, key=lambda x: x[0])
        if best > 6:
            return None
        art = ref(card).get("illustration_id")
        related = [
            c for c in tokens[8:] if art and ref(c).get("illustration_id") == art
        ]
        if len(related) > 4:
            return None
        matches.extend(score(c) for c in related)
        best, image, card = min(matches, key=lambda x: x[0])
        for distance, other, c in matches:
            if card is c or distance > best + 3:
                continue
            # Reprints can differ only in a few digits of the collector number.
            mask = np.max(np.abs(image - other), axis=2) > 70
            if (
                mask.sum() < 32
                or np.abs(sample[mask] - image[mask]).mean() + 35
                >= np.abs(sample[mask] - other[mask]).mean()
            ):
                return None
        return card
    except (OSError, KeyError, ValueError):
        return None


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
            key: raw[key]
            for key in ("hashes", "sets", "numbers", "names", "faces", "scryfall_ids")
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
    if art and (hint := name or token_filename(art)):
        if token_query(hint)[1] or hint.casefold() in token_names():
            candidates = search(hint, lang)
            matched = match_token(art, candidates)
            if matched:
                return (
                    [matched] + [c for c in candidates if c is not matched],
                    matched.get("_token_side", 0),
                    "Druckbild abgeglichen",
                )
            if candidates and candidates[0].get("layout") in TOKEN_LAYOUTS:
                return (
                    candidates,
                    candidates[0].get("_token_side", 0),
                    "Kein eindeutiges Druckbild · Ausgabe wählen",
                )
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
    if found and found.get("layout") == "front_card":
        for c in cards:
            if c.get("id") == found.get("id"):
                return (
                    [c] + [other for other in cards if other is not c],
                    0,
                    "Artwork zugeordnet",
                )
    if cards[0].get("layout") in TOKEN_LAYOUTS:
        return (
            cards,
            cards[0].get("_token_side", 0),
            f"{len(cards)} Ausgaben · Spielsteine zuerst",
        )
    if found and found.get("oracle_id") == cards[0].get("oracle_id"):
        artwork = face(found, side).get("illustration_id")
        same = [
            c
            for c in cards
            if artwork and face(c, side).get("illustration_id") == artwork
        ]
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
    if c.get("_modern") and (modern := standard_frame(c)):
        return modern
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
        and len(c.get("printed_text", c.get("oracle_text", "")).strip().splitlines())
        in (3, 4)
    ):
        return "pw"
    if (
        c.get("border_color") in ("borderless", "silver", "gold", "white")
        or c.get("full_art")
        or c.get("textless")
        or effects
        & {"showcase", "inverted", "enchantment", "shatteredglass", "nyxtouched"}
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


def standard_frame(card):
    """Only conventional rules boxes can be set on an alternate PSD."""
    if (
        card.get("textless")
        or card.get("_raster")
        or not (card.get("image_uris") or {}).get("art_crop")
    ):
        return None
    kind = card.get("type_line") or ""
    if not kind or any(
        t in kind for t in ("Planeswalker", "Battle", "Saga", "Class —")
    ):
        return None
    if card.get("layout") == "normal" and not card.get("card_faces"):
        return "normal"
    if card.get("layout") in ("transform", "modal_dfc") and card.get("_other"):
        prefix = "mdfc-" if card["layout"] == "modal_dfc" else "tf-"
        return prefix + ("back" if card.get("_side") else "front")
    return None


def locate(card, folder=None, *, standard=False):
    spec = standard_frame(card) if standard else template_spec(card)
    if not spec or spec == "reference":
        return None
    roots = [Path(folder)] if folder else []
    roots.extend(Path(p) for p in SETTINGS.get("templates", []))
    roots += [APP_DIR / "templates", ROOT / "templates", HOME / "templates"]
    for root in roots:
        path = root / (spec + ".psd")
        if path.is_file():
            return path
    if card.get("image_uris"):
        return None
    raise FileNotFoundError(f"{spec}.psd fehlt. Bitte den Vorlagenordner auswählen.")


def edition_kind(c):
    if c.get("layout") in TOKEN_LAYOUTS:
        return "Token"
    if c.get("layout") == "front_card":
        return "Themenkarte"
    return ""


def label(c):
    prefix = (
        f"{edition_kind(c)} · {c.get('lang', '').upper()} · " if edition_kind(c) else ""
    )
    return (
        prefix
        + f"{c['set'].upper()} {c['collector_number']}  ·  {c.get('set_name', '')}  ·  {c.get('released_at', '')}"
    )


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
    return (
        prefix
        + words.get(head, head)
        + sep
        + " ".join(words.get(t, t) for t in sub.split())
    )
