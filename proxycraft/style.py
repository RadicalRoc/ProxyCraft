"""Non-destructive deck and per-face styling. No mutation of catalogue or history objects."""

from dataclasses import replace
from math import isfinite

from proxycraft.catalog import face, standard_frame

FIELDS = {
    "name",
    "mana_cost",
    "type_line",
    "oracle_text",
    "flavor_text",
    "power",
    "toughness",
    "printed_text",
    "printed_name",
    "printed_type_line",
    "loyalty",
}
ADJUST = {"size": (0, 14), "leading": (0, 22), "x": (-8, 8), "y": (-8, 8)}


def checked_adjustment(data):
    if not isinstance(data, dict) or data.keys() - ADJUST.keys():
        raise ValueError("Invalid type settings")
    for key, raw in data.items():
        minimum, maximum = ADJUST[key]
        if (
            type(raw) not in (int, float)
            or not isfinite(raw)
            or not minimum <= raw <= maximum
            or (key in ("size", "leading") and raw and raw < 3)
        ):
            raise ValueError(f"{key} · {minimum} – {maximum}")
    return {k: v for k, v in data.items() if v}


def checked_crop(data):
    if len(data) != 4 or any(
        type(v) not in (float, int) or not 0 <= v <= 1 for v in data
    ):
        raise ValueError("Invalid illustration crop")
    left, top, right, bottom = data
    if right - left < 0.04 or bottom - top < 0.04:
        raise ValueError("Crop too small")
    return list(data)


def edit_face(entry, side, *, updates=None, adjustment=None, crop=None):
    if not entry.card:
        raise ValueError("Select an edition first")
    card = entry.card.copy()
    part = card
    if card.get("card_faces") and card["card_faces"][0].get("image_uris"):
        card["card_faces"] = [dict(f) for f in card["card_faces"]]
        part = card["card_faces"][side]
    elif side:
        raise ValueError("Missing card back")
    if updates:
        if set(updates) - FIELDS or any(
            not isinstance(s, str) or len(s) > 10000 for s in updates.values()
        ):
            raise ValueError("Invalid text fields")
        if "name" in updates:
            card.setdefault("_printed_name", card["name"])
        part.update(updates)
        part["_custom_text"] = True
    if adjustment is not None:
        part.pop("_type_adjust", None)
        if values := checked_adjustment(adjustment):
            part["_type_adjust"] = values
    if crop is not None:
        part.pop("_crop", None)
        if crop:
            part["_crop"] = checked_crop(crop)
    return replace(entry, card=card, direct=False)


def apply_style(entry, options):
    if not entry.card or (not options.modern and not options.hide_flavor):
        return entry
    card = entry.card.copy()
    parts = [card]
    if card.get("card_faces") and card["card_faces"][0].get("image_uris"):
        card["card_faces"] = [dict(f) for f in card["card_faces"]]
        parts = card["card_faces"]
    for i, part in enumerate(parts):
        if options.hide_flavor and part.get("flavor_text"):
            part["_hidden_flavor"] = part["flavor_text"]
            part["flavor_text"] = ""
        if options.modern and standard_frame(face(card, i)):
            part["_modern"] = True
    return replace(entry, card=card)


def unify_basics(rows, selected=()):
    """Use one printing per exact basic land name and language. Never replace a locked copy."""

    def key(row):
        c = row.card or {}
        if row.direct or "Basic Land" not in c.get("type_line", ""):
            return None
        return c["name"], c.get("lang")

    choices = {}
    for i in [*selected, *range(len(rows))]:
        row = rows[i]
        if name := key(row):
            choices.setdefault(name, row)
    result = []
    for row in rows:
        preferred = choices.get(key(row))
        if preferred and not row.locked and row is not preferred:
            row = replace(preferred, slot=row.slot, back=row.back)
        result.append(row)
    return result
