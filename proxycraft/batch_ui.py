"""Print workspace, sheet preview and per-copy edition selection for ProxyCraft."""

import io
import os
import queue
import re
import tkinter as tk
from pathlib import Path
from threading import Event
from dataclasses import replace
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps, ImageTk

from proxycraft.batch import (
    EXPORTED,
    Entry,
    Options,
    plan,
    run,
    scan,
    restore_choices,
    Stopped,
)
from proxycraft.catalog import (
    VERSION,
    face,
    fetch,
    resolve,
    edition_kind,
    token_filename,
    token_query,
)
from proxycraft.sheets import outer_ticks, slot, reverse_slot, DUPLEX_GAP, inner_ticks
from proxycraft.batch import modal, paired_face, EditionsRequired, FrameReview
from proxycraft.assets import UPSCALE_MODES
from proxycraft.decks import (
    CardSpec,
    Match,
    MAX_COPIES,
    export_text,
    gallery_prints,
    gallery_spec,
    requested_side,
    snapshot,
)
from proxycraft.deck_ui import DeckImport
from proxycraft.dialogs import INK, TEAL, PAPER
from proxycraft.i18n import t, tr
from proxycraft.layout import by_page, placements, custom_back, is_pair
from proxycraft.workspace import Workspace
from proxycraft.preview import pdf_thumbnail, layer_thumbnail

MODES = {
    "auto": "Automatik",
    "ready": "Fertige Karten platzieren",
    "render": "Karten neu rendern",
    "force": "Immer alle neu rendern",
}


def button(parent, label, command, accent=False):
    return tk.Button(
        parent,
        text=tr(label),
        command=command,
        bg=TEAL if accent else "#dfe8e9",
        fg="white" if accent else INK,
        relief="flat",
        bd=0,
        padx=10,
        pady=5,
        font=("Segoe UI", 10, "bold"),
        cursor="hand2",
        activebackground="#b7d9d4",
    )


def text(parent, value="", size=10, bold=False, fg=INK, **kw):
    return tk.Label(
        parent,
        bg=parent["bg"],
        text=tr(value),
        anchor="w",
        fg=fg,
        font=("Segoe UI", size, "bold" if bold else "normal"),
        **kw,
    )


def small(entry):
    """Preview selected references or completed renders, trimming the bleed."""
    p = entry.path
    if entry.card and not entry.direct:
        urls = face(entry.card, entry.side).get("image_uris", {})
        url = urls.get("normal") or urls.get("small") or urls.get("png")
        if not url:
            raise ValueError(
                t(
                    "Preview unavailable for this printing",
                    "Keine Vorschau dieser Ausgabe",
                )
            )
        source = io.BytesIO(fetch(url, "jpg", 30 * 86400))
    elif p.suffix.lower() == ".pcraft":
        source = None
    elif p.suffix.lower() == ".pdf":
        return pdf_thumbnail(p)
    else:
        source = p
    with layer_thumbnail(p) if source is None else Image.open(source) as im:
        im.draft("RGB", (460, 640))
        im.thumbnail((460, 640))
        thumb = ImageOps.exif_transpose(im).convert("RGBA")
    if abs(thumb.width / thumb.height - 3264 / 4440) < 0.005:
        x, y = round(thumb.width * 144 / 3264), round(thumb.height * 144 / 4440)
        thumb = thumb.crop((x, y, thumb.width - x, thumb.height - y))
    backing = Image.new("RGBA", thumb.size, "black")
    backing.alpha_composite(thumb)
    return backing.convert("RGB")


def code(card):
    return f"{card.get('set', '').upper()}  {card.get('collector_number', '')}  ·  {card.get('lang', '').upper()}"


