"""A compact list keeps searchable card data separate from the fitted display text."""

import re
from functools import lru_cache
from tkinter import font, ttk

from PIL import Image

from proxycraft import theme
from proxycraft.catalog import cache_file, face
from proxycraft.i18n import t


def fit(value, width, measure):
    if measure(value) <= width:
        return value
    lo, hi = 0, len(value)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(value[:mid] + "…") <= width:
            lo = mid
        else:
            hi = mid - 1
    return value[:lo].rstrip() + "…"


def compact_set(value):
    if value in ("Finished card", "Fertige Karte"):
        return t("Ready", "Fertig")
    slot = re.fullmatch(
        r"(MDFC|Sheet|Bogen) (\d+) · (?:Slot|Platz) (\d+)(?: / \d+)?", value
    )
    if slot:
        return ("DF " if slot[1] == "MDFC" else "") + slot[2] + " · " + slot[3]
    match = re.fullmatch(r"(?:DF )?([A-Z0-9]+)\s+([^ ]+)\s+·\s+[A-Z]{2,3}", value)
    if match:
        return " ".join(match.groups())
    return value


def cached_thumbnails(entries):
    """Read only Scryfall references already on disk. Scrolling never downloads."""
    for index, entry, side in entries:
        try:
            urls = face(entry.card, side).get("image_uris", {})
            url = urls.get("normal") or urls.get("small") or urls.get("png")
            if url:
                with Image.open(cache_file(url, "jpg")) as image:
                    image.draft("RGB", (45, 63))
                    yield (
                        index,
                        image.convert("RGB").resize((20, 28), Image.Resampling.LANCZOS),
                    )
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            Image.DecompressionBombError,
        ):
            continue


class QueueTable(ttk.Treeview):
    def __init__(self, parent):
        super().__init__(
            parent,
            columns=("name", "state", "caption", "edition"),
            displaycolumns=("caption", "edition"),
            show="tree headings",
            height=7,
            selectmode="extended",
            style="Queue.Treeview",
        )
        self.metrics = font.Font(self, font=theme.body(15))
        self.column("#0", width=36, minwidth=36, stretch=False)
        self.heading("caption", text=t("Card", "Karte"), anchor="w")
        self.column("caption", width=135, minwidth=100, stretch=True)
        self.heading("edition", text=t("Printing", "Ausgabe"), anchor="e")
        self.column("edition", width=79, minwidth=65, stretch=False, anchor="e")
        self.tag_configure("review", foreground=theme.DANGER)
        self.tag_configure("chosen", foreground=theme.BODY)
        self.dimensions = (135, 79)
        self.measure = lru_cache(maxsize=4096)(self.metrics.measure)
        # ttk stretches the columns after <Configure> and the class bindings.
        self.pending = None
        for event in ("<Map>", "<Configure>", "<ButtonRelease-1>"):
            self.bind(event, self.schedule, add="+")

    def schedule(self, event=None):
        if self.pending is None:
            self.pending = self.after_idle(self.reflow)

    def format_values(self, name, state):
        w1, w2 = self.dimensions
        caption = fit(str(name), w1 - 11, self.measure)
        code = compact_set(str(state))
        if code != state and self.measure(code) > w2 - 9 and " · " not in code:
            code = code.partition(" ")[0]
        edition = fit(code, w2 - 9, self.measure)
        return caption, edition

    def insert(self, parent, index, iid=None, **kw):
        name, state = kw["values"]
        kw["values"] = (name, state, *self.format_values(name, state))
        return super().insert(parent, index, iid=iid, **kw)

    def set(self, item, column=None, value=None):
        answer = super().set(item, column, value)
        if value is not None and column in ("name", "state"):
            self.relabel(item)
        return answer

    def relabel(self, item):
        name, state = self.item(item, "values")[:2]
        caption, edition = self.format_values(name, state)
        super().set(item, "caption", caption)
        super().set(item, "edition", edition)

    def reflow(self, event=None):
        self.pending = None
        size = self.column("caption", "width"), self.column("edition", "width")
        if size != self.dimensions:
            self.dimensions = size
            for row in self.get_children():
                self.relabel(row)

    def destroy(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
        super().destroy()
