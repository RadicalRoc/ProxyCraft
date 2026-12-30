"""Resolve token relationships without treating a token as a new token generator."""

from collections import defaultdict
from dataclasses import dataclass
from http.client import HTTPException
from uuid import UUID

from proxycraft.catalog import api, face, TOKEN_LAYOUTS
from proxycraft.decks import CardSpec, Match


@dataclass(frozen=True)
class Suggestion:
    match: Match
    creators: tuple
    present: bool


def key(card):
    return (
        card["name"].casefold(),
        card.get("type_line"),
        card.get("power"),
        card.get("toughness"),
        tuple(sorted(card.get("colors", []))),
        " ".join((card.get("oracle_text") or "").split()),
    )


def suggestions(entries, cancel=None):
    references = defaultdict(set)
    existing = set()
    oracles = set()
    warnings = []
    for row in entries:
        c = row.card or {}
        if c.get("layout") in TOKEN_LAYOUTS:
            token = face(c, row.side)
            existing.add(key(token))
            if token.get("oracle_id"):
                oracles.add(token["oracle_id"])
            continue
        if not c:
            continue
        for part in c.get("all_parts") or []:
            if part.get("component") != "token":
                continue
            try:
                uid = str(UUID(str(part["id"])))
                references[uid, part["name"]].add(c["name"])
            except (KeyError, ValueError):
                warnings.append(c["name"])
    groups = {}
    for (uid, title), providers in references.items():
        if cancel and cancel.is_set():
            return [], []
        try:
            card = api("/cards/" + uid)
            if card["id"] != uid or card.get("layout") not in TOKEN_LAYOUTS:
                raise ValueError()
            side = 0
            if card.get("layout") == "double_faced_token":
                side = next(
                    (
                        i
                        for i, f in enumerate(card.get("card_faces", []))
                        if f["name"].casefold() == title.casefold()
                    ),
                    0,
                )
            token = face(card, side)
            kind = key(token)
            if kind not in groups:
                spec = CardSpec(
                    token["name"],
                    1,
                    card["set"],
                    card["collector_number"],
                    uid,
                    card["lang"],
                    "tokens",
                    "Token",
                )
                groups[kind] = [
                    Match(spec, card, side),
                    set(),
                    kind in existing or token.get("oracle_id") in oracles,
                ]
            groups[kind][1].update(providers)
        except (ValueError, TypeError, KeyError, OSError, HTTPException, IndexError):
            warnings.append(title)
    items = [
        Suggestion(m, tuple(sorted(owners)), present)
        for m, owners, present in groups.values()
    ]
    return sorted(items, key=lambda s: (s.present, s.match.spec.name)), warnings
