"""Conservative candidates for matching English printed typography to an edition."""

import json
import re
from functools import lru_cache
from pathlib import Path

from proxycraft.catalog import SETTINGS


@lru_cache(maxsize=8)
def _set_texts(path, mtime):
    """Keep only the short lookup table, never whole set documents in memory."""
    with path.open(encoding="utf-8-sig") as file:
        cards = json.load(file)["data"]["cards"]
    return {
        (
            item["identifiers"]["scryfallId"],
            item.get("faceName") or item["name"],
            item["number"],
        ): item["originalText"]
        for item in cards
        if item.get("language") == "English"
        and isinstance(item.get("originalText"), str)
        and item.get("identifiers", {}).get("scryfallId")
    }


def _comparison(text, card):
    # Compare complete sentences after a small set of equivalent terminology changes.
    # MTGJSON sometimes assigns the front text to both sides, or even to another card.
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    name = card["name"].replace("’", "'")
    if card.get("type_line", "").startswith(("Land", "Legendary Land")):
        text = text.replace("This land enters", name + " enters")
        text = text.replace("Sacrifice this land:", "Sacrifice " + name + ":")
        text = (
            text.replace("Discard this card:", "Discard " + name + ":")
            if "Channel —" in text
            else text
        )
    if "Creature" in card.get("type_line", ""):
        text = re.sub(r"\b[Tt]his creature\b", lambda _: name, text)
        # Some Oracle updates shortened a legendary creature's self-reference.
        # Only accept a matching edition record and a measured full-line fit.
        if "Legendary" in card["type_line"] and ", " in name:
            short = name.split(", ", 1)[0]
            text = re.sub(
                r"(?m)^" + re.escape(short) + r"(?= gets [+-]\d)", lambda _: name, text
            )
    text = re.sub(r"\b(enter|enters) the battlefield\b", r"\1", text)
    text = text.replace("converted mana cost", "mana value")
    text = text.replace("phased-out permanents", "phased out permanents")
    text = text.replace("then shuffle your library.", "then shuffle.")
    text = text.replace("equal to that card's mana value.", "equal to its mana value.")
    text = text.replace(
        "there are seven or more cards in your graveyard",
        "seven or more cards are in your graveyard",
    )
    text = text.replace(
        "Treasure token. (It's an artifact with \"{T}, Sacrifice this token:",
        "Treasure token. (It's an artifact with \"{T}, Sacrifice this artifact:",
    )
    return text


def printed_candidate(card, rules):
    """Return a possible original phrasing for verification against the scan.

    A candidate never replaces a field of the input card. The caller must additionally
    verify its actual line widths, paragraph boundaries and PhotoCraft text box.
    """
    if (
        card.get("lang") != "en"
        or card.get("_custom_text")
        or card.get("printed_text")
        or not rules
        or not card.get("name")
        or card.get("frame") != "2015"
    ):
        return rules
    code = card.get("set", "")
    name = card["name"]
    modern = "As this land enters, you may pay 3 life. If you don’t, it enters tapped."
    if (
        code == "mh3"
        and card.get("layout") == "modal_dfc"
        and card.get("_side") == 1
        and rules.startswith(modern + "\n")
    ):
        return (
            f"As {name} enters the battlefield, you may pay 3 life. "
            "If you don’t, it enters the battlefield tapped." + rules[len(modern) :]
        )
    if (
        code == "mdd"
        and card.get("type_line", "").startswith("Basic Land — ")
        and card.get("flavor_text")
        and re.fullmatch(r"\(\{T\}: Add \{[WUBRG]\}\.\)", rules)
    ):
        # This printing carries a translucent mana symbol behind the flavor text.
        return ""
    if (
        code == "neo"
        and "Channel —" in rules
        and "Legendary Land" in card.get("type_line", "")
    ):
        return rules.replace("Discard this card:", f"Discard {name}:")
    directory = SETTINGS.get("mtgjson")
    if not directory or not re.fullmatch(r"[a-z0-9]{2,8}", code):
        return rules
    try:
        path = Path(directory) / (code.upper() + ".json")
        index = _set_texts(path, path.stat().st_mtime_ns)
        original = index.get((card.get("id"), name, card.get("collector_number")))
        if original and _comparison(original, card) == _comparison(rules, card):
            return original
    except (OSError, KeyError, TypeError, AttributeError, ValueError):
        pass
    return rules
