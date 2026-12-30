"""Responsive shell for the A4 workspace. State and print jobs stay in BatchWindow."""

import tkinter as tk
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageTk

from proxycraft import theme as ui
from proxycraft.assets import UPSCALE_MODES
from proxycraft.i18n import t, tr
from proxycraft.icons import icon
from proxycraft.project import recent
from proxycraft.queue_ui import QueueTable, cached_thumbnails
from proxycraft.stage import Stage


def row(parent, gap=0, pad=0, **options):
    frame = tk.Frame(parent, bg=parent["bg"], **options)
    frame.pack(fill="x", pady=gap, padx=pad)
    return frame


def label(parent, title, size=16, *, color=ui.BODY, bold=False, **kw):
    return tk.Label(
        parent,
        bg=parent["bg"],
        text=title,
        font=ui.heading(size) if bold else ui.body(size),
        fg=color,
        anchor="w",
        padx=0,
        pady=0,
        **kw,
    )


def glyph(parent, name, size=18, color=ui.TEAL):
    return tk.Label(
        parent, image=icon(parent, name, color, size), bg=parent["bg"], bd=0
    )


def line(parent, pad=0):
    tk.Frame(parent, height=1, bg=ui.LINE).pack(fill="x", padx=pad)


def horizontal(parent, **kw):
    tk.Frame(parent, bg=ui.LINE, width=1, height=22).pack(side="left", **kw)


class Section:
    """One collapsible group in the print settings inspector."""

    def __init__(self, parent, title, symbol, expanded=True):
        self.open = expanded
        self.user_set = False
        self.box = box = row(parent)
        self.head = head = tk.Frame(
            box,
            bg=ui.PAPER,
            cursor="hand2",
            takefocus=True,
            highlightthickness=1,
            highlightbackground=ui.PAPER,
            highlightcolor=ui.TEAL,
            padx=15,
            pady=11,
        )
        head.pack(fill="x")
        glyph(head, symbol, 19).pack(side="left", padx=(0, 9))
        label(head, title, 17, color=ui.INK, bold=True).pack(side="left")
        self.arrow = glyph(head, "up", 16, ui.TEXT)
        self.arrow.pack(side="right")
        self.inner = tk.Frame(box, bg=ui.PAPER, padx=17, pady=1)
        for part in (head, *head.winfo_children()):
            part.bind("<Button-1>", self.toggle)
        head.bind("<space>", self.toggle)
        head.bind("<Return>", self.toggle)
        head.bind("<Enter>", lambda e: self.tint(ui.PANEL))
        head.bind("<Leave>", lambda e: self.tint(ui.PAPER))
        self.draw()
        line(parent, 16)

    def tint(self, bg):
        for part in (self.head, *self.head.winfo_children()):
            part.configure(bg=bg)
        self.head.configure(highlightbackground=bg)

    def draw(self):
        self.arrow.configure(
            image=icon(self.head, "up" if self.open else "down", ui.TEXT, 16)
        )
        if self.open:
            self.inner.pack(fill="x", pady=(0, 13))
        else:
            self.inner.pack_forget()

    def toggle(self, event=None):
        self.user_set = True
        self.open = not self.open
        self.draw()
        return "break"


