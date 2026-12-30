"""Read public deck links and text exports without changing the selected printing."""

import json
import re
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID, uuid4

from proxycraft.catalog import HOME, TOKEN_LAYOUTS, USER_AGENT, api, printing, search

MAX_COPIES = 1000
TEXT_LIMIT = 1_000_000
LINK_LIMIT = 16_000_000
FALLBACK = "Alternativ die Deckliste mit Set und Sammlernummer als Text importieren."


@dataclass(frozen=True)
class CardSpec:
    name: str
    quantity: int = 1
    code: str = ""
    number: str = ""
    uid: str = ""
    lang: str = ""
    section: str = "main"
    source: str = "Text"

    @property
    def edition(self):
        return f"{self.code.upper()} {self.number}".strip()


@dataclass(frozen=True)
class Match:
    spec: CardSpec
    card: dict | None
    side: int = 0
    error: str = ""


def _check(items):
    if not items:
        raise ValueError("Keine Karten im gewählten Teil der Deckliste gefunden.")
    if sum(s.quantity for s in items) > MAX_COPIES:
        raise ValueError(f"Bitte höchstens {MAX_COPIES} Karten pro Import auswählen.")
    return items


def _spec(name, quantity=1, code="", number="", uid="", lang="", **options):
    name = " ".join(str(name or "").split())
    code = str(code or "").strip().lower()
    if code == "plist":  # Older Archidekt exports used this alias for The List.
        code = "plst"
    number = "" if number is None else str(number).strip()
    if not name or len(name) > 250 or "://" in name:
        raise ValueError("Kartennamen prüfen.")
    if (
        not re.fullmatch(r"[0-9]{1,4}", str(quantity))
        or not 1 <= int(quantity) <= MAX_COPIES
    ):
        raise ValueError(
            f"Ungültige Anzahl für {name}. Erlaubt sind 1 bis {MAX_COPIES}."
        )
    if (number and not code and not uid) or (
        code and not re.fullmatch(r"[a-z0-9]{2,8}", code)
    ):
        raise ValueError(f"Setcode für {name} prüfen.")
    if uid:
        try:
            uid = str(UUID(str(uid)))
        except ValueError as exc:
            raise ValueError(f"Ungültige Druck-ID für {name}.") from exc
    return CardSpec(
        name, int(quantity), code, number, uid or "", str(lang or "").lower(), **options
    )