class Editions:
    """A gallery of printings for one position, including repeated copies."""

    def __init__(self, parent, index=None, target=None):
        self.target = target
        self.parent, self.index = parent, index
        self.adding = index is None
        self.original = Path() if self.adding else parent.paths[index]
        self.entry = (
            parent.choices.get(index)
            or parent.entries.get(index)
            or Entry(self.original)
        )
        w = self.win = tk.Toplevel(parent.win, bg=PAPER, padx=15, pady=12)
        w.title(
            t("Add a card", "Karte hinzufügen")
            if self.adding
            else t("Choose printing   /   ", "Artwork wählen  /  ")
            + self.entry.filename
        )
        w.transient(parent.win)
        w.grab_set()
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.token = 0
        self.side = self.entry.side
        self.page = 0
        self.cards = []
        top = tk.Frame(w, bg=PAPER)
        top.pack(fill="x")
        text(
            top,
            t("Card name   ", "Kartenname   ")
            if self.adding
            else t(f"Card {index + 1}     ", f"Karte {index + 1}     "),
            12,
            True,
        ).pack(side="left")
        self.name = ttk.Entry(top, width=32)
        self.name.pack(side="left", ipady=4)
        self.name.bind("<Return>", lambda _: self.find())
        self.language = ttk.Combobox(
            top, values=("en", "de"), width=4, state="readonly"
        )
        self.language.set((self.entry.card or {}).get("lang", parent.lang))
        self.language.pack(side="left", padx=(5, 0))
        self.language.bind(
            "<<ComboboxSelected>>",
            lambda _: self.find() if self.name.get().strip() else None,
        )
        button(top, t("Search", "Suchen"), self.find, True).pack(side="left", padx=5)
        if self.adding:
            self.quantity = tk.StringVar(value="1")
            ttk.Spinbox(
                top, from_=1, to=MAX_COPIES, width=5, textvariable=self.quantity
            ).pack(side="right")
            text(top, t("Copies  ", "Anzahl  "), 10, True).pack(side="right")
        else:
            button(top, t("Reset", "Zurücksetzen"), lambda: self.choose(None)).pack(
                side="right"
            )
        if (
            not self.adding
            and self.original.suffix.lower() != ".json"
            and not parent.force
        ):
            button(top, t("Place as is", "Direkt"), self.direct).pack(
                side="right", padx=4
            )
        self.status = text(w, "", 9, fg=TEAL, wraplength=790)
        self.status.pack(fill="x", pady=4)
        self.grid = tk.Frame(w, bg=PAPER)
        self.grid.pack()
        self.buttons = []
        for i in range(8):
            box = tk.Frame(self.grid, width=198, height=251, bg=PAPER)
            box.grid(row=i // 4, column=i % 4, padx=2, pady=2)
            box.pack_propagate(False)
            item = button(box, "", lambda i=i: self.choose(self.page * 8 + i))
            item.configure(compound="top", font=("Segoe UI", 9, "bold"), pady=1, padx=1)
            item.pack(fill="both", expand=True)
            self.buttons.append(item)
        bar = tk.Frame(w, bg=PAPER)
        bar.pack(fill="x", pady=(7, 0))
        button(
            bar, t("‹  Back", "‹  Zurück"), lambda: self.display(self.page - 1)
        ).pack(side="left")
        button(
            bar, t("Next  ›", "Weiter  ›"), lambda: self.display(self.page + 1)
        ).pack(side="right")
        self.count = text(bar, "", 10, True)
        self.count.pack(pady=5)
        match = EXPORTED.fullmatch(self.original.stem)
        name = self.entry.card["name"] if self.entry.card else match[4] if match else ""
        if not name and (
            numbered := re.fullmatch(r"\d+\s*[-–]\s*(.+)", self.original.stem)
        ):
            name = numbered[1]
        if self.entry.card and self.entry.card.get("card_faces"):
            name = face(self.entry.card, self.side)["name"].split(" // ")[0]
        if self.entry.card and edition_kind(self.entry.card) == "Token":
            name = face(self.entry.card, self.side)["name"] + " Token"
        button(top, t("Tokens only", "Nur Tokens"), self.find_tokens).pack(side="left")
        if self.adding:
            self.status.configure(
                text=t(
                    "Enter a card name or a line such as “2 Sol Ring (CMM) 410”, press Enter, then click the artwork.",
                    "Namen oder eine Zeile wie „2 Sol Ring (CMM) 410“ eingeben, "
                    "mit Enter suchen und das Motiv anklicken.",
                )
            )
            for item in self.buttons:
                item.configure(state="disabled")
            self.name.focus_set()
        else:
            self.name.insert(0, name or token_filename(self.original))
            self.find()

    def find_tokens(self):
        name, _ = token_query(self.name.get())
        if not name:
            self.status.configure(
                text=t(
                    "Enter a name, such as Treasure.", "Namen eingeben, z. B. Treasure."
                )
            )
            return
        self.name.delete(0, "end")
        self.name.insert(0, name + " Token")
        self.find()

    def close(self):
        self.token += 1
        self.win.destroy()
        self.quantity = None
        for item in self.buttons:
            item.photo = None
        self.parent.win.grab_set()

    def later(self, fn, done):
        token = self.token
        task = self.parent.app.pool.submit(
            lambda: fn() if token == self.token else None
        )

        def poll():
            if token != self.token:
                return
            if not task.done():
                self.win.after(70, poll)
                return
            try:
                done(task.result())
            except Exception as exc:
                self.status.configure(
                    text=tr(str(exc))[:155]
                    + t(
                        " · Enter a name or load the selection again.",
                        " · Kartennamen eingeben oder Auswahl erneut laden.",
                    )
                )

        self.win.after(30, poll)

    def find(self):
        name = self.name.get().strip()
        if not name and self.adding:
            self.status.configure(
                text=t("Enter a card name.", "Bitte einen Kartennamen eingeben.")
            )
            return
        self.token += 1
        lang = self.language.get()
        self.count.configure(text="")
        self.status.configure(
            text=t("Looking for printings…", "Drucke werden gesucht …")
        )
        self.cards = []
        for b in self.buttons:
            b.configure(state="disabled", image="", text="")
        try:
            spec = gallery_spec(name) if name else None
        except ValueError as exc:
            self.status.configure(text=tr(str(exc)))
            return
        if spec and spec.lang:
            self.language.set(spec.lang)
        if (
            self.adding
            and spec
            and re.match(r"^\d+(?:[xX×])?\s+", name)
            and not name.startswith("1996 World")
        ):
            self.quantity.set(str(spec.quantity))

        def read():
            if spec:
                cards = gallery_prints(spec, lang)
                return cards, requested_side(spec, cards[0])
            return resolve("", self.original, lang)[:2]

        def found(pair):
            self.cards, self.side = pair
            if self.entry.card:
                current = self.entry.card.get("id")
                self.cards.sort(key=lambda c: c.get("id") != current)
            if not name:
                self.name.insert(0, self.cards[0]["name"])
            self.display(0)

        self.later(read, found)

    def display(self, page):
        if not 0 <= page * 8 < len(self.cards):
            return
        self.page = page
        self.token += 1
        self.status.configure(
            text=t(
                "Click the artwork to add the chosen quantity.",
                "Motiv anklicken, um die Karte in der gewählten Anzahl hinzuzufügen.",
            )
            if self.adding
            else t(
                "Click a printing to use it. Reset clears your selection.",
                "Ausgabe anklicken. „Zurücksetzen“ hebt die Wahl auf.",
            )
        )
        self.count.configure(
            text=t(
                f"{len(self.cards)} printings    ·    {page + 1} / {(len(self.cards) + 7) // 8}",
                f"{len(self.cards)} Ausgaben    ·    {page + 1} / {(len(self.cards) + 7) // 8}",
            )
        )
        for i, b in enumerate(self.buttons):
            j = 8 * page + i
            b.configure(state="disabled", image="", text="", bg="#e7edec")
            if j >= len(self.cards):
                continue
            card = self.cards[j]
            title = code(card)
            if edition_kind(card):
                title = tr(edition_kind(card)) + " · " + title
            b.configure(text=title + t("\nLoading…", "\nLädt …"))

            def ready(im, b=b, title=title, card=card):
                im.thumbnail((166, 218), Image.Resampling.LANCZOS)
                b.photo = ImageTk.PhotoImage(im)
                chosen = self.entry.card and self.entry.card.get("id") == card.get("id")
                b.configure(
                    image=b.photo,
                    text=title,
                    state="normal",
                    bg="#a2dcd0" if chosen else "#dfe8e9",
                )
                b.bind(
                    "<Enter>",
                    lambda e: self.status.configure(
                        text=face(card, card.get("_token_side", self.side))["name"]
                        + "  ·  "
                        + card.get("set_name", "")
                        + "  ·  "
                        + card.get("artist", "")
                    ),
                )

            self.later(
                lambda card=card: small(
                    Entry(self.original, card, card.get("_token_side", self.side))
                ),
                ready,
            )

    def direct(self):
        try:
            direct = plan(self.original, Options(mode="ready"))
            self.parent.tools.checkpoint()
            self.parent.choices[self.index] = replace(
                direct, slot=self.entry.slot, back=self.entry.back
            )
        except Exception as exc:
            self.status.configure(text=tr(str(exc)))
            return
        self.apply()

    def choose(self, j):
        if j is None:
            self.parent.tools.checkpoint()
            self.parent.choices.pop(self.index, None)
        else:
            c = self.cards[j]
            side = c.get("_token_side", self.side) if c.get("card_faces") else 0
            if self.adding:
                value = self.quantity.get().strip()
                if (
                    not re.fullmatch(r"[0-9]{1,4}", value)
                    or not 1 <= int(value) <= MAX_COPIES
                ):
                    self.status.configure(
                        text=t(
                            f"Enter a quantity from 1 to {MAX_COPIES}.",
                            f"Bitte eine Anzahl von 1 bis {MAX_COPIES} angeben.",
                        )
                    )
                    return
                spec = CardSpec(
                    c["name"],
                    int(value),
                    c["set"],
                    c["collector_number"],
                    c.get("id", ""),
                    c["lang"],
                    source="Einzelkarte",
                )
                try:
                    self.parent.add_matches([Match(spec, c, side)], target=self.target)
                except (ValueError, OSError) as exc:
                    self.status.configure(text=tr(str(exc)))
                    return
                self.close()
                return
            self.parent.tools.checkpoint()
            if (
                self.entry.card
                and c.get("id")
                and c["id"] == self.entry.card.get("id")
                and side == self.entry.side
            ):
                self.parent.choices[self.index] = self.entry
            else:
                self.parent.choices[self.index] = Entry(
                    self.original,
                    c,
                    side,
                    None,
                    "Auswahl in der A4-Vorschau",
                    slot=self.entry.slot,
                    back=self.entry.back,
                )
        self.apply()

    def apply(self):
        self.parent.job = None
        self.parent.lock(False)
        self.parent.entries.pop(self.index, None)
        self.parent.images.pop(self.index, None)
        self.parent.back_images.pop(self.index, None)
        self.parent.errors.pop(self.index, None)
        self.close()
        self.parent.go_to(self.index)


class BatchWindow:
    def __init__(
        self, app, startup=False, source=None, selection=None, render_all=True
    ):
        self.app = app
        self.profile = None
        self.lang = app.lang.get()
        self.source = source or app.folder
        self.target = next(
            app.folder.parent.glob("03*Druckfertige PDFs"),
            app.folder / t("Print sheets", "Druckboegen"),
        )
        self.page = 0
        self.token = 0
        self.busy = False
        self.job = None
        self.paths = []
        self.manual = False
        self.entries = {}
        self.choices = {}
        self.images = {}
        self.errors = {}
        self.controls = []
        self.pages = [("Bogen", [])]
        self.generation = 0
        self.back_images = {}
        self.all_rows = []
        self.startup = startup
        self.win = win = tk.Toplevel(app.root, bg=INK)
        win.title(
            t(
                f"ProxyCraft   ·   Print sheets   /   {VERSION}",
                f"ProxyCraft   ·   Druckbögen   /   {VERSION}",
            )
        )
        win.minsize(1000, 680)
        win.geometry(
            f"{min(1470, win.winfo_screenwidth() - 60)}x{min(970, win.winfo_screenheight() - 96)}"
        )
        win.protocol("WM_DELETE_WINDOW", self.close)
        app.root.withdraw()
        win.grab_set()
        header = tk.Frame(win, bg=INK, padx=19, pady=10)
        header.pack(fill="x")
        from proxycraft.catalog import ROOT

        self.emblem = ImageTk.PhotoImage(
            Image.open(ROOT / "assets/ProxyCraft.png").resize(
                (38, 38), Image.Resampling.LANCZOS
            )
        )
        tk.Label(header, image=self.emblem, bg=INK).pack(side="left", padx=(0, 8))
        text(header, "ProxyCraft", 17, True, "white").pack(side="left")
        text(
            header, t("   /   Print sheets", "   /   Druckbögen"), 12, False, "#9fbdc6"
        ).pack(side="left")
        button(header, t("Single card  ↗", "Einzelkarten-Editor  ↗"), self.single).pack(
            side="right"
        )
        from proxycraft.review import quality_window

        self.quality = button(
            header, t("Image quality", "Bildqualität"), lambda: quality_window(self)
        )
        self.quality.pack(side="right", padx=4)
        self.controls.append((self.quality, "normal"))
        self.jump = button(header, "MDFC", self.jump_sheet)
        self.jump.pack(side="right", padx=8)
        self.review_button = button(
            header, t("Review printings", "Offene Editionen"), self.review, True
        )
        text(header, f"v{VERSION}", 9, False, "#aac8cf").pack(side="right", padx=18)
        footer = tk.Frame(win, bg="white", padx=16, pady=10)
        footer.pack(side="bottom", fill="x")
        self.bar = ttk.Progressbar(win)
        self.bar.pack(side="bottom", fill="x")
        self.start_button = button(
            footer, t("Create print PDF", "Druck-PDF erstellen"), self.start, True
        )
        self.start_button.pack(side="right")
        self.stop_button = button(footer, t("Stop", "Stopp"), self.stop)
        self.stop_button.pack(side="right", padx=5)
        self.folder_button = button(
            footer, t("Output", "Ergebnis"), lambda: os.startfile(self.job.folder)
        )
        self.folder_button.pack(side="right")
        self.pdf_button = button(footer, t("Open PDF", "PDF öffnen"), self.open_sheet)
        self.pdf_button.pack(side="right", padx=5)
        self.status = text(footer, "", 10, True, width=1)
        self.status.pack(fill="x", expand=True, side="left")
        left = tk.Frame(win, bg="white", width=310)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        sidebar = tk.Frame(win, bg=PAPER, width=280)
        sidebar.pack(side="right", fill="y")
        sidebar.pack_propagate(False)
        scrollpanel = tk.Canvas(sidebar, bg=PAPER, highlightthickness=0, width=255)
        rail = ttk.Scrollbar(sidebar, orient="vertical", command=scrollpanel.yview)
        scrollpanel.configure(yscrollcommand=rail.set)
        rail.pack(side="right", fill="y")
        scrollpanel.pack(side="left", fill="both", expand=True)
        right = tk.Frame(scrollpanel, bg=PAPER)
        frame_id = scrollpanel.create_window(0, 0, window=right, anchor="nw")
        right.bind(
            "<Configure>",
            lambda _: scrollpanel.configure(scrollregion=scrollpanel.bbox("all")),
        )
        scrollpanel.bind(
            "<Configure>", lambda e: scrollpanel.itemconfigure(frame_id, width=e.width)
        )

        def scroll_options(e):
            if (
                str(e.widget).startswith(str(scrollpanel))
                and right.winfo_height() > scrollpanel.winfo_height()
            ):
                scrollpanel.yview_scroll(-1 if e.delta > 0 else 1, "units")

        win.bind("<MouseWheel>", scroll_options, add="+")
        center = tk.Frame(win, bg="#203343", padx=16, pady=10)
        center.pack(expand=True, fill="both")

        def row(parent, pad=3):
            r = tk.Frame(parent, bg=parent["bg"])
            r.pack(fill="x", padx=15, pady=pad)
            return r

        def control(w, **kw):
            w.pack(**(kw or {"fill": "x"}))
            self.controls.append((w, str(w.cget("state"))))
            return w

        def toggle(parent, title, default, cmd=None):
            v = tk.BooleanVar(value=default)
            control(
                tk.Checkbutton(
                    parent,
                    text=tr(title),
                    variable=v,
                    bg=parent["bg"],
                    anchor="w",
                    fg=INK,
                    command=cmd,
                    activebackground=parent["bg"],
                    bd=0,
                    highlightthickness=0,
                    cursor="hand2",
                )
            )
            return v

        def section(parent, title):
            text(row(parent, (13, 3)), title, 11, True, TEAL).pack(side="left")

        section(left, t("Print queue", "Druckliste"))
        r = row(left)
        control(
            button(r, t("Decklist…", "Deckliste …"), self.deck, True),
            side="left",
            fill="x",
            expand=True,
        )
        control(
            button(r, t("+ Card", "+ Karte"), self.add_card, True),
            side="left",
            fill="x",
            expand=True,
            padx=(5, 0),
        )
        r = row(left)
        control(
            button(r, t("Folder…", "Ordner …"), lambda: self.pick(True)),
            side="left",
            fill="x",
            expand=True,
        )
        control(
            button(r, t("+ Files", "+ Dateien"), self.add_files),
            side="left",
            fill="x",
            expand=True,
            padx=4,
        )
        control(
            button(r, t("Reload", "Neu laden"), self.reload),
            side="left",
            fill="x",
            expand=True,
        )
        self.input = text(row(left), "", 9, fg=TEAL, width=1)
        self.input.pack(fill="x")
        self.recursive = toggle(
            row(left, 0),
            t("Include subfolders", "Unterordner einbeziehen"),
            False,
            self.reload,
        )
        r = row(left)
        control(
            button(r, t("Load report…", "Protokoll laden …"), self.restore),
            side="left",
            fill="x",
            expand=True,
        )
        control(
            button(r, t("Save list…", "Liste sichern …"), self.save_list),
            side="left",
            fill="x",
            expand=True,
            padx=(4, 0),
        )
        self.filter = tk.StringVar()
        r = row(left, 6)
        text(r, t("Search", "Suche"), 9, True).pack(side="left", padx=(0, 8))
        field = ttk.Entry(r, textvariable=self.filter)
        field.pack(fill="x", expand=True, ipady=3)
        self.filter.trace_add("write", lambda *_: self.filter_rows())
        self.detail = text(
            left, "", 9, fg=TEAL, width=1, wraplength=275, height=3, justify="left"
        )
        self.detail.pack(side="bottom", fill="x", padx=13, pady=5)
        actions = tk.Frame(left, bg="white")
        actions.pack(side="bottom", padx=10, pady=(4, 0), fill="x")
        control(
            button(actions, t("+1 copy", "+1 Kopie"), self.duplicate),
            side="left",
            fill="x",
            expand=True,
        )
        control(
            button(actions, t("Remove", "Entfernen"), self.remove),
            side="left",
            fill="x",
            expand=True,
            padx=4,
        )
        control(
            button(actions, t("Clear", "Leeren"), self.clear),
            side="left",
            fill="x",
            expand=True,
        )
        holder = tk.Frame(left, bg="white")
        holder.pack(fill="both", expand=True, padx=9)
        style = ttk.Style(win)
        style.configure(
            "Cards.Treeview",
            rowheight=30,
            borderwidth=0,
            background="white",
            foreground=INK,
            fieldbackground="white",
            font=("Segoe UI", 9),
        )
        style.configure(
            "Cards.Treeview.Heading",
            background="#eaf1f2",
            font=("Segoe UI", 9, "bold"),
            foreground=INK,
            relief="flat",
        )
        style.map(
            "Cards.Treeview",
            background=[("selected", TEAL)],
            foreground=[("selected", "white")],
        )
        self.table = ttk.Treeview(
            holder,
            show="headings",
            columns=("name", "state"),
            height=7,
            selectmode="extended",
            style="Cards.Treeview",
        )
        for key, title, width in [
            ("name", t("Card", "Karte"), 154),
            ("state", t("Printing", "Ausgabe"), 115),
        ]:
            self.table.heading(key, text=title, anchor="w")
            self.table.column(key, width=width, minwidth=60)
        self.table.tag_configure("review", foreground="#ac4523")
        self.table.tag_configure("chosen", foreground=TEAL)
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side="left", expand=True, fill="both")
        scroll.pack(side="right", fill="y")
        self.table.bind("<Double-1>", self.open_selected)
        self.table.bind("<Return>", self.open_selected)
        self.table.bind("<Delete>", lambda _: self.remove())
        self.table.bind("<Control-d>", lambda _: self.duplicate())
        win.bind("<Control-o>", lambda _: self.deck())
        win.bind("<Control-n>", lambda _: self.add_card())
        self.table.bind("<<TreeviewSelect>>", self.select)
        section(right, t("Export preset", "Exportprofil"))
        self.preset_field = control(
            ttk.Combobox(
                row(right),
                state="readonly",
                values=(
                    t("Preview  ·  450 ppi", "Vorschau  ·  450 ppi"),
                    t("Print  ·  1200 ppi", "Druck  ·  1200 ppi"),
                    "Maximum  ·  2400 ppi",
                    t("Custom", "Eigene Einstellungen"),
                ),
            )
        )
        self.preset_field.current(2 if app.dpi.get() == 2400 else 3)
        section(right, t("Sheet layout", "Drucklayout"))
        text(
            row(right),
            t(
                "A4    /    63 × 88 mm    /    100 %",
                "DIN A4    /    63 × 88 mm    /    100 %",
            ),
            9,
        ).pack(side="left")
        r = row(right)
        text(r, t("Gap", "Abstand"), 10, True).pack(side="left")
        self.mm = text(r, "0,0 mm", 10, True, TEAL)
        self.mm.pack(side="right")

        def slider(parent, low, high, step, cmd):
            return control(
                tk.Scale(
                    parent,
                    from_=low,
                    to=high,
                    resolution=step,
                    orient="horizontal",
                    showvalue=False,
                    highlightthickness=0,
                    bd=0,
                    bg=PAPER,
                    troughcolor="#c5dbd9",
                    command=cmd,
                )
            )

        self.gap = slider(row(right), 0, 4, 0.1, lambda _: self.draw())
        self.duplex = toggle(
            row(right, 0),
            t("Pair two-sided cards", "Wendekarten beidseitig"),
            True,
            lambda: self.refresh(keep=True),
        )
        text(
            row(right),
            t(
                "Flip on long edge · top stays up\n4 mm gap · 2 mm back allowance",
                "Lange Kante wenden · oben bleibt oben\n4 mm Abstand · hinten 2 mm Reserve",
            ),
            9,
            fg="#456070",
            justify="left",
        ).pack(anchor="w")
        self.split = toggle(
            row(right, 0),
            t("PDF per sheet or duplex pair", "PDF je Bogen oder Wendepaar"),
            False,
        )
        section(right, "Rendering")
        self.mode = control(
            ttk.Combobox(
                row(right),
                state="readonly",
                values=list(map(tr, MODES.values())),
            )
        )
        self.mode.current(3 if render_all else 0)
        self.mode.bind("<<ComboboxSelected>>", lambda _: self.refresh(keep=True))
        r = row(right)
        text(r, t("Resolution", "Auflösung"), 10, True).pack(side="left")
        self.res = text(r, f"{app.dpi.get()} ppi", 10, True, TEAL)
        self.res.pack(side="right")
        self.dpi = slider(
            row(right), 300, 2400, 50, lambda x: self.res.configure(text=f"{x} ppi")
        )
        self.dpi.set(app.dpi.get())
        self.up = control(
            ttk.Combobox(
                row(right),
                state="readonly",
                values=list(map(tr, UPSCALE_MODES.values())),
            )
        )
        self.up.current(app.up.current())
        self.vinyl = toggle(
            row(right, 0),
            t("Vinyl · soften blue and cyan", "Vinyl · Blau und Cyan sanfter"),
            True,
        )
        self.layered = toggle(
            row(right, 0),
            t("Save PhotoCraft files", "PhotoCraft-Projekte speichern"),
            True,
        )
        self.standard_frames = toggle(
            row(right, 0),
            t("Allow standard frame fallback", "Standardrahmen als Ersatz"),
            False,
        )
        self.reuse = toggle(
            row(right, 0),
            t("Reuse completed renders", "Fertige Renderings nutzen"),
            True,
        )
        section(right, t("Output", "Ausgabe"))
        control(
            button(
                row(right),
                t("Change output folder…", "Zielordner ändern …"),
                lambda: self.pick(False),
            )
        )
        self.output = text(row(right), self.target.name, 9, fg=TEAL, width=1)
        self.output.pack(fill="x")
        nav = tk.Frame(center, bg=center["bg"])
        nav.pack(fill="x", pady=(0, 6))
        self.prev = button(nav, "‹", lambda: self.show(self.page - 1))
        self.prev.pack(side="left")
        self.next = button(nav, "›", lambda: self.show(self.page + 1))
        self.next.pack(side="right")
        self.page_label = text(nav, "", 11, True, "white")
        self.page_label.pack(pady=5)
        self.hint = text(
            center,
            t(
                "Click a card to choose artwork",
                "Karte anklicken, um das Artwork zu wählen",
            ),
            9,
            False,
            "#a4ced0",
        )
        self.hint.pack(side="bottom", pady=(6, 0))
        self.canvas = tk.Canvas(
            center,
            width=100,
            height=100,
            bg=center["bg"],
            highlightthickness=0,
            cursor="hand2",
        )
        self.canvas.pack(fill="both", expand=True)
        self.tools = Workspace(self, header)
        self.preset_field.bind("<<ComboboxSelected>>", self.tools.choose_preset)
        self.targets = {}
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind(
            "<MouseWheel>", lambda e: self.show(self.page + (-1 if e.delta > 0 else 1))
        )
        # A previous single-card export in the output folder must never get
        # appended to a new deck or a new one-card job on launch.
        if startup and source is None and not selection:
            self.set_list([], {}, record=False)
        else:
            self.refresh()
        if selection:
            self.restore(selection)

    def single(self):
        if not self.busy:
            self.app.dpi.set(self.dpi.get())
            self.app.up.current(self.up.current())
            self.app.update_dpi()
            self.win.grab_release()
            self.win.withdraw()
            self.app.root.deiconify()

    def filter_rows(self):
        needle = self.filter.get().strip().casefold()
        for i, p in enumerate(self.paths):
            if (
                needle
                in (
                    " ".join(self.table.item(str(i), "values")) + " " + p.stem
                ).casefold()
            ):
                self.table.move(str(i), "", "end")
            else:
                self.table.selection_remove(str(i))
                self.table.detach(str(i))

    @property
    def force(self):
        return self.mode.current() == 3

    def unresolved(self):
        return [
            i
            for i in range(len(self.paths))
            if (e := self.choices.get(i) or self.entries.get(i))
            and not e.card
            and (self.force or e.reason.startswith("Ausgabe wählen"))
        ]

    def update_review(self):
        count = len(self.unresolved())
        if count:
            self.review_button.configure(
                text=t(f"{count} to review  ›", f"{count} offen  ›"),
                state="disabled" if self.busy else "normal",
            )
            if not self.review_button.winfo_manager():
                self.review_button.pack(side="right", padx=4)
        else:
            self.review_button.pack_forget()

    def review(self):
        missing = self.unresolved()
        if self.busy or not missing:
            return
        i = missing[0]
        self.filter.set("")
        self.table.selection_set(str(i))
        self.table.see(str(i))
        self.go_to(i)
        self.edit(i)

    def options(self):
        a = self.app
        return self.tools.options(
            Options(
                tuple(MODES)[self.mode.current()],
                self.recursive.get(),
                self.gap.get(),
                self.vinyl.get(),
                self.split.get(),
                self.dpi.get(),
                self.lang,
                tuple(UPSCALE_MODES)[self.up.current()],
                self.layered.get(),
                a.templates,
                a.bleed.get(),
                keep_unmatched=not self.force,
                duplex=self.duplex.get(),
                online=self.app.online.get(),
                sharpen=self.app.sharpen.get(),
                profile=self.profile,
                standard_frames=self.standard_frames.get(),
            )
        )

    def pick(self, source):
        p = filedialog.askdirectory(
            parent=self.win, initialdir=self.source if source else self.target
        )
        if p:
            if source:
                self.load_folder(Path(p))
            else:
                self.target = Path(p)
                self.output.configure(text=self.target.name)
                self.tools.preference()

    def deck(self, initial=""):
        if not self.busy:
            return DeckImport(self, initial)

    def add_card(self, target=None):
        if not self.busy:
            return Editions(self, target=target)

    def save_list(self):
        if self.busy:
            return
        try:
            value = export_text(
                [
                    self.choices.get(i) or self.entries.get(i)
                    for i in range(len(self.paths))
                ]
            )
            filename = filedialog.asksaveasfilename(
                parent=self.win,
                title=t(
                    "Save print queue with selected editions",
                    "Druckliste mit gewählten Ausgaben sichern",
                ),
                defaultextension=".txt",
                initialfile=t("Print queue.txt", "Druckliste.txt"),
                filetypes=[(t("Decklist", "Deckliste"), "*.txt")],
            )
            if filename:
                Path(filename).write_text(value, "utf-8-sig")
                self.status.configure(
                    text=t("Print queue saved · ", "Druckliste gesichert · ")
                    + Path(filename).name
                )
        except (ValueError, OSError) as exc:
            messagebox.showwarning(
                t("Save print queue", "Druckliste sichern"),
                tr(str(exc)),
                parent=self.win,
            )

    def add_files(self):
        if self.busy:
            return
        files = filedialog.askopenfilenames(
            parent=self.win,
            initialdir=self.source,
            title=t("Add cards to the sheet", "Karten zum Bogen hinzufügen"),
            filetypes=[
                (
                    t("Cards", "Karten"),
                    "*.png *.jpg *.jpeg *.tif *.tiff *.webp *.bmp *.pdf *.pcraft *.json",
                )
            ],
        )
        if files:
            first = len(self.paths)
            self.set_list([*self.paths, *map(Path, files)], self.choices, first)

    def add_matches(self, matches, append=True, target=None):
        if self.busy:
            return
        from proxycraft.library import apply_saved

        entries = apply_saved(snapshot(matches), self.tools.root)
        if target is not None and entries:
            entries = list(entries)
            pair, pos = target
            if is_pair(entries[0], self.options()) == pair:
                entries[0] = replace(entries[0], slot=pos)
        paths = list(self.paths) if append else []
        choices = self.choices.copy() if append else {}
        first = len(paths)
        for entry in entries:
            choices[len(paths)] = entry
            paths.append(entry.path)
        self.set_list(paths, choices, first)

    def set_list(self, paths, choices, focus=0, *, record=True):
        if record:
            self.tools.checkpoint()
        self.manual = True
        self.paths, self.choices = paths, choices
        self.refresh(keep=True)
        if paths:
            i = str(min(focus, len(paths) - 1))
            self.table.selection_set(i)
            self.table.focus(i)
            self.table.see(i)

    def duplicate(self):
        selected = set(map(int, self.table.selection()))
        if self.busy or not selected:
            return
        order = [
            i for i in range(len(self.paths)) for _ in range(2 if i in selected else 1)
        ]
        choices = {
            n: (
                replace(self.choices[i], slot=None)
                if n and order[n - 1] == i
                else self.choices[i]
            )
            for n, i in enumerate(order)
            if i in self.choices
        }
        self.set_list([self.paths[i] for i in order], choices, min(selected) + 1)

    def remove(self):
        selected = set(map(int, self.table.selection()))
        if self.busy or not selected:
            return
        order = [i for i in range(len(self.paths)) if i not in selected]
        choices = {n: self.choices[i] for n, i in enumerate(order) if i in self.choices}
        self.set_list([self.paths[i] for i in order], choices, min(selected))

    def clear(self):
        if self.busy:
            return
        if self.paths and not messagebox.askyesno(
            t("Clear queue", "Druckliste leeren"),
            t(
                "Remove all cards from the sheet? Source files will be kept.",
                "Alle Karten vom Bogen nehmen? Die Quelldateien bleiben erhalten.",
            ),
            parent=self.win,
        ):
            return
        self.set_list([], {})

    def reload(self):
        # Changing a render setting or refreshing a mixed list must not revive
        # removed files or collapse two copies with different artwork choices.
        self.refresh(keep=self.manual)

    def load_folder(self, source):
        if (
            self.manual
            and self.paths
            and not messagebox.askyesno(
                t("Load card folder", "Kartenordner laden"),
                t(
                    "Replace the current queue with this folder?",
                    "Die aktuelle Druckliste durch diesen Ordner ersetzen?",
                ),
                parent=self.win,
            )
        ):
            return
        self.tools.checkpoint()
        self.source = source
        self.refresh()

    def restore(self, path=None):
        if not self.paths:
            messagebox.showinfo(
                t("Load selection", "Auswahl laden"),
                t(
                    "Choose the card folder first.",
                    "Bitte zuerst den Kartenordner wählen.",
                ),
                parent=self.win,
            )
            return
        path = path or filedialog.askopenfilename(
            parent=self.win,
            initialdir=self.target,
            title=t(
                "Choose the previous job report",
                "Protokoll des bisherigen Auftrags auswählen",
            ),
            filetypes=[(t("Job report", "Auftragsprotokoll"), "*.txt")],
        )
        if not path:
            return
        self.token += 1
        self.generation += 1
        self.cancel = Event()
        self.lock(True)
        self.status.configure(
            text=t(
                "Loading printings from the report…",
                "Editionen aus dem Protokoll laden …",
            )
        )
        task = self.app.pool.submit(
            restore_choices, path, self.paths, self.cancel, self.options()
        )

        def poll():
            if not task.done():
                self.win.after(80, poll)
                return
            self.lock(False)
            try:
                entries, failed = task.result()
                if self.cancel.is_set():
                    raise Stopped()
                self.tools.checkpoint()
                self.choices.update(entries)
                self.refresh(keep=True)
                for i, entry in entries.items():
                    self.describe(i, entry)
                self.status.configure(
                    text=t(
                        f"{len(entries)} positions loaded · {len(failed)} to review",
                        f"{len(entries)} Plätze geladen · {len(failed)} prüfen",
                    )
                )
                self.detail.configure(
                    text=t("Check · ", "Prüfen · ") + ", ".join(failed)
                    if failed
                    else t(
                        "Previous printings loaded. Your choices are shown in green.",
                        "Bisherige Editionen geladen. Grüne Markierung zeigt die gewählten Plätze.",
                    )
                )
            except Stopped:
                self.status.configure(text=t("Loading cancelled", "Laden abgebrochen"))
                self.show(self.page)
            except Exception as exc:
                self.status.configure(
                    text=t(
                        "Could not load the selection",
                        "Auswahl konnte nicht geladen werden",
                    )
                )
                messagebox.showerror(
                    t("Report", "Protokoll"), tr(str(exc)), parent=self.win
                )
                self.show(self.page)

        self.win.after(60, poll)

    def refresh(self, keep=False):
        if self.busy:
            return
        try:
            if keep and self.manual:
                files = list(self.paths)
            else:
                files = (
                    scan(
                        self.source,
                        self.recursive.get(),
                        rerender=self.mode.current() >= 2,
                    )
                    if self.source.is_dir()
                    else []
                )
        except OSError as exc:
            messagebox.showerror(t("Folder", "Ordner"), tr(str(exc)), parent=self.win)
            return
        if keep and self.manual:
            choices = self.choices.copy()
        else:
            self.manual = False
            prev = {v.path: v for v in self.choices.values()}
            choices = {i: prev[p] for i, p in enumerate(files) if p in prev}
        if self.force:
            choices = {
                i: replace(e, direct=False, reason="Edition übernommen")
                if e.direct
                else e
                for i, e in choices.items()
                if e.card or e.reason.startswith("Ausgabe wählen")
            }
        self.paths = files
        self.choices = choices
        self.job = None
        self.entries.clear()
        self.errors.clear()
        self.images.clear()
        self.back_images.clear()
        self.generation += 1
        self.table.delete(*self.all_rows)
        self.all_rows = [str(i) for i in range(len(files))]
        self.input.configure(
            text=t("Custom selection", "Eigene Auswahl")
            if self.manual
            else self.source.name
        )
        for i, p in enumerate(files):
            name = (
                re.sub(r"^\d{4} - ", "", p.stem)
                if p.suffix.lower() == ".json"
                else p.stem
            )
            self.table.insert(
                "", "end", iid=str(i), values=(name, t("Ready", "Bereit"))
            )
        self.filter.set("")
        for i, entry in self.choices.items():
            self.describe(i, entry)
        self.bar.configure(value=0, maximum=max(1, len(files)))
        self.status.configure(
            text=t(
                f"{len(files)} files   ·   {(len(files) + 8) // 9} sheets",
                f"{len(files)} Dateien   ·   {(len(files) + 8) // 9} Bogen",
            )
            if files
            else t(
                "Add a decklist, single card or folder.",
                "Deckliste, einzelne Karte oder Ordner hinzufügen.",
            )
        )
        self.detail.configure(
            text=t(
                "All cards will be typeset again. Double-click to change artwork. Even a single card gets cut marks.",
                "Alle Karten werden neu gesetzt. Doppelklick ändert das Motiv. Auch einzelne Karten erhalten Schnittmarken.",
            )
            if self.force
            else t(
                "Preview of reference images before rendering. Double-click a file to choose a printing.",
                "Vorschau der Vorlagen vor dem Rendern. Doppelklick auf eine Datei öffnet die Editionsauswahl.",
            )
        )
        self.lock(False)
        self.show(self.page if keep else 0)
        self.inspect_folder()

    def lock(self, busy):
        self.busy = busy
        self.app.pending = busy
        self.update_review()
        for w, state in self.controls:
            w.configure(state="disabled" if busy else state)
        self.start_button.configure(
            state="disabled" if busy or not self.paths else "normal"
        )
        self.stop_button.configure(state="normal" if busy else "disabled")
        self.folder_button.configure(
            state="normal" if self.job and not busy else "disabled"
        )
        self.pdf_button.configure(
            state="normal" if self.job and self.job.pdfs and not busy else "disabled"
        )

    def close(self):
        if self.busy:
            self.stop()
            return
        if not self.tools.close():
            return
        self.token += 1
        self.generation += 1
        self.win.destroy()
        if self.startup:
            self.app.close()
        else:
            self.app.root.deiconify()

    def select(self, event):
        if self.table.selection():
            i = int(self.table.selection()[0])
            self.detail.configure(
                text=(
                    self.choices.get(i) or self.entries.get(i) or Entry(self.paths[i])
                ).filename
                + "  ·  "
                + tr(self.errors.get(i, self.table.set(str(i), "state")))
            )
            self.go_to(i)

    def open_selected(self, event):
        if self.table.selection():
            self.edit(int(self.table.selection()[0]))

    def clicked(self, event):
        if self.busy:
            return
        if not self.paths:
            self.add_card()
            return
        if (
            self.next_slot
            and self.next_slot[0] <= event.x <= self.next_slot[2]
            and self.next_slot[1] <= event.y <= self.next_slot[3]
        ):
            page, _ = self.sheet_info[self.page]
            if not any(row.slot is not None for row in self.tools.rows()):
                self.add_card()
            else:
                free = min(set(range(9)) - set(self.positions[self.page].values()))
                self.add_card((False, page * 9 + free))
            return
        for i, (x, y, w, h) in self.rectangles.items():
            if x <= event.x < x + w and y <= event.y < y + h:
                self.table.selection_set(str(i))
                self.edit(i)
                return
        page, back = self.sheet_info[self.page]
        if not back:
            for position, (x0, y0, x1, y1) in self.targets.items():
                if x0 <= event.x < x1 and y0 <= event.y < y1:
                    self.add_card(
                        (self.pages[self.page][0] != "Bogen", page * 9 + position)
                    )
                    return

    def edit(self, index):
        if not self.busy:
            Editions(self, index)

    def open_sheet(self):
        if not self.job or not self.job.pdfs:
            return
        # A selection can become a much shorter set of pages than the project.
        # Follow the exported slot of the focused card even when splitting PDFs.
        _, indices = self.pages[self.page]
        selected = [i for i in self.tools.selected() if i in indices]
        names = self.job.pdfs
        target = names[0]
        for i in [*selected, *indices]:
            row = self.tools.last_positions.get(i, {})
            match = re.match(r"^(MDFC|Bogen) (\d+)", row.get("Platz", ""))
            if not match:
                continue
            paired = match.group(1) == "MDFC"
            files = [f for f in names if f.name.startswith("MDFC") == paired]
            if files:
                target = files[min(int(match.group(2)), len(files)) - 1]
                break
        try:
            os.startfile(target)
        except OSError as exc:
            messagebox.showwarning("ProxyCraft", str(exc), parent=self.win)

    def jump_sheet(self):
        target = "Vorderseite" if self.pages[self.page][0] == "Bogen" else "Bogen"
        self.show(
            next((j for j, (name, _) in enumerate(self.pages) if name == target), 0)
        )

    def regroup(self):
        rows = [
            self.choices.get(i) or self.entries.get(i) for i in range(len(self.paths))
        ]
        layout = placements(rows, self.options())
        self.pages, self.sheet_info, self.positions = [], [], []
        for (pair, number), cells in by_page(layout):
            labels = ("Vorderseite", "Rückseite") if pair else ("Bogen",)
            for name in labels:
                self.pages.append((name, list(cells.values())))
                self.sheet_info.append((number, name == "Rückseite"))
                self.positions.append({i: pos for pos, i in cells.items()})
        if not self.pages:
            self.pages = [("Bogen", [])]
            self.positions = [{}]
            self.sheet_info = [(0, False)]
        self.page = min(self.page, len(self.pages) - 1)
        if not self.busy and not self.job:
            n = sum(s != "Rückseite" for s, _ in self.pages)
            count = len(self.paths)
            self.status.configure(
                text=(
                    (
                        t("1 card", "1 Karte")
                        if count == 1
                        else t(f"{count} cards", f"{count} Karten")
                    )
                    + "    ·    "
                    + (
                        t("1 sheet", "1 Bogen")
                        if n == 1
                        else t(f"{n} sheets", f"{n} Bögen")
                    )
                    + "    ·    "
                    + (
                        t("1 page", "1 Seite")
                        if len(self.pages) == 1
                        else t(f"{len(self.pages)} pages", f"{len(self.pages)} Seiten")
                    )
                    if count
                    else tr("Deckliste, einzelne Karte oder Ordner hinzufügen.")
                )
            )
        return sum(group for group, _ in layout)

    def inspect_folder(self):
        # Resolve all slots in the background so distant MDFCs join the same sheet.
        generation = self.generation
        opt = self.options()
        pending = [
            i
            for i in range(len(self.paths))
            if i not in self.choices and i not in self.entries
        ]

        def step():
            if generation != self.generation or self.busy or not pending:
                return
            i = pending.pop(0)
            if i in self.choices or i in self.entries:
                self.win.after(1, step)
                return
            task = self.app.pool.submit(plan, self.paths[i], opt)

            def poll():
                if generation != self.generation or self.busy:
                    return
                if not task.done():
                    self.win.after(55, poll)
                    return
                if i not in self.choices and i not in self.entries:
                    try:
                        entry = task.result()
                        self.entries[i] = entry
                        self.describe(i, entry)
                        if modal(entry) and opt.duplex:
                            self.show(self.page)
                    except Exception as exc:
                        self.errors[i] = tr(str(exc))
                        self.table.set(str(i), "state", t("Review", "Prüfen"))
                        self.table.item(str(i), tags=("review",))
                step()

            self.win.after(25, poll)

        step()

    def describe(self, i, entry):
        state = code(entry.card) if entry.card else entry.reason
        if entry.label:
            self.table.set(str(i), "name", Path(entry.filename).stem)
        if self.paths[i].suffix.lower() == ".json":
            # A user can replace an imported card in the gallery. The source
            # file still has its original name, even after choosing a new one.
            name = (entry.card or {}).get("name") or re.sub(
                r"^\d{4} - ", "", self.paths[i].stem
            )
            self.table.set(str(i), "name", name)
        if not entry.card and (self.force or entry.reason.startswith("Ausgabe wählen")):
            self.errors[i] = entry.reason
            state = "Ausgabe wählen"
        self.update_review()
        if entry.reason == "MDFC · Ausgabe prüfen":
            self.errors[i] = entry.reason
        if modal(entry) and self.duplex.get():
            state = "↔ " + state
        self.table.set(str(i), "state", tr(state))
        self.table.item(
            str(i),
            tags=(
                "review" if i in self.errors else "chosen" if i in self.choices else "",
            ),
        )

    def go_to(self, i):
        self.update_review()
        self.regroup()
        if i not in self.pages[self.page][1]:
            self.page = next(
                (n for n, (_, ids) in enumerate(self.pages) if i in ids), 0
            )
        self.show(self.page)

    def draw(self):
        canvas = self.canvas
        canvas.delete("all")
        self.photos = []
        self.rectangles = {}
        self.next_slot = None
        name, indices = self.pages[self.page]
        back = name == "Rückseite"
        images = self.back_images if back else self.images
        gap = self.gap.get() if name == "Bogen" else DUPLEX_GAP
        self.mm.configure(
            text=f"{gap:.1f} mm".replace(".", t(".", ","))
            if name == "Bogen"
            else t("4 mm · duplex", "4 mm · beidseitig")
        )
        if not self.busy:
            self.gap.configure(state="normal" if name == "Bogen" else "disabled")
        cw, ch = canvas.winfo_width(), canvas.winfo_height()
        if cw < 5 or ch < 5:
            cw, ch = 380, 530
        k = min((cw - 8) / 210, (ch - 8) / 297)
        ox, oy = (cw - 210 * k) / 2, (ch - 297 * k) / 2
        canvas.create_rectangle(
            ox + 4, oy + 4, cw - ox + 4, ch - oy + 4, fill="#122433", outline=""
        )
        canvas.create_rectangle(ox, oy, cw - ox, ch - oy, fill="white", outline="")
        cells = self.positions[self.page]
        used = set(cells.values())
        self.targets = {}
        for j in range(9):
            x, y = slot(j, gap)
            self.targets[j] = (
                ox + x * k,
                oy + y * k,
                ox + (x + 63) * k,
                oy + (y + 88) * k,
            )
        if not indices:
            for j in range(9):
                x, y = slot(j, gap)
                canvas.create_rectangle(
                    ox + x * k,
                    oy + y * k,
                    ox + (x + 63) * k,
                    oy + (y + 88) * k,
                    fill="#f0f5f5",
                    outline="white",
                    width=2,
                )
            canvas.create_rectangle(
                ox + 15, ch / 2 - 45, cw - ox - 15, ch / 2 + 45, fill=INK, outline=""
            )
            canvas.create_text(
                cw / 2,
                ch / 2 - 12,
                text=t("+ Add a card", "+ Karte hinzufügen"),
                font=("Segoe UI", 13, "bold"),
                fill="white",
            )
            canvas.create_text(
                cw / 2,
                ch / 2 + 15,
                text=t(
                    "or open a decklist on the left", "oder links eine Deckliste öffnen"
                ),
                font=("Segoe UI", 9),
                fill="#8ddccc",
            )
            return
        if not back:
            for x0, y0, x1, y1 in outer_ticks(used, gap):
                canvas.create_line(
                    ox + x0 * k, oy + y0 * k, ox + x1 * k, oy + y1 * k, fill="#78888e"
                )
        # Preview the same dark backing under the gutter strokes as in print.
        if gap and not back:
            bleed = min(1, gap / 2)
            for pos in used:
                x, y = slot(pos, gap)
                canvas.create_rectangle(
                    ox + (x - bleed) * k,
                    oy + (y - bleed) * k,
                    ox + (x + 63 + bleed) * k,
                    oy + (y + 88 + bleed) * k,
                    fill="black",
                    outline="",
                )
        for i in indices:
            pos = cells[i]
            a, b = slot(reverse_slot(pos) if back else pos, gap)
            x, y = round(ox + a * k), round(oy + b * k)
            w, h = (
                max(1, round(ox + (a + 63) * k) - x),
                max(1, round(oy + (b + 88) * k) - y),
            )
            self.rectangles[i] = x, y, w, h
            if back:
                canvas.create_rectangle(
                    x - 2 * k,
                    y - 2 * k,
                    x + w + 2 * k,
                    y + h + 2 * k,
                    fill="black",
                    outline="",
                )
            if i in images:
                im = ImageTk.PhotoImage(
                    images[i].resize((w, h), Image.Resampling.LANCZOS)
                )
                self.photos.append(im)
                canvas.create_image(x, y, image=im, anchor="nw")
            else:
                canvas.create_rectangle(
                    x,
                    y,
                    x + w,
                    y + h,
                    fill="#f6e8df" if i in self.errors else "#e2edeb",
                    outline="white",
                )
                canvas.create_text(
                    x + w / 2,
                    y + h / 2,
                    width=max(1, w - 9),
                    text=self.paths[i].stem[:32]
                    + (t("\nCheck", "\nPrüfen") if i in self.errors else "\n…"),
                    fill=INK,
                    justify="center",
                )
            if i in self.errors or str(i) in self.table.selection():
                canvas.create_rectangle(
                    x + 1,
                    y + 1,
                    x + w - 1,
                    y + h - 1,
                    outline="#de6425" if i in self.errors else "#40ffe2",
                    width=3,
                )

        if not back:
            for x0, y0, x1, y1 in inner_ticks(used, gap):
                canvas.create_line(
                    ox + x0 * k,
                    oy + y0 * k,
                    ox + x1 * k,
                    oy + y1 * k,
                    fill="white",
                    width=1,
                )
        if name == "Bogen" and len(indices) < 9 and not self.busy and not self.job:
            # Only a control in the preview. Keep its outline clear of the trim
            # marks on the previous row and never put it on a duplex back.
            a, b = slot(min(set(range(9)) - used), gap)
            x, y = ox + a * k, oy + b * k
            self.next_slot = x, y, x + 63 * k, y + 88 * k
            canvas.create_rectangle(
                x + 5 * k,
                y + 5 * k,
                x + 58 * k,
                y + 83 * k,
                outline="#aed0c8",
                dash=(4, 3),
                fill="#f3f9f8",
            )
            canvas.create_text(
                x + 31.5 * k,
                y + 44 * k,
                text=t("+ Card", "+ Karte") if k > 1.45 else "+",
                font=("Segoe UI", 10, "bold"),
                fill=TEAL,
            )

    def show(self, page):
        self.regroup()
        self.page = page = max(0, min(page, len(self.pages) - 1))
        name, indices = self.pages[page]
        back = name == "Rückseite"
        self.jump.configure(
            text=t("Go to duplex", "Zu den MDFCs")
            if name == "Bogen"
            else t("Go to sheets", "Zu den Bögen"),
            state="normal"
            if self.pages[0][0] != self.pages[-1][0] and self.pages[0][0] == "Bogen"
            else "disabled",
        )
        title = (
            tr(name)
            if name == "Bogen"
            else t("Duplex  ·  ", "Wendebogen  ·  ") + tr(name)
        )
        self.page_label.configure(text=f"{title}     {page + 1} / {len(self.pages)}")
        self.prev.configure(state="normal" if page else "disabled")
        self.next.configure(
            state="normal" if page + 1 < len(self.pages) else "disabled"
        )
        self.hint.configure(
            text=t(
                "Flip on long edge  ·  cut from the front",
                "Über die lange Kante wenden  ·  vorne schneiden",
            )
            if back
            else t(
                "Click a card to choose artwork",
                "Karte anklicken, um das Artwork zu wählen",
            )
            if indices
            else t(
                "One to nine cards per A4 page with cut marks",
                "Eine bis neun Karten pro A4-Bogen mit Schnittmarken",
            )
        )
        self.draw()
        self.token += 1
        token = self.token
        opt = self.options()
        images = self.back_images if back else self.images
        pending = [i for i in indices if i not in images]

        def step():
            if token != self.token or not pending or self.busy:
                return
            i = pending.pop(0)
            p = self.paths[i]
            selected = self.choices.get(i) or self.entries.get(i)
            output = None
            if self.job and selected:
                from proxycraft.proof import exported

                if not (back and custom_back(selected, opt)):
                    side = (
                        int(back) if opt.duplex and modal(selected) else selected.side
                    )
                    output = exported(self.tools, i, side)

            def load():
                try:
                    entry = selected or plan(p, opt)
                except Exception as exc:
                    try:
                        return None, small(Entry(p)), exc
                    except Exception:
                        raise exc
                if not entry.card and entry.reason.startswith("Ausgabe wählen"):
                    return entry, None, ValueError(entry.reason)
                if output:
                    view = Entry(output)
                elif back and custom_back(entry, opt):
                    view = Entry(custom_back(entry, opt))
                elif opt.duplex and modal(entry):
                    view = paired_face(entry, int(back))
                else:
                    view = entry
                try:
                    return entry, small(view), None
                except Exception as exc:
                    return entry, None, exc

            task = self.app.pool.submit(load)

            def poll():
                if token != self.token:
                    return
                if not task.done():
                    self.win.after(55, poll)
                    return
                changed = False
                try:
                    entry, im, error = task.result()
                    if im is not None:
                        im.thumbnail((300, 420))
                        images[i] = im
                    if entry:
                        self.entries[i] = entry
                        changed = name == "Bogen" and modal(entry) and opt.duplex
                    if error:
                        self.errors[i] = tr(str(error))
                    else:
                        self.errors.pop(i, None)
                    if not self.job and entry:
                        self.describe(i, entry)
                    if error and not (
                        entry and entry.reason.startswith("Ausgabe wählen")
                    ):
                        raise error
                except Exception as exc:
                    self.errors[i] = tr(str(exc))
                    self.table.set(str(i), "state", t("Review", "Prüfen"))
                    self.table.item(str(i), tags=("review",))
                if changed:
                    self.show(self.page)
                    return
                self.draw()
                step()

            self.win.after(40, poll)

        step()

    def stop(self):
        if self.busy:
            self.cancel.set()
            self.status.configure(
                text=t(
                    "Stopping after the current step…",
                    "Stopp nach dem laufenden Schritt …",
                )
            )
            self.stop_button.configure(state="disabled")

    def start(self, indices=None):
        if self.busy or not self.paths:
            return
        partial = indices is not None
        ids = list(indices) if partial else list(range(len(self.paths)))
        if not ids or any(i < 0 or i >= len(self.paths) for i in ids):
            return
        if self.profile and (not self.force or self.vinyl.get()):
            messagebox.showwarning(
                t("ICC profile", "ICC-Profil"),
                t(
                    "Choose “Re-render all cards” and turn off vinyl to use a printer profile. You can also clear the ICC profile under Image quality.",
                    "Für das Druckerprofil bitte „Immer alle neu rendern“ wählen und Vinyl ausschalten. Alternativ das ICC-Profil unter Bildqualität entfernen.",
                ),
                parent=self.win,
            )
            return
        missing = [i for i in self.unresolved() if i in ids]
        if missing:
            self.go_to(missing[0])
            self.edit(missing[0])
            return
        for i, entry in self.entries.items():
            if i not in ids:
                continue
            if (
                self.duplex.get()
                and entry.reason == "MDFC · Ausgabe prüfen"
                and i not in self.choices
            ):
                self.filter.set("")
                self.table.selection_set(str(i))
                self.table.see(str(i))
                self.go_to(i)
                self.status.configure(
                    text=t(
                        "Ambiguous double-faced card · choose a printing",
                        "MDFC nicht eindeutig · bitte Edition wählen",
                    )
                )
                self.edit(i)
                return
        self.tools.begin(ids)
        self.token += 1
        self.filter.set("")
        self.lock(True)
        self.job = None
        self.generation += 1
        self.cancel = Event()
        self.bar.configure(value=0, maximum=len(ids))
        events = queue.Queue()
        files = [
            self.choices.get(i) or self.entries.get(i) or self.paths[i] for i in ids
        ]
        # Unpinned copies flow together. Explicit slot reservations also apply
        # to reprints on a partially used sheet.
        for i in ids:
            if self.errors.get(i, "").startswith("Rahmen prüfen · "):
                self.errors.pop(i)
            self.table.set(str(i), "state", t("Waiting", "Wartet"))
        self.status.configure(text=t("Preparing job…", "Auftrag wird vorbereitet …"))
        task = self.app.pool.submit(
            run,
            files,
            self.target,
            self.options(),
            lambda *args: events.put(args),
            self.cancel,
            preflight=True,
        )

        def poll():
            done = task.done()
            while not events.empty():
                i, msg = events.get()
                if i >= 0:
                    row = str(ids[i])
                    self.table.set(row, "state", tr(msg))
                    self.table.see(row)
                    self.table.item(
                        row, tags=("review" if msg.startswith("Prüfen ·") else "",)
                    )
                    self.bar.configure(
                        value=i
                        + int(
                            msg.startswith(
                                (
                                    "MDFC ",
                                    "Bogen ",
                                    "Prüfen ·",
                                    "Text ·",
                                    "Raster ·",
                                    "Original ·",
                                )
                            )
                        )
                    )
                    msg = f"{i + 1} / {len(files)}   ·   " + tr(msg)
                if not self.cancel.is_set():
                    self.status.configure(text=tr(msg)[:68])
            if not done:
                self.win.after(100, poll)
                return
            try:
                self.job = job = task.result()
                self.tools.finished(job, ids)
                for pos, record in self.tools.last_positions.items():
                    self.table.set(str(pos), "state", tr(record["Platz"]))
                    self.images.pop(pos, None)
                    self.back_images.pop(pos, None)
                prefix = (
                    t("Stopped", "Gestoppt")
                    if job.stopped
                    else t("Incomplete", "Unvollständig")
                    if job.count < len(files)
                    else t("Done", "Fertig")
                )
                cards = (
                    t("1 card", "1 Karte")
                    if job.count == 1
                    else t(f"{job.count} cards", f"{job.count} Karten")
                )
                review = len(job.records) - job.count
                pdfs = "1 PDF" if len(job.pdfs) == 1 else f"{len(job.pdfs)} PDFs"
                self.status.configure(
                    text="   ·   ".join(
                        (
                            prefix,
                            cards,
                            t(f"{review} to review", f"{review} prüfen"),
                            pdfs,
                        )
                    )
                )
                self.detail.configure(
                    text=t(
                        "No print PDF created. Check the report for errors.",
                        "Keine Druck-PDF erstellt. Fehler im Protokoll prüfen.",
                    )
                    if self.force and job.count < len(files)
                    else t(
                        "See Print report.txt in the output folder for details.",
                        "Details stehen in Protokoll.txt im Ergebnisordner.",
                    )
                )
                if job.stopped:
                    self.detail.configure(
                        text=t(
                            "Resume from the Print menu. Completed renders are reused if the cache is on.",
                            "Im Menü Druck fortsetzen. Mit Cache werden fertige Karten wiederverwendet.",
                        )
                    )
            except EditionsRequired as exc:
                self.lock(False)
                self.entries.update(zip(ids, exc.entries))
                for i, e in zip(ids, exc.entries):
                    self.describe(i, e)
                self.status.configure(text=tr(str(exc)))
                self.review()
                return
            except FrameReview as exc:
                self.lock(False)
                self.entries.update(zip(ids, exc.entries))
                for i, entry in zip(ids, exc.entries):
                    self.describe(i, entry)
                for pos, hint in exc.issues.items():
                    i = ids[pos]
                    self.errors[i] = "Rahmen prüfen · " + hint
                    self.table.set(str(i), "state", t("Check frame", "Rahmen prüfen"))
                    self.table.item(str(i), tags=("review",))
                first_issue = next(iter(exc.issues))
                i = ids[first_issue]
                self.table.selection_set(str(i))
                self.table.see(str(i))
                self.go_to(i)
                self.status.configure(text=tr(str(exc)))
                if exc.can_replace:
                    quantity = (
                        t("this card", "dieser Karte")
                        if len(exc.issues) == 1
                        else t(f"{len(exc.issues)} cards", f"{len(exc.issues)} Karten")
                    )
                    examples = ", ".join(dict.fromkeys(exc.issues.values()))
                    if len(examples) > 160:
                        examples = examples[:157] + " …"
                    if messagebox.askyesno(
                        t("Review special frames", "Sonderrahmen prüfen"),
                        t(
                            f"The selected frame could not be typeset reliably for {quantity}.\n\n{examples}\n\nContinue with the chosen artwork in a standard frame? Cropping may change.",
                            f"Bei {quantity} lässt sich der gewählte Rahmen nicht "
                            f"sicher neu setzen.\n\n{examples}\n\n"
                            "Mit den gewählten Illustrationen im Standardrahmen fortfahren? "
                            "Der Ausschnitt kann sich ändern.",
                        ),
                        parent=self.win,
                    ):
                        self.standard_frames.set(True)
                        self.start(indices)
                else:
                    messagebox.showwarning(
                        t("Check frame", "Rahmen prüfen"),
                        exc.issues[first_issue]
                        + t(
                            "\n\nReview the highlighted printings or templates. Rendering has not started yet.",
                            "\n\nBitte die markierten Ausgaben "
                            "oder die Vorlagen prüfen. Es wurde noch nichts gerendert.",
                        ),
                        parent=self.win,
                    )
                return
            except Stopped:
                self.status.configure(text=t("Check cancelled.", "Prüfung gestoppt."))
            except Exception as exc:
                self.status.configure(text=t("Job failed", "Auftrag fehlgeschlagen"))
                messagebox.showerror(
                    t("A4 output", "A4-Ausgabe"), tr(str(exc)), parent=self.win
                )
            self.lock(False)
            self.show(self.page)

        self.win.after(90, poll)