class Desk:
    def __init__(self, window, render_all):
        self.ui = window
        self.win = w = window.win
        self.ready = False
        self.groups = {}
        self.queue_images = {}
        self.tried = set()
        self.loading = None
        self._widths = None
        self._empty = None
        self.left_open = self.right_open = True
        self.head = tk.Frame(w, bg=ui.NAVY, padx=17, pady=10)
        self.head.pack(fill="x")
        ui.brand(self.head)
        self.navigation = tk.Frame(self.head, bg=ui.NAVY)
        self.navigation.pack(side="left")
        self.top_right = tk.Frame(self.head, bg=ui.NAVY)
        self.top_right.pack(side="right")
        line(w)
        self.footer()
        self.body = body = tk.Frame(w, bg=ui.LINE)
        body.pack(fill="both", expand=True)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)
        self.left = tk.Frame(body, bg=ui.PAPER, width=310)
        self.right = tk.Frame(body, bg=ui.PAPER, width=304)
        self.middle = tk.Frame(body, bg=ui.MAT)
        self.left.grid(row=0, column=0, sticky="nsew", padx=(0, 1))
        self.right.grid(row=0, column=2, sticky="nsew", padx=(1, 0))
        self.middle.grid(row=0, column=1, sticky="nsew")
        self.left.pack_propagate(False)
        self.right.pack_propagate(False)
        self.imports()
        self.settings(render_all)
        self.preview()

    def control(self, btn):
        self.ui.controls.append((btn, str(btn.cget("state"))))
        return btn

    def button(self, parent, text, callback, symbol=None, role="", **kw):
        return self.control(
            ui.command(parent, text, callback, role=role, symbol=symbol, **kw)
        )

    def footer(self):
        b = self.ui
        foot = tk.Frame(self.win, bg=ui.NAVY, padx=17, pady=11)
        foot.pack(side="bottom", fill="x")
        b.bar = ttk.Progressbar(self.win)
        b.bar.pack(side="bottom", fill="x")
        self.progress = glyph(foot, "star", 16, ui.GOLD)
        self.progress.pack(side="left", padx=(0, 10))
        b.start_button = ui.command(
            foot,
            t("Create print PDF", "Druck-PDF erstellen"),
            b.start,
            symbol="pdf",
            role="Export",
            size=20,
        )
        b.start_button.pack(side="right")
        b.stop_button = ui.command(
            foot, t("Stop", "Stopp"), b.stop, role="Caution", symbol="stop"
        )
        b.folder_button = ui.command(
            foot,
            t("Output folder", "Ausgabeordner"),
            self.open_output,
            role="Tool",
            symbol="folder",
            tip=lambda: str(b.job.folder if b.job else b.target),
        )
        b.folder_button.pack(side="right", padx=(8, 13))
        b.pdf_button = ui.command(
            foot,
            t("Open PDF", "PDF öffnen"),
            b.open_sheet,
            role="Highlight",
            symbol="open",
        )
        b.status = label(foot, "", 16, color=ui.BODY, width=1)
        b.status.pack(side="left", fill="x", expand=True)
        ui.tooltip(b.status, lambda: b.status.cget("text"))
        self.info = label(foot, "", 15, color=ui.TEAL)
        self.info.pack(side="left", padx=5)

    def open_output(self):
        import os

        from proxycraft.dialogs import error

        b = self.ui
        path = b.job.folder if b.job else b.target
        try:
            path.mkdir(exist_ok=True, parents=True)
            os.startfile(path)
        except OSError as exc:
            error(self.win, exc)

    def imports(self):
        b = self.ui
        left = self.left
        head = row(left, (16, 12), 17)
        glyph(head, "stack", 21).pack(side="left", padx=(0, 9))
        label(head, t("Print queue", "Druckliste"), 21, bold=True, color=ui.INK).pack(
            side="left"
        )
        self.count = label(head, "0", 16, color=ui.TEAL, bold=True)
        self.count.pack(side="left", padx=9)
        self.more = self.button(
            head,
            "",
            self.more_options,
            "dots",
            "Icon",
            size=19,
            tip=t("More import options", "Weitere Importoptionen"),
        )
        self.more.pack(side="right")
        actions = row(left, 0, 16)
        actions.columnconfigure(0, weight=3)
        actions.columnconfigure(1, weight=2)
        self.deck = self.button(
            actions, t("Decklist", "Deckliste"), b.deck, "deck", "Import"
        )
        self.deck.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.add = self.button(
            actions, t("Card", "Karte"), b.add_card, "plus", "Add", color=ui.MINT
        )
        self.add.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        secondary = row(left, (8, 13), 16)
        for j, (title, sym, fn) in enumerate(
            [
                (t("Files", "Dateien"), "files", b.add_files),
                (t("Folder", "Ordner"), "folder", lambda: b.pick(True)),
                ("", "refresh", b.reload),
            ]
        ):
            secondary.columnconfigure(j, weight=int(j < 2))
            self.button(
                secondary,
                title,
                fn,
                sym,
                "Tiny",
                size=16,
                tip=t("Reload folder", "Ordner neu laden") if j == 2 else None,
            ).grid(row=0, column=j, sticky="ew", padx=(6 if j else 0, 0))
        options = self.more_box = tk.Frame(left, bg=ui.PANEL, padx=15, pady=8)
        b.input = label(options, "", 14, color=ui.TEXT, width=1)
        b.input.pack(fill="x")
        b.recursive = self.toggle(
            options, t("Include subfolders", "Unterordner einbeziehen"), False, b.reload
        )
        files = row(options, (4, 2))
        self.button(
            files, t("Load report", "Protokoll laden"), b.restore, role="Tiny"
        ).pack(side="left", fill="x", expand=True, padx=(0, 3))
        self.button(
            files, t("Save list", "Liste sichern"), b.save_list, role="Tiny"
        ).pack(side="left", fill="x", expand=True, padx=(3, 0))
        self.queue_box = tk.Frame(left, bg=ui.PAPER)
        self.start_box = tk.Frame(left, bg=ui.PAPER)
        queue = self.queue_box
        b.filter = tk.StringVar()
        find = row(queue, (0, 10), 15)
        self.search = ttk.Entry(find, textvariable=b.filter, style="Search.TEntry")
        self.search.pack(fill="x")
        self.placeholder = label(
            find, t("Search cards…", "Karten suchen …"), 15, color=ui.DIM
        )
        self.placeholder.configure(bg=ui.NAVY, cursor="xterm")
        self.placeholder.bind("<Button-1>", lambda e: self.search.focus_set())
        self.lens = glyph(find, "search", 16, ui.DIM)
        self.lens.configure(bg=ui.NAVY, cursor="xterm")
        self.lens.place(x=9, rely=0.5, anchor="w")
        self.lens.bind("<Button-1>", lambda e: self.search.focus_set())
        self.erase = ui.command(
            find, "", lambda: b.filter.set(""), symbol="close", role="Icon", size=14
        )
        self.search.bind("<Escape>", lambda e: b.filter.set(""))
        self.search.bind("<FocusIn>", lambda e: self.field())
        self.search.bind("<FocusOut>", lambda e: self.field())
        b.filter.trace_add("write", self.filter)
        self.win.bind("<Control-f>", self.find, add="+")
        actions = tk.Frame(queue, bg=ui.PAPER, padx=12, pady=9)
        actions.pack(side="bottom", fill="x")
        self.queue_actions = []
        for title, sym, func, hint in [
            (
                t("Copy", "Kopie"),
                "copy",
                b.duplicate,
                t("Duplicate", "Duplizieren") + "   Ctrl+D",
            ),
            (
                t("Remove", "Entfernen"),
                "minus",
                b.remove,
                t("Remove selection", "Auswahl entfernen"),
            ),
            ("", "bin", b.clear, t("Clear print queue", "Druckliste leeren")),
        ]:
            button = self.button(actions, title, func, sym, "Tiny", tip=hint, size=16)
            button.pack(side="left", expand=bool(title), fill="x", padx=3)
            self.queue_actions.append(button)
        b.detail = label(
            queue,
            "",
            14,
            color=ui.TEXT,
            width=1,
            wraplength=265,
            height=2,
            justify="left",
        )
        b.detail.pack(side="bottom", fill="x", padx=15, pady=(8, 0))
        ui.tooltip(b.detail, lambda: b.detail.cget("text"))
        self.editors = tk.Frame(queue, bg=ui.PANEL, padx=8, pady=7)
        self.editors.pack(side="bottom", fill="x")
        self.holder = holder = tk.Frame(queue, bg=ui.PAPER)
        holder.pack(fill="both", expand=True, padx=(8, 4))
        table = b.table = QueueTable(holder)
        self.empty_match = label(
            holder, t("No matches", "Keine Treffer"), 16, color=ui.TEXT
        )
        scroll = ttk.Scrollbar(holder, orient="vertical", command=table.yview)

        def scroll_changed(first, last):
            scroll.set(first, last)
            self.warm_queue()

        table.configure(yscrollcommand=scroll_changed)
        scroll.pack(side="right", fill="y")
        table.pack(side="left", fill="both", expand=True)
        for key, fn in [
            ("<Double-1>", b.open_selected),
            ("<Return>", b.open_selected),
            ("<Delete>", lambda _: b.remove()),
            ("<Control-d>", lambda _: b.duplicate()),
            ("<<TreeviewSelect>>", b.select),
        ]:
            table.bind(key, fn)
        self.win.bind("<Control-o>", lambda _: b.deck())
        self.win.bind("<Control-n>", lambda _: b.add_card())

    def more_options(self):
        if self.more_box.winfo_manager():
            self.more_box.pack_forget()
            self.more.configure(style="Icon.TButton")
        else:
            target = self.start_box if self._empty else self.queue_box
            self.more_box.pack(fill="x", before=target, pady=(0, 8))
            self.more.configure(style="Highlight.TButton")

    def field(self):
        if self.ui.filter.get() or self.search.focus_get() is self.search:
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=33, rely=0.5, anchor="w")
        if self.ui.filter.get():
            self.erase.place(relx=1, x=-4, rely=0.5, anchor="e")
        else:
            self.erase.place_forget()

    def find(self, event=None):
        if not self.left_open:
            self.toggle_side(True)
        if self.ui.paths:
            self.search.focus_set()
            self.search.selection_range(0, "end")
        return "break"

    def filter(self, *_):
        b = self.ui
        b.filter_rows()
        b.table.schedule()
        self.warm_queue()
        self.field()
        n = len(b.table.get_children())
        self.count.configure(text=f"{n} / {len(b.paths)}" if b.filter.get() else str(n))
        if n or not b.filter.get():
            self.empty_match.place_forget()
        else:
            self.empty_match.place(relx=0.5, y=57, anchor="n")

    def toggle(self, parent, title, default, cmd=None):
        value = tk.BooleanVar(value=default)
        widget = ui.switch(parent, text=title, variable=value, command=cmd)
        self.control(widget).pack(fill="x", pady=1)
        return value

    def settings(self, render_all):
        from proxycraft.batch_ui import MODES
        from proxycraft.review import quality_window

        b = self.ui
        head = row(self.right, (16, 12), 17)
        glyph(head, "settings", 21).pack(side="left", padx=(0, 10))
        label(head, t("Settings", "Einstellungen"), 21, bold=True, color=ui.INK).pack(
            side="left"
        )
        self.calibrate = self.button(
            head,
            "",
            lambda: b.tools.calibrate(),
            "print",
            "Icon",
            size=19,
            tip=t("Printer calibration", "Druckerkalibrierung"),
        )
        self.calibrate.pack(side="right")
        self.settings_area = area = tk.Canvas(
            self.right,
            bg=ui.PAPER,
            highlightthickness=0,
            width=230,
            yscrollincrement=19,
        )
        rail = ttk.Scrollbar(self.right, orient="vertical", command=area.yview)
        area.configure(yscrollcommand=rail.set)
        rail.pack(side="right", fill="y")
        area.pack(side="left", expand=True, fill="both")
        panel = tk.Frame(area, bg=ui.PAPER)
        child = area.create_window(0, 0, anchor="nw", window=panel)

        def size(event):
            if event.widget is area:
                area.itemconfigure(child, width=event.width)
            area.configure(
                scrollregion=(
                    0,
                    0,
                    area.winfo_width(),
                    max(panel.winfo_height(), area.winfo_height()),
                )
            )

        panel.bind("<Configure>", size)
        area.bind("<Configure>", size)

        def scroll(e):
            if (
                str(e.widget).startswith(str(area))
                and panel.winfo_height() > area.winfo_height()
            ):
                area.yview_scroll(-3 if e.delta > 0 else 3, "units")
                return "break"

        self.win.bind("<MouseWheel>", scroll, add="+")

        def group(key, title, symbol, show=True):
            self.groups[key] = Section(panel, title, symbol, show)
            return self.groups[key].inner

        def select(parent, items, index):
            picker = self.control(
                ttk.Combobox(parent, state="readonly", values=items, width=8)
            )
            picker.pack(fill="x", pady=(0, 4))
            picker.current(index)
            # Do not silently change a printing preset while scrolling the inspector.
            picker.bind("<MouseWheel>", lambda e: scroll(e) or "break")
            return picker

        presets = row(panel, (0, 12), 17)
        label(presets, t("Export preset", "Exportprofil"), 15, color=ui.TEXT).pack(
            anchor="w", pady=(0, 5)
        )
        b.preset_field = select(
            presets,
            (
                t("Preview  ·  450 ppi", "Vorschau  ·  450 ppi"),
                t("Print  ·  1200 ppi", "Druck  ·  1200 ppi"),
                "Maximum  ·  2400 ppi",
                t("Custom", "Eigene Einstellungen"),
            ),
            2 if b.app.dpi.get() == 2400 else 3,
        )
        line(panel, 16)
        sheet = group("layout", t("Sheet layout", "Drucklayout"), "layout")
        spec = row(sheet, (0, 10))
        for index, title in enumerate(["A4", "63 × 88 mm", "100 %"]):
            if index:
                horizontal(spec, padx=11)
            label(spec, title, 16, color=ui.TEXT).pack(side="left")
        gap = row(sheet)
        label(gap, t("Gap", "Abstand")).pack(side="left")
        b.mm = label(gap, "0,0 mm", 15, color=ui.TEAL, bold=True)
        b.mm.pack(side="right")
        b.gap = self.control(ui.Slider(sheet, 0, 4, 0.1, lambda _: b.draw()))
        b.gap.pack(fill="x", pady=(1, 7))
        b.duplex = self.toggle(
            sheet,
            t("Pair two-sided cards", "Wendekarten beidseitig"),
            True,
            lambda: b.refresh(keep=True),
        )
        label(
            sheet, t("Long edge  ·  4 mm gap", "Lange Kante  ·  4 mm"), 14, color=ui.DIM
        ).pack(anchor="w", padx=(38, 0), pady=(0, 6))
        b.split = self.toggle(
            sheet, t("PDF per sheet or pair", "PDF je Bogen oder Paar"), False
        )
        render = group("render", t("Rendering", "Neusatz"), "render")
        b.mode = select(render, list(map(tr, MODES.values())), 3 if render_all else 0)
        b.mode.bind("<<ComboboxSelected>>", lambda _: b.refresh(keep=True))
        dpi = row(render, (7, 0))
        label(dpi, t("Resolution", "Auflösung")).pack(side="left")
        b.res = label(dpi, f"{b.app.dpi.get()} ppi", 15, color=ui.TEAL, bold=True)
        b.res.pack(side="right")
        b.dpi = self.control(
            ui.Slider(render, 300, 2400, 50, lambda x: b.res.configure(text=f"{x} ppi"))
        )
        b.dpi.set(b.app.dpi.get())
        b.dpi.pack(fill="x", pady=(2, 9))
        b.up = select(render, list(map(tr, UPSCALE_MODES.values())), b.app.up.current())
        b.reuse = self.toggle(
            render, t("Reuse completed renders", "Fertige Renderings nutzen"), True
        )
        b.standard_frames = self.toggle(
            render, t("Allow standard frame", "Standardrahmen als Ersatz"), False
        )
        quality = group(
            "quality", t("Colour & quality", "Farbe & Qualität"), "palette", False
        )
        b.vinyl = self.toggle(
            quality, t("Vinyl · softer blues", "Vinyl · Blau/Cyan mildern"), True
        )
        for key, var in (
            (t("Sharpen artwork", "Motive schärfen"), b.app.sharpen),
            (t("Find artwork online", "Motive online suchen"), b.app.online),
        ):
            self.control(ui.switch(quality, text=key, variable=var)).pack(
                fill="x", pady=1
            )
        b.quality = self.button(
            quality,
            t("Image quality", "Bildqualität"),
            lambda: quality_window(b),
            "quality",
        )
        b.quality.pack(fill="x", pady=(6, 0))
        self.button(
            quality, t("Deck style", "Deckstil"), lambda: b.tools.style(), "cards"
        ).pack(fill="x", pady=(6, 0))
        self.button(
            quality,
            t("Printer calibration", "Druckerkalibrierung"),
            lambda: b.tools.calibrate(),
            "print",
        ).pack(fill="x", pady=(6, 0))
        out = group("output", t("Output", "Ausgabe"), "folder", False)
        b.layered = self.toggle(
            out, t("Save PhotoCraft files", "PhotoCraft speichern"), True
        )
        self.button(
            out,
            t("Change folder", "Zielordner ändern"),
            lambda: b.pick(False),
            "folder",
        ).pack(fill="x", pady=(6, 4))
        b.output = label(out, b.target.name, 15, color=ui.TEXT, width=1)
        b.output.pack(fill="x")
        ui.tooltip(b.output, lambda: str(b.target))

    def preview(self):
        b = self.ui
        center = self.middle
        bar = tk.Frame(center, bg=ui.NAVY, padx=10, pady=8)
        bar.pack(fill="x")
        self.show_left = ui.command(
            bar,
            "",
            lambda: self.toggle_side(True),
            symbol="sidebar",
            role="Icon",
            tip=t("Show or hide queue", "Druckliste ein- oder ausblenden"),
        )
        self.show_left.pack(side="left", padx=(0, 5))
        self.show_right = ui.command(
            bar,
            "",
            lambda: self.toggle_side(False),
            symbol="panel",
            role="Icon",
            tip=t("Show or hide settings", "Einstellungen ein- oder ausblenden"),
        )
        self.show_right.pack(side="right", padx=(4, 0))
        self.redo = self.button(
            bar,
            "",
            lambda: b.tools.undo(True),
            "redo",
            "Icon",
            tip=t("Redo", "Wiederholen") + "   Ctrl+Y",
        )
        self.redo.pack(side="right")
        self.undo = self.button(
            bar,
            "",
            lambda: b.tools.undo(),
            "undo",
            "Icon",
            tip=t("Undo", "Rückgängig") + "   Ctrl+Z",
        )
        self.undo.pack(side="right")
        tk.Frame(bar, bg=ui.LINE, width=1, height=20).pack(side="right", padx=6)
        self.save = self.button(
            bar,
            "",
            lambda: b.tools.save_project(),
            "save",
            "Icon",
            tip=t("Save project", "Projekt speichern") + "   Ctrl+S",
            color=ui.MINT,
        )
        self.save.pack(side="right")
        self.open = self.button(
            bar,
            "",
            lambda: b.tools.open_project(),
            "folder",
            "Icon",
            tip=t("Open project", "Projekt öffnen") + "   Ctrl+Shift+O",
        )
        self.open.pack(side="right")
        self.title = label(bar, "", 18, bold=True, color=ui.INK, width=1)
        self.title.pack(side="left", expand=True, fill="x", padx=3)
        ui.tooltip(
            self.title,
            lambda: str(b.tools.file or b.tools.name or self.title.cget("text")),
        )
        line(center)
        dock = tk.Frame(center, bg=ui.NAVY, padx=10, pady=7)
        dock.pack(side="bottom", fill="x")
        tk.Frame(center, bg=ui.LINE, height=1).pack(side="bottom", fill="x")
        nav = tk.Frame(dock, bg=ui.NAVY)
        nav.pack(side="left")
        b.prev = ui.command(
            nav,
            "",
            lambda: b.show(b.page - 1),
            symbol="left",
            role="Icon",
            tip=t("Previous sheet", "Vorheriger Bogen") + "   PgUp",
        )
        b.prev.pack(side="left")
        b.page_label = label(nav, "", 15, bold=True, color=ui.BODY)
        b.page_label.pack(side="left", padx=4)
        b.next = ui.command(
            nav,
            "",
            lambda: b.show(b.page + 1),
            symbol="right",
            role="Icon",
            tip=t("Next sheet", "Nächster Bogen") + "   PgDn",
        )
        b.next.pack(side="left")
        b.jump = ui.command(
            dock,
            "",
            b.jump_sheet,
            symbol="flip",
            role="Tool",
            tip=t(
                "Switch to duplex or single-sided",
                "Ein- und beidseitige Bögen wechseln",
            ),
        )
        self.zoom = tk.Frame(dock, bg=ui.NAVY)
        self.zoom.pack(side="right")
        self.minus = ui.command(
            self.zoom,
            "",
            lambda: self.stage.zoom(-1),
            symbol="minus",
            role="Icon",
            tip=t("Zoom out", "Verkleinern"),
        )
        self.minus.pack(side="left")
        self.percent = ui.command(
            self.zoom,
            "100 %",
            lambda: self.stage.fit(),
            role="Quiet",
            tip=t(
                "Ctrl + wheel to zoom. Hold the middle button to pan.",
                "Strg + Mausrad zoomt. Mit gedrücktem Mausrad verschieben.",
            ),
        )
        self.percent.pack(side="left")
        self.plus = ui.command(
            self.zoom,
            "",
            lambda: self.stage.zoom(1),
            symbol="plus",
            role="Icon",
            tip=t("Zoom in", "Vergrößern"),
        )
        self.plus.pack(side="left")
        self.fit = ui.command(
            self.zoom,
            "",
            lambda: self.stage.fit(),
            symbol="fit",
            role="Icon",
            tip=t("Fit to workspace", "An Arbeitsfläche anpassen"),
        )
        self.fit.pack(side="left")
        b.hint = label(dock, "", 14, color=ui.DIM, width=1)
        b.hint.configure(anchor="center")
        ui.tooltip(b.hint, lambda: b.hint.cget("text"))
        b.canvas = tk.Canvas(
            center,
            width=100,
            height=100,
            bg=ui.MAT,
            highlightthickness=0,
            cursor="hand2",
        )
        b.canvas.pack(fill="both", expand=True)
        self.stage = Stage(self)
        self.middle.bind(
            "<Configure>", lambda e: self.stage.controls() if self.ready else None
        )
        self.win.bind("<Prior>", lambda e: self.turn(e, -1), add="+")
        self.win.bind("<Next>", lambda e: self.turn(e, 1), add="+")

    def turn(self, event, step):
        if event.widget.winfo_class() not in (
            "TCombobox",
            "Treeview",
            "TEntry",
            "Text",
        ):
            self.ui.show(self.ui.page + step)
            return "break"

    def connect(self, workspace):
        b = self.ui
        workspace.title = self.title
        workspace.info = self.info
        workspace.top = self.head
        workspace.bar.attach(self.navigation, self.top_right)
        horizontal(self.top_right, padx=(8, 13))
        self.single = self.button(
            self.top_right,
            t("Single card", "Einzelkarte"),
            b.single,
            "pen",
            "Tiny",
            tip=t("Single-card editor", "Einzelkarten-Editor"),
        )
        self.single.pack(side="left")
        self.tools = tk.Frame(self.head, bg=ui.NAVY)
        self.tools.pack(side="right", padx=(4, 17))
        self.update = self.button(
            self.tools,
            t("Update deck", "Deck aktualisieren"),
            workspace.refresh_deck,
            "refresh",
            "Tool",
            tip=t("Update deck", "Deck aktualisieren") + "   Ctrl+R",
        )
        self.update.pack(side="left")
        self.changes = self.button(
            self.tools,
            t("Changes", "Änderungen"),
            workspace.diff,
            "compare",
            "Tool",
            tip=t("Print changes", "Änderungen drucken"),
        )
        self.changes.pack(side="left")
        self.tools_text = (self.update.cget("text"), self.changes.cget("text"))
        b.review_button = ui.command(
            self.head,
            "",
            b.review,
            role="Caution",
            symbol="warning",
            tip=t("Review unresolved printings", "Offene Ausgaben prüfen"),
        )
        self.selection_actions = []
        for title, sym, fn, tip in [
            (
                t("Compare", "Vergleich"),
                "proof",
                workspace.proof,
                t("Compare with original", "Mit Original vergleichen") + "   F6",
            ),
            (
                t("Art", "Motiv"),
                "art",
                workspace.artwork,
                t("Artwork library", "Artwork-Bibliothek") + "   F7",
            ),
            (
                t("Type", "Schrift"),
                "type",
                workspace.type_window,
                t("Edit type and text", "Schrift und Text bearbeiten"),
            ),
        ]:
            btn = self.button(
                self.editors, title, fn, sym, "Quiet", tip=tip, size=16, color=ui.TEAL
            )
            btn.pack(side="left", expand=True, fill="x")
            self.selection_actions.append(btn)
        self.ready = True
        self.win.bind("<Configure>", self.resize, add="+")
        self.win.bind("<Control-Key-0>", lambda e: self.stage.fit(), add="+")
        self.win.bind("<Control-plus>", lambda e: self.stage.zoom(1), add="+")
        self.win.bind("<Control-minus>", lambda e: self.stage.zoom(-1), add="+")

    def update_start(self):
        b = self.ui
        box = self.start_box
        for child in box.winfo_children():
            child.destroy()
        line(box, 16)
        recent_list = recent(b.tools.root)[:4]
        if recent_list:
            title = row(box, (18, 10), 17)
            glyph(title, "history", 17, ui.TEXT).pack(side="left", padx=(0, 7))
            label(
                title,
                t("Recent projects", "Zuletzt geöffnet"),
                17,
                bold=True,
                color=ui.INK,
            ).pack(side="left")
            for item in recent_list:
                path = Path(item["file"])
                name = path.stem
                if len(name) > 26:
                    name = name[:24] + "…"
                ui.command(
                    box,
                    name,
                    lambda p=path: b.tools.safe(lambda: b.tools.open_project(p)),
                    role="Recent",
                    symbol="file",
                    color=ui.TEAL,
                    tip=str(path),
                ).pack(fill="x", padx=16, pady=(0, 6))
        else:
            title = row(box, (18, 10), 17)
            glyph(title, "folder", 17, ui.TEXT).pack(side="left", padx=(0, 7))
            label(title, t("Projects", "Projekte"), 17, bold=True, color=ui.INK).pack(
                side="left"
            )
        ui.command(
            box,
            t("Open project", "Projekt öffnen"),
            lambda: b.tools.safe(b.tools.open_project),
            role="Tool",
            symbol="folder",
        ).pack(fill="x", padx=16, pady=(2, 6))
        line(box, 16)
        if b.tools.recovery.is_file():
            ui.command(
                box,
                t("Recover last session", "Letzte Sitzung wiederherstellen"),
                lambda: b.tools.safe(b.tools.recover),
                role="Quiet",
                symbol="history",
                color=ui.TEAL,
            ).pack(fill="x", padx=15, pady=(8, 0))
        ui.command(
            box,
            t("Try sample sheet", "Beispielbogen laden"),
            lambda: b.tools.safe(b.tools.sample),
            symbol="sheet",
            role="Quiet",
            color=ui.GOLD,
        ).pack(fill="x", padx=16, pady=(8, 0))

    def queue(self):
        b = self.ui
        self.queue_images.clear()
        self.tried.clear()
        self.warm_queue()
        if self._empty is not None and self._empty == (not b.paths):
            self.state()
            return
        self._empty = not b.paths
        if self._empty:
            self.queue_box.pack_forget()
            self.update_start()
            self.start_box.pack(fill="both", expand=True)
        else:
            self.start_box.pack_forget()
            self.queue_box.pack(fill="both", expand=True)
            self.field()
        self.state()

    def warm_queue(self):
        if self.loading is None and self.ui.paths:
            self.loading = self.win.after(95, self.load_visible)

    def load_visible(self):
        self.loading = None
        b = self.ui
        if b.busy or not b.table.winfo_ismapped():
            return
        rows = b.table.get_children()
        start, end = b.table.yview()
        entries = []
        for key in rows[int(start * len(rows)) : int(end * len(rows)) + 2]:
            i = int(key)
            entry = b.choices.get(i) or b.entries.get(i)
            if (
                entry
                and entry.card
                and not entry.direct
                and i not in self.queue_images
                and i not in self.tried
            ):
                self.tried.add(i)
                entries.append(
                    (
                        i,
                        entry,
                        0
                        if b.duplex.get() and entry.card.get("card_faces")
                        else entry.side,
                    )
                )
        if not entries:
            return
        generation = b.generation
        task = b.app.pool.submit(lambda: dict(cached_thumbnails(entries)))

        def poll():
            if b.generation != generation or b.busy or task.cancelled():
                return
            if not task.done():
                self.win.after(60, poll)
                return
            for idx, image in task.result().items():
                if idx not in self.queue_images:
                    self.thumbnail(idx, image)

        self.win.after(60, poll)

    def thumbnail(self, idx, image):
        if self.queue_images.get(idx, (None,))[0] is image:
            return
        # A small preview for each card visited, without fetching extra artwork.
        im = image.resize((20, 28), Image.Resampling.LANCZOS)
        thumb = ImageTk.PhotoImage(im, master=self.win)
        self.queue_images[idx] = (image, thumb)
        self.ui.table.item(str(idx), image=thumb)

    def toggle_side(self, left):
        if left:
            self.left_open = not self.left_open
        else:
            self.right_open = not self.right_open
        for visible, frame, toggle in [
            (self.left_open, self.left, self.show_left),
            (self.right_open, self.right, self.show_right),
        ]:
            if visible:
                frame.grid()
            else:
                frame.grid_remove()
            toggle.configure(style="Icon.TButton" if visible else "Highlight.TButton")

    def resize(self, event):
        if event.widget is not self.win:
            return
        width = event.width
        if width < 20:
            return
        # Leave all four section headers reachable on shorter displays.
        render = self.groups["render"]
        large = event.height >= 858
        if not render.user_set and render.open != large:
            render.open = large
            render.draw()
        sizes = (
            min(350, max(288, round(width * 0.221))),
            min(330, max(275, round(width * 0.211))),
            width < 1190,
        )
        if sizes == self._widths:
            return
        self._widths = sizes
        left, right, compact = sizes
        self.left.configure(width=left)
        self.right.configure(width=right)
        self.ui.detail.configure(wraplength=left - 32)
        for btn, title in zip((self.update, self.changes), self.tools_text):
            btn.configure(text="" if compact else title)
        self.single.configure(text="" if compact else t("Single card", "Einzelkarte"))

    def history(self, workspace):
        for btn, states in [
            (self.undo, workspace.history.past),
            (self.redo, workspace.history.future),
        ]:
            btn.configure(state="normal" if states and not self.ui.busy else "disabled")

    def state(self):
        if not self.ready:
            return
        b = self.ui
        self.history(b.tools)
        for btn in (self.update, self.changes):
            btn.configure(state="normal" if b.paths and not b.busy else "disabled")
        for btn in (*self.selection_actions, *self.queue_actions[:2]):
            btn.configure(
                state="normal" if b.table.selection() and not b.busy else "disabled"
            )
        b.folder_button.configure(state="disabled" if b.busy else "normal")
        b.stop_button.pack_forget()
        b.pdf_button.pack_forget()
        if b.busy:
            b.stop_button.pack(side="right", before=b.folder_button, padx=8)
        elif b.job and b.job.pdfs:
            b.pdf_button.pack(side="right", before=b.folder_button, padx=(0, 8))
        self.stage.controls()