def read_file(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(TEXT_LIMIT + 1)
    if len(raw) > TEXT_LIMIT:
        raise ValueError("Die Textdatei ist größer als 1 MB.")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if b"\x00" in raw:
        raise ValueError("Bitte eine Deckliste als Textdatei auswählen.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def _section(name):
    key = str(name).strip().casefold().rstrip(":").strip()
    if key in {
        "deck",
        "main",
        "main deck",
        "maindeck",
        "mainboard",
        "hauptdeck",
        "deckliste",
        "command zone",
        "commander",
        "commanders",
        "companion",
        "companions",
        "signature spell",
        "signature spells",
        "begleiter",
    }:
        return "main"
    if key in {"sb", "sideboard", "side board", "reserve"}:
        return "side"
    if key in {"token", "tokens", "spielsteine"}:
        return "tokens"
    if key in {
        "maybeboard",
        "maybe",
        "considering",
        "acquireboard",
        "wishlist",
        "extras",
        "nicht im deck",
        "scratchpad",
    }:
        return "skip"
    return ""


def _text_card(line, section):
    # Archidekt categories, Moxfield foil/commander tags and free-form notes.
    line = re.split(
        r"\s+(?:#|!Commander\b|!Sideboard\b)", line, maxsplit=1, flags=re.IGNORECASE
    )[0].strip()
    declared = re.search(r"\s+\[(de|en)\](?=\s|$)", line, re.IGNORECASE)
    line = re.sub(
        r"(?:\s+(?:\*[A-Za-z]+\*|\[[^\]]+\]|\(foil\)|\^[^^]*\^))+$",
        "",
        line,
        flags=re.IGNORECASE,
    )
    if re.match(r"^[-+]\d+(?:x)?\s+", line, re.IGNORECASE):
        raise ValueError("Anzahl bitte als positive ganze Zahl angeben.")
    qty = re.match(r"^(\d+)(?:[xX×]|\s+[x×](?=\s+[^(]))?\s+(.+)$", line)
    count, name = (qty[1], qty[2]) if qty else (1, line)
    # A number can be part of a name. Never treat a bare collector number as an ID.
    if re.match(r"^1996 World Champion\b", line, re.IGNORECASE):
        count, name = 1, line
    code = number = ""
    lang = declared[1] if declared else ""
    tag = re.fullmatch(r"\[([a-z0-9]{2,8})(?::([^\]]+))?\]\s+(.+)", name, re.IGNORECASE)
    suffix = re.fullmatch(
        r"(.+?)\s+\(([a-z0-9]{2,8})\)(?:\s+([\w★†+-]{1,16}))?(?:\s+(en|de))?",
        name,
        re.IGNORECASE,
    )
    if tag:
        code, number, name = tag.groups()
    elif suffix:
        name, code, number, language = suffix.groups()
        lang = language or lang
    if not name.strip() or re.fullmatch(r"[0-9]+[xX×]?", name):
        raise ValueError("Kartennamen ergänzen.")
    return _spec(name, count, code, number, lang=lang, section=section)


def parse_text(value, sideboard=False, tokens=False):
    if len(value) > TEXT_LIMIT:
        raise ValueError("Die Deckliste ist zu lang.")
    items, section = [], "main"
    for lineno, raw in enumerate(value.lstrip("\ufeff").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        heading = re.sub(r"^(?://|#+)\s*", "", line).strip("[] ")
        heading = re.sub(r"\s*\(\d+\)\s*$", "", heading)
        found = _section(heading)
        if found:
            section = found
            continue
        if line.startswith(("#", "//", ";")) or re.match(
            r"^(?:deck )?name\s*:", line, re.IGNORECASE
        ):
            continue
        prefix = re.match(
            r"^(SB|MB|MD|CMDR|Commander|Sideboard|Deck)\s*:\s*(.+)", line, re.IGNORECASE
        )
        group = section
        if prefix:
            group = _section(prefix[1]) or "main"
            line = prefix[2].strip()
        category = re.search(r"\s+\[([^\]]+)\]", line)
        if category and not re.fullmatch(
            r"[a-z0-9]+:[\w★+-]+", category[1], re.IGNORECASE
        ):
            first = category[1].split(",")[0]
            group = _section(first.split("{")[0]) or group
            if "{nodeck}" in first.casefold() and group not in {"side", "tokens"}:
                continue
        if re.search(r"\s+!Sideboard\b", line, re.IGNORECASE):
            group = "side"
        if (
            group == "skip"
            or (group == "side" and not sideboard)
            or (group == "tokens" and not tokens)
        ):
            continue
        try:
            items.append(_text_card(line, group))
        except ValueError as exc:
            raise ValueError(f"Zeile {lineno} – {exc}") from exc
    return _check(items)


def deck_endpoint(value):
    """Build the request from a recognized host and identifier, ignoring tracking parameters."""
    raw = value.strip()
    if "://" not in raw:
        raw = "https://" + raw
    parts = urlsplit(raw)
    host = parts.netloc.lower().removeprefix("www.")
    match = re.fullmatch(r"/decks/([A-Za-z0-9_-]{1,80})(?:/[^?#\s]*)?", parts.path)
    if (
        parts.scheme == "https"
        and match
        and not any(c.isspace() for c in value.strip())
    ):
        uid = match[1]
        if host == "archidekt.com" and uid.isdecimal():
            return "Archidekt", f"https://archidekt.com/api/decks/{uid}/"
        if host == "moxfield.com":
            return "Moxfield", f"https://api2.moxfield.com/v3/decks/all/{uid}"
    raise ValueError(
        "Bitte einen Archidekt- oder Moxfield-Decklink mit /decks/ eingeben."
    )


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download(service, endpoint):
    request = Request(
        endpoint,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    try:
        with build_opener(_NoRedirect()).open(request, timeout=20) as response:
            data = response.read(LINK_LIMIT + 1)
        if len(data) > LINK_LIMIT:
            raise ValueError("Deckantwort zu groß.")
        return json.loads(data)
    except HTTPError as exc:
        if exc.code == 429:
            reason = "Zu viele Anfragen. Bitte später erneut versuchen."
        elif exc.code in (401, 403, 404):
            reason = (
                "Deck privat, nicht gefunden oder Zugriff abgelehnt. Freigabe prüfen."
            )
        else:
            reason = "Deck momentan nicht erreichbar."
        raise ValueError(f"{service} (HTTP {exc.code}) · {reason} {FALLBACK}") from exc
    except (OSError, HTTPException, ValueError) as exc:
        raise ValueError(f"Keine lesbare Deckliste von {service}. {FALLBACK}") from exc


def _online_card(service, group, row):
    card = row["card"]
    lang = card.get("lang")
    if service == "Archidekt":
        oracle = card.get("oracleCard") or {}
        name = oracle.get("name") or card.get("displayName")
        uid = card.get("uid") or card.get("scryfallId")
        code = (card.get("edition") or {}).get("editioncode")
        number = card.get("collectorNumber")
        # A printing ID already identifies a language. The oracle language can
        # differ, so use it only as a last resort for set/number lookup.
        if not (lang or uid):
            lang = oracle.get("lang")
    else:
        name = card.get("name")
        uid = card.get("scryfall_id") or card.get("scryfallId")
        code = card.get("set")
        number = card.get("cn", card.get("collector_number"))
    if not uid and not (code and number is not None and str(number).strip()):
        raise ValueError(
            f"{service} liefert keine eindeutige Ausgabe für {name}. {FALLBACK}"
        )
    return _spec(
        name, row["quantity"], code, number, uid, lang, section=group, source=service
    )


def _moxfield_tokens(data, items):
    """Some decks only expose associated tokens outside the explicit board.

    The service also lists ordinary cards under 'tokens'. Never import these
    or add an extra copy when the deck already specifies a quantity.
    """
    existing = {s.uid or s.edition for s in items}
    for card in data.get("tokens") or []:
        if card.get("layout") not in TOKEN_LAYOUTS:
            continue
        spec = _online_card("Moxfield", "tokens", {"quantity": 1, "card": card})
        key = spec.uid or spec.edition
        if key not in existing:
            existing.add(key)
            items.append(spec)


def parse_online(service, data, sideboard=False, tokens=False):
    result = []
    try:
        if service == "Moxfield":
            boards = data["boards"]
            order = ["commanders", "mainboard", "companions", "signatureSpells"]
            if sideboard:
                order.append("sideboard")
            if tokens:
                order.append("tokens")
            for key in order:
                rows = (boards.get(key) or {}).get("cards") or {}
                group = _section(key) or "main"
                values = rows.values() if isinstance(rows, dict) else rows
                result.extend(_online_card(service, group, row) for row in values)
            if tokens:
                _moxfield_tokens(data, result)
        elif service == "Archidekt":
            excluded = {
                c["name"]
                for c in data.get("categories", [])
                if c.get("includedInDeck") is False
            }
            groups = {"commander": [], "main": [], "side": [], "tokens": []}
            for row in data["cards"]:
                if row.get("deletedAt"):
                    continue
                names = row.get("categories") or []
                tags = {_section(c) for c in names}
                if "skip" in tags:
                    continue
                if "side" in tags:
                    if not sideboard:
                        continue
                    group = "side"
                elif "tokens" in tags:
                    if not tokens:
                        continue
                    group = "tokens"
                elif names and all(c in excluded for c in names):
                    continue
                else:
                    group = (
                        "commander"
                        if any(c.casefold() == "commander" for c in names)
                        else "main"
                    )
                groups[group].append(_online_card(service, group, row))
            result = [item for section in groups.values() for item in section]
        else:
            raise ValueError("Unbekannter Deckdienst.")
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError(f"Deckdaten von {service} unvollständig. {FALLBACK}") from exc
    return _check(result)


def read_deck(value, sideboard=False, tokens=False):
    value = value.strip()
    if re.match(
        r"^(?:\w+://|(?:www\.)?(?:moxfield|archidekt)\.com/)", value, re.IGNORECASE
    ):
        service, endpoint = deck_endpoint(value)
        return parse_online(service, download(service, endpoint), sideboard, tokens)
    return parse_text(value, sideboard, tokens)


def _key(value):
    text = (value or "").casefold().replace("’", "'").replace("æ", "ae")
    return " ".join(re.sub(r"\s*//\s*", " // ", text).split())


def _names(card):
    return {
        _key(item.get(key))
        for item in [card, *card.get("card_faces", [])]
        for key in ("name", "printed_name", "flavor_name")
        if item.get(key)
    }


def _verify(spec, card, lang=None):
    if (
        (spec.uid and spec.uid != card.get("id"))
        or (spec.code and spec.code != card.get("set"))
        or (
            spec.number
            and spec.number.casefold()
            != str(card.get("collector_number", "")).casefold()
        )
        or (lang and lang != card.get("lang"))
    ):
        raise ValueError(f"Abweichende Druckversion für {spec.name} {spec.edition}.")
    if _key(spec.name) not in _names(card):
        raise ValueError(
            f"Ausgabe gehört zu „{card.get('name')}“. Kartennamen und Set prüfen."
        )
    faces = card.get("card_faces") or []
    if not card.get("image_uris") and not (
        faces and all(f.get("image_uris") for f in faces)
    ):
        raise ValueError("Für diese Ausgabe fehlt die Bildreferenz.")
    return card


def requested_side(spec, card):
    """Keep the back when a user explicitly names just that face."""
    faces = card.get("card_faces") or []
    if len(faces) == 2 and faces[1].get("image_uris"):
        name = _key(spec.name)
        if name in _names(faces[1]) and name not in _names(faces[0]):
            return 1
    return card.get("_token_side", 0)


def gallery_spec(value):
    """One typed name or one line copied from an export, without deck headings."""
    return _text_card(value.strip(), "main")


def gallery_prints(spec, language):
    """Offer the gallery for a plain name, or enforce the typed edition."""
    if spec.number:
        return [resolve_card(spec, language)]
    cards = search(spec.name, spec.lang or language)
    if not spec.code:
        return cards
    filtered = [
        c for c in cards if c.get("set") == spec.code and _key(spec.name) in _names(c)
    ]
    if not filtered:
        raise ValueError(f"Keine passende Ausgabe in {spec.code.upper()} gefunden.")
    return filtered


def resolve_card(spec, language="en"):
    """ID and set/number are constraints. Only a bare name allows choosing a default print."""
    if spec.uid:
        return _verify(spec, api("/cards/" + spec.uid), spec.lang)
    lang = spec.lang or language
    if spec.number:
        return _verify(spec, printing(spec.code, spec.number, lang), lang)
    if not spec.code and lang == "en" and spec.section != "tokens":
        try:
            candidate = api("/cards/named?" + urlencode({"exact": spec.name}))
            if not candidate.get("digital") and candidate.get("layout") not in {
                "art_series",
                "token",
            }:
                return _verify(spec, candidate, lang)
        except ValueError:
            pass
    name = spec.name.split("//")[0].strip()
    if spec.section == "tokens":
        name += " Token"
    candidates = [
        c
        for c in search(name, lang)
        if _key(spec.name) in _names(c) and (not spec.code or c.get("set") == spec.code)
    ]
    if not candidates:
        raise ValueError(
            "Keine passende Druckversion gefunden. Name, Sprache und Set prüfen."
        )
    if spec.code and len({c.get("id") for c in candidates}) > 1:
        raise ValueError(
            "Mehrere Ausgaben im selben Set. Sammlernummer ergänzen oder Motiv auswählen."
        )
    return _verify(spec, candidates[0], lang)


def resolve_deck(specs, language="en", notify=lambda *_: None, cancel=None):
    """Keep row order and quantities. A failed match remains visible for manual correction."""
    from concurrent.futures import CancelledError

    cache = {}
    matches = []
    for i, spec in enumerate(_check(specs)):
        if cancel is not None and cancel.is_set():
            raise CancelledError()
        notify(i, len(specs), spec.name)
        key = (spec.name, spec.code, spec.number, spec.uid, spec.lang, spec.section)
        if key not in cache:
            try:
                card = resolve_card(spec, language)
                cache[key] = (card, requested_side(spec, card), "")
            except (OSError, ValueError, KeyError, HTTPException) as exc:
                cache[key] = (None, 0, str(exc) or "Ausgabe nicht verfügbar.")
        matches.append(Match(spec, *cache[key]))
    if cancel is not None and cancel.is_set():
        raise CancelledError()
    return matches


def snapshot(matches, root=None):
    """Make each copy addressable in an export log, without saving URLs or account data."""
    from proxycraft.batch import Entry

    _check([m.spec for m in matches])
    root = Path(root) if root is not None else HOME / "Drucklisten"
    root.mkdir(exist_ok=True, parents=True)
    dest = root / uuid4().hex[:16]
    entries = []
    with TemporaryDirectory(dir=root) as tmp:
        for match in matches:
            spec, card = match.spec, match.card
            title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", spec.name)[:80].strip(". ")
            label = spec.source + (
                " · Druck gewählt" if spec.uid or spec.number else " · nach Name"
            )
            if not card:
                label = "Ausgabe wählen · " + (match.error or "Druck nicht gefunden")
            data = dict(
                card or {"name": spec.name},
                _proxycraft_side=match.side,
                _proxycraft_source=label,
            )
            for _ in range(spec.quantity):
                filename = f"{len(entries) + 1:04} - {title}.json"
                (Path(tmp) / filename).write_text(
                    json.dumps(data, ensure_ascii=False), "utf-8"
                )
                entries.append(Entry(dest / filename, card, match.side, reason=label))
        Path(tmp).rename(dest)
    return entries


def export_text(entries):
    """Keep the per-position order. Text lists describe the edition, not local image files."""
    lines = ["Deck"]
    for index, entry in enumerate(entries, 1):
        card = entry.card if entry else None
        if (
            not card
            or not all(card.get(k) for k in ("set", "collector_number", "name"))
            or card.get("lang") not in {"en", "de"}
            or entry.art
            or entry.second_art
            or entry.back
            or entry.slot is not None
            or entry.locked
            or entry.second_locked
            or card.get("_type_adjust")
            or any(
                f.get("_custom_text") or f.get("_type_adjust")
                for f in card.get("card_faces", [])
            )
            or entry.direct
            or entry.side
            or card.get("_custom_text")
        ):
            raise ValueError(
                f"Platz {index} lässt sich nicht verlustfrei als Text speichern. "
                "Bitte eine deutsche oder englische Ausgabe ohne eigene Datei wählen."
            )
        name = card["name"]
        number = card["collector_number"]
        lang = card["lang"]
        code = card["set"].upper()
        line = f"1 {name} ({code}) {number} [{lang}]"
        restored = _text_card(line, "main")
        if (
            restored.name != name
            or restored.number != number
            or restored.code != code.lower()
            or restored.lang != lang
        ):
            raise ValueError(f"Platz {index} hat ein nicht unterstütztes Textformat.")
        lines.append(line)
    if not 1 < len(lines) <= MAX_COPIES + 1:
        raise ValueError(f"Die Druckliste muss 1 bis {MAX_COPIES} Karten enthalten.")
    return "\n".join(lines) + "\n"
