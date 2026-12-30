"""One position map for the editor and PDF writer. Indices always refer to the fronts."""

from collections import defaultdict
from dataclasses import replace

from proxycraft.sheets import SLOTS, reverse_slot

MAX_POSITION = 9998


def two_faces(row):
    return bool(
        row and row.card and row.card.get("layout") in ("modal_dfc", "transform")
    )


def custom_back(row, options):
    # A custom sleeve must never hide the playable side of a real two-faced card.
    if not row or two_faces(row):
        return None
    if (
        row.card
        and row.card.get("layout") == "transform"
        and row.card.get("card_faces")
    ):
        return None
    return row.back or options.back


def is_pair(row, options):
    return bool((options.duplex and two_faces(row)) or custom_back(row, options))


def placements(rows, options):
    """Pinned copies go first, then fill unreserved spaces in list order.

    Regrouping after a back or mode change can unite two previously independent
    slots. Keep the first reservation, and fill the next free slot for the other.
    """
    used = {True: set(), False: set()}
    next_free = {True: 0, False: 0}
    placed = {}
    groups = [is_pair(row, options) for row in rows]
    for i, (row, group) in enumerate(zip(rows, groups)):
        if not row or row.slot is None:
            continue
        if type(row.slot) is not int or not 0 <= row.slot <= MAX_POSITION:
            raise ValueError("Invalid sheet position")
        if row.slot not in used[group]:
            placed[i] = (group, row.slot)
            used[group].add(row.slot)
    for i, group in enumerate(groups):
        if i not in placed:
            while next_free[group] in used[group]:
                next_free[group] += 1
            placed[i] = (group, next_free[group])
            next_free[group] += 1
    # Never generate an entirely empty page (for example after removing its last card).
    page_numbers = {}
    for pair in (False, True):
        pages = sorted({slot // SLOTS for g, slot in placed.values() if g == pair})
        page_numbers[pair] = {page: n for n, page in enumerate(pages)}
    return [
        (g, page_numbers[g][pos // SLOTS] * SLOTS + pos % SLOTS)
        for g, pos in (placed[i] for i in range(len(rows)))
    ]


def by_page(places):
    groups = defaultdict(dict)
    for idx, (duplex, pos) in enumerate(places):
        groups[duplex, pos // SLOTS][pos % SLOTS] = idx
    return [(key, groups[key]) for key in sorted(groups)]


def fill_slots(items, positions):
    """Index rendered cards without inventing white card images for gaps."""
    if len(positions) != len(items) or len(set(positions)) != len(positions):
        raise ValueError("Invalid number of sheet slots")
    result = [None] * (max(positions, default=-1) + 1)
    for item, pos in zip(items, positions):
        result[pos] = item
    return result


def move(rows, options, source, target, *, back=False):
    """Reserve blanks within a sheet. Dragging onto an occupied cell exchanges the pair."""
    if not 0 <= target <= MAX_POSITION:
        raise ValueError("Invalid sheet position")
    if back:
        target = reverse_slot(target)
    places = placements(rows, options)
    group, previous = places[source]
    if previous == target:
        return rows
    result = list(rows)
    for i, (duplex, position) in enumerate(places):
        if duplex == group:
            slot = (
                target if i == source else previous if position == target else position
            )
            result[i] = replace(rows[i], slot=slot)
    return result


def reposition(writer, positions):
    if writer.items:
        writer.items = fill_slots(writer.items, positions)
