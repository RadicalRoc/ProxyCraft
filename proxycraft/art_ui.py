"""Artwork picker and opt-in searches for improvements at native resolution."""

import tkinter as tk
from collections import Counter
from threading import Event
from tkinter import filedialog, ttk

from PIL import Image, ImageOps, ImageTk

from proxycraft import notices as messagebox
from proxycraft import theme as skin
from proxycraft.batch import paired_face
from proxycraft.catalog import face
from proxycraft.dialogs import (
    DANGER,
    MINT,
    PAPER,
    TEAL,
    TEXT,
    action,
    dialog,
    drop_zone,
    error,
    label,
    section,
    table,
)
from proxycraft.i18n import t, tr
from proxycraft.layout import two_faces
from proxycraft.library import (
    STANDARD,
    Choice,
    choices,
    choose,
    low_quality,
    preferred,
    viewport,
)
from proxycraft.quality import IMAGE_ERRORS, native_ppi, rgb


def caption(row, side):
    card = face(row.card, side)
    return (
        (card.get("printed_name") or card["name"])
        + "   ·   "
        + (f"{card['set'].upper()} {card['collector_number']}")
    )


def thumbnail(im, master, size):
    return ImageTk.PhotoImage(
        ImageOps.contain(im, size, Image.Resampling.LANCZOS), master=master
    )


class Artwork:
    def __init__(self, workspace, index, side):
        self.ws = workspace
        self.index = index
        self.side = side
        self.row = workspace.rows()[index]
        self.items = []
        self.icons = []
        self.task = None
        self.cancel = Event()
        self.ratio = STANDARD
        self.drag = None
        self.current = None
        self.crop = None
        self.photo = None
        self.win = w = dialog(
            workspace.win,
            t("Artwork library", "Artwork-Bibliothek"),
            (1152, 780),
            (865, 610),
        )
        close = w.dismiss

        def dismiss():
            self.cancel.set()
            close()

        w.dismiss = dismiss
        w.bind("<Destroy>", self.release, add="+")
        head = section(w, bg=skin.NAVY, pad=14)
        self.flip = action(head, "", self.change_side, dark=True)
        self.flip.pack(side="right")
        self.name = label(head, "", 14, color=skin.INK, bold=True)
        self.name.pack(side="left")
        foot = section(w, bottom=True)
        action(foot, t("Cancel", "Abbrechen"), w.dismiss).pack(side="left")
        action(
            foot, t("Use automatic choice", "Automatische Auswahl"), self.automatic
        ).pack(side="left", padx=8)
        self.apply = action(
            foot,
            t("Use artwork", "Motiv übernehmen"),
            self.save,
            primary=True,
            state="disabled",
        )
        self.apply.pack(side="right")
        top = section(w, bg=PAPER, pad=10)
        action(top, t("Add file…", "Datei hinzufügen …"), self.pick).pack(side="left")
        self.search = action(
            top,
            t("Search online", "Online suchen"),
            lambda: self.load(True),
            primary=True,
        )
        self.search.pack(side="left", padx=(8, 12))
        self.info = label(top, "", 9, color=TEXT, wraplength=552)
        self.info.pack(side="left")
        panel = tk.Frame(w, bg=skin.PANEL, padx=10, pady=10)
        panel.pack(side="left", fill="y", padx=(10, 0), pady=(0, 10))
        label(panel, t("Sources", "Quellen"), 11, bold=True).pack(
            anchor="w", pady=(0, 8)
        )
        style = ttk.Style(w)
        style.configure(
            "Art.Treeview",
            rowheight=74,
            background=skin.PANEL,
            font=skin.body(15),
            fieldbackground=skin.PANEL,
            foreground=skin.BODY,
            borderwidth=0,
        )
        style.map(
            "Art.Treeview",
            background=[("selected", skin.SELECT)],
            foreground=[("selected", skin.MINT)],
        )
        self.grid = ttk.Treeview(
            panel, show="tree", style="Art.Treeview", selectmode="browse", height=3
        )
        self.grid.column("#0", width=328, stretch=False)
        self.grid.bind("<<TreeviewSelect>>", self.select)
        scroll = ttk.Scrollbar(panel, orient="vertical", command=self.grid.yview)
        scroll.pack(side="right", fill="y")
        self.grid.configure(yscrollcommand=scroll.set)
        self.grid.pack(fill="both", expand=True)
        pane = tk.Frame(w, bg=skin.PANEL)
        pane.pack(side="left", fill="both", expand=True, padx=10, pady=(0, 10))
        self.lock = tk.BooleanVar(value=True)
        self.remember = tk.BooleanVar(value=False)
        self.pinned = False
        options = section(pane, bottom=True, pad=8)
        for txt, var in [
            (
                t(
                    "Lock artwork and printing in this project",
                    "Motiv und Ausgabe im Projekt sperren",
                ),
                self.lock,
            ),
            (
                t(
                    "Remember for this printing and face on this PC",
                    "Für diese Ausgabe und Seite auf diesem PC merken",
                ),
                self.remember,
            ),
        ]:
            skin.switch(
                options,
                text=txt,
                variable=var,
            ).pack(anchor="w")
        self.detail = label(options, "", 9, bold=True, color=TEAL)
        self.detail.pack(anchor="w", pady=(5, 0))
        tools = section(pane, bottom=True, bg=PAPER, pad=5)
        action(tools, t("Center", "Zentrieren"), self.reset, compact=True).pack(
            side="left"
        )
        label(tools, "Zoom", 9, color=TEXT).pack(side="left", padx=(16, 2))
        self.scale = ttk.Scale(
            tools, from_=1, to=8, orient="horizontal", command=self.zoom
        )
        self.scale.pack(fill="x", expand=True, side="left", padx=6)
        self.canvas = c = tk.Canvas(
            pane, bg=skin.NAVY, cursor="fleur", highlightthickness=0
        )
        c.pack(fill="both", expand=True)
        self.dnd = drop_zone(c, self.drop)
        drop_zone(self.grid, self.drop)
        c.bind("<Configure>", lambda _: self.resize())
        c.bind("<Button-1>", self.press)
        c.bind("<B1-Motion>", self.move)
        c.bind(
            "<MouseWheel>",
            lambda e: self.scale.set(
                max(1, min(8, self.scale.get() * (1.12 if e.delta > 0 else 0.89)))
            ),
        )
        c.bind("<Double-1>", lambda _: self.reset())
        self.load()

    def release(self, event):
        if event.widget is self.win:
            # A pending worker may outlive the window. Release Tcl handles here.
            self.cancel.set()
            if self.task:
                self.task.cancel()
                self.task = None
            self.icons.clear()
            self.photo = None
            self.lock = self.remember = None

    def change_side(self):
        if two_faces(self.row):
            self.side = 1 - self.side
            self.load()

    def load(self, search=False):
        self.cancel.set()
        self.cancel = Event()
        if not search:
            self.ratio = STANDARD
            self.name.configure(text=caption(self.row, self.side))
            self.flip.configure(
                state="normal" if two_faces(self.row) else "disabled",
                text=t("Front", "Vorne") if self.side else t("Back", "Hinten"),
            )
            self.items.clear()
            self.icons.clear()
            self.grid.delete(*self.grid.get_children())
            self.current = None
            self.canvas.delete("all")
            self.apply.configure(state="disabled")
            self.pinned = bool(preferred(self.row, self.side, self.ws.root))
            self.remember.set(self.pinned)
        self.info.configure(
            text=t(
                "Checking matching illustrations…",
                "Motive der Ausgabe werden geprüft …",
            ),
            fg=TEXT,
        )
        self.search.configure(state="disabled")
        task = self.task = self.ws.ui.app.pool.submit(
            choices,
            self.row,
            self.side,
            self.ws.ui.options(),
            self.ws.root,
            search=search,
            cancel=self.cancel,
        )

        def done():
            if self.task is not task:
                return
            if not task.done():
                self.win.after(70, done)
                return
            self.search.configure(state="normal")
            if task.exception():
                self.info.configure(text=tr(str(task.exception())), fg=DANGER)
                return
            results, self.ratio, reason = task.result()
            first = not self.items
            old = {x.key for x in self.items}
            for item in results:
                if item.key not in old:
                    self.add(item)
            if first and self.items:
                self.grid.selection_set("0")
            hint = (
                t(
                    "Drag the crop. Drop a file on the image.",
                    "Ausschnitt ziehen oder Bilddatei ablegen.",
                )
                if self.dnd
                else t(
                    "Drag the crop. Use the wheel to zoom.",
                    "Ausschnitt ziehen, mit dem Mausrad zoomen.",
                )
            )
            self.info.configure(
                text=(tr(reason) + "  ·  " if reason else "") + hint, fg=TEXT
            )

        done()

    def add(self, item):
        i = len(self.items)
        self.items.append(item)
        self.icons.append(thumbnail(item.image, self.win, (89, 66)))
        self.grid.insert(
            "",
            "end",
            iid=str(i),
            text="  " + tr(item.source)[:36] + "\n  " + item.description,
            image=self.icons[i],
        )

    def pick(self):
        filename = filedialog.askopenfilename(
            parent=self.win,
            title=t("Choose artwork", "Motiv wählen"),
            filetypes=[
                (t("Images", "Bilder"), "*.png *.jpg *.jpeg *.tif *.tiff *.webp")
            ],
        )
        if filename:
            self.drop([filename])

    def drop(self, files):
        if not files:
            return
        try:
            for path in files:
                self.add(Choice(rgb(path), t("Local file", "Eigene Datei")))
        except IMAGE_ERRORS as exc:
            error(self.win, exc)
            return
        i = str(len(self.items) - 1)
        self.grid.selection_set(i)
        self.grid.see(i)
        self.info.configure(
            text=t(
                "Local only. The original file stays untouched.",
                "Nur lokal. Die Originaldatei bleibt unverändert.",
            ),
            fg=TEXT,
        )

    def select(self, event=None):
        if not self.grid.selection():
            return
        idx = int(self.grid.selection()[0])
        self.current = self.items[idx]
        self.lock.set(
            True
            if idx
            else paired_face(self.row, self.side).locked
            or not paired_face(self.row, self.side).art
        )
        self.apply.configure(state="normal")
        current = face(self.row.card, self.side)
        self.reset()
        if not idx and (v := current.get("_crop")):
            x, y, r, b = v
            self.center = ((x + r) / 2, (y + b) / 2)
            v0 = viewport(self.current.image.size, ratio=self.ratio)
            self.scale.set(max(1, min(8, (v0[2] - v0[0]) / (r - x))))
            self.crop = v
        self.resize()

    def reset(self):
        self.center = (0.5, 0.5)
        self.scale.set(1)
        self.crop = None
        self.draw()

    def resize(self):
        if not self.current:
            return
        c = self.canvas
        w, h = c.winfo_width() - 26, c.winfo_height() - 26
        if w < 24 or h < 24:
            return
        pic = self.current.image
        self.photo = thumbnail(pic, c, (w, h))
        self.geom = (
            (w + 26 - self.photo.width()) // 2,
            (h + 26 - self.photo.height()) // 2,
            self.photo.width(),
            self.photo.height(),
        )
        self.draw()

    def press(self, event):
        if self.current and self.photo:
            self.drag = (event.x, event.y, self.center)

    def move(self, event):
        if self.drag and self.current:
            x, y, old = self.drag
            self.center = (
                old[0] + (event.x - x) / self.geom[2],
                old[1] + (event.y - y) / self.geom[3],
            )
            self.zoom(self.scale.get())

    def zoom(self, value):
        if not self.current:
            return
        self.crop = viewport(
            self.current.image.size, self.center, float(value), self.ratio
        )
        l, top, r, b = self.crop
        self.center = ((l + r) / 2, (top + b) / 2)
        self.draw()

    def draw(self):
        if not self.photo or not self.current:
            return
        x, y, w, h = self.geom
        im = self.current.image
        c = self.canvas
        c.delete("all")
        c.create_image(x, y, anchor="nw", image=self.photo)
        l, top, r, b = self.crop or viewport(im.size, ratio=self.ratio)
        if (
            self.crop
            and self.scale.get() == 1
            and abs(self.center[0] - 0.5) < 0.00001
            and abs(self.center[1] - 0.5) < 0.00001
        ):
            self.crop = None
        x0, y0, x1, y1 = x + w * l, y + h * top, x + w * r, y + h * b
        for rect in [
            (x, y, x + w, y0),
            (x, y1, x + w, y + h),
            (x, y0, x0, y1),
            (x1, y0, x + w, y1),
        ]:
            c.create_rectangle(*rect, outline="", stipple="gray50", fill=skin.NAVY)
        c.create_rectangle(x0, y0, x1, y1, outline=MINT, width=2)
        size = (round(im.width * (r - l)), round(im.height * (b - top)))
        self.detail.configure(
            text=t("Crop before upscaling", "Ausschnitt vor Skalierung")
            + f"    {size[0]} × {size[1]} px   ·   ≈ {native_ppi(size)} ppi"
        )

    def commit(self, result):
        rows = list(self.ws.rows())
        rows[self.index] = result
        self.ws.replace_rows(rows, self.index)
        self.win.dismiss()

    def save(self):
        if self.current is None:
            return
        try:
            self.commit(
                choose(
                    self.row,
                    self.side,
                    self.current,
                    self.ws.root,
                    crop=self.crop,
                    locked=self.lock.get(),
                    remember=self.remember.get(),
                    clear=self.pinned and not self.remember.get(),
                )
            )
        except (ValueError, OSError) as exc:
            error(self.win, exc)

    def automatic(self):
        clear = self.pinned and messagebox.askyesno(
            "ProxyCraft",
            t(
                "Also forget the saved favorite for this printing on this PC?",
                "Auch den gespeicherten Favoriten für diese Ausgabe auf diesem PC vergessen?",
            ),
            parent=self.win,
        )
        try:
            self.commit(choose(self.row, self.side, None, self.ws.root, clear=clear))
        except (ValueError, OSError) as exc:
            error(self.win, exc)


class Improvement:
    def __init__(self, workspace):
        self.ws = workspace
        if not workspace.ui.paths:
            workspace.need_selection()
            return
        self.win = w = dialog(
            workspace.win,
            t("Find better artwork", "Bessere Motive suchen"),
            (996, 726),
            (760, 555),
        )
        self.cancel = Event()
        self.pending = []
        self.changes = []
        self.skipped = Counter()
        self.photos = []
        self.job = None
        old_close = w.dismiss

        def close():
            self.cancel.set()
            old_close()

        w.dismiss = close
        w.bind("<Destroy>", self.release, add="+")
        h = section(w, bg=skin.NAVY, pad=14)
        label(
            h,
            t("Review artwork quality", "Bildqualität prüfen"),
            14,
            color=skin.INK,
            bold=True,
        ).pack(side="left")
        self.count = label(h, "", 10, color=MINT, bold=True)
        self.count.pack(side="right")
        f = section(w, bottom=True)
        action(f, t("Close", "Schließen"), w.dismiss).pack(side="left")
        self.apply = action(
            f,
            t("Use selected images", "Markierte Bilder übernehmen"),
            self.save,
            primary=True,
            state="disabled",
        )
        self.apply.pack(side="right")
        top = section(w, pad=10)
        label(top, t("Search below", "Suche unter"), 10, bold=True).pack(side="left")
        self.threshold = ttk.Combobox(
            top, values=(300, 400, 600), width=5, state="readonly"
        )
        self.threshold.current(1)
        self.threshold.pack(side="left", padx=8)
        label(top, t("ppi, including partial crops", "ppi, auch Teilmotive")).pack(
            side="left"
        )
        self.run = action(
            top, t("Search online", "Online suchen"), self.start, primary=True
        )
        self.run.pack(side="right")
        self.note = label(
            w,
            t(
                "Checks the same artwork only. Locked and custom images are skipped. "
                "Only public card data is sent to image providers. Select the replacements you want.",
                "Nur dasselbe Motiv. Eigene und gesperrte Bilder werden ausgelassen. Nur öffentliche Kartendaten "
                "gehen an die Bildquellen. Gewünschte Ersetzungen selbst markieren.",
            ),
            color=TEXT,
            wraplength=725,
        )
        self.note.pack(padx=12, pady=8, anchor="w")
        preview = section(w, bottom=True, pad=10)
        self.labels = []
        for _ in range(2):
            box = tk.Frame(preview, bg=skin.PANEL)
            box.pack(side="left", expand=True)
            pic = label(box, "")
            pic.pack()
            desc = label(box, "", 9, color=TEAL, bold=True)
            desc.pack()
            self.labels.append((pic, desc))
        panel = tk.Frame(w, bg=skin.PANEL)
        panel.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.grid = table(
            panel,
            [
                ("card", t("Card", "Karte"), 254, True),
                ("from", t("Previous", "Bisher"), 126, False),
                ("to", t("Proposed", "Vorschlag"), 134, False),
                ("source", t("Source", "Quelle"), 166, True),
            ],
        )
        self.grid.bind("<<TreeviewSelect>>", self.select)

    def release(self, event):
        if event.widget is self.win:
            self.cancel.set()
            if self.job:
                self.job.cancel()
                self.job = None
            self.photos.clear()

    def start(self):
        self.cancel = Event()
        self.opt = self.ws.ui.options()
        self.pending = []
        self.skipped.clear()
        self.changes.clear()
        self.grid.delete(*self.grid.get_children())
        self.select()
        for i, row in enumerate(self.ws.rows()):
            for side in (0, 1) if self.opt.duplex and two_faces(row) else (row.side,):
                self.pending.append((i, row, side))
        self.limit = int(self.threshold.get())
        self.threshold.configure(state="disabled")
        self.run.configure(text=t("Stop", "Stopp"), command=self.halt)
        self.advance(0)

    def halt(self):
        self.cancel.set()
        if self.job:
            self.job.cancel()
        self.run.configure(text=t("Search again", "Erneut suchen"), command=self.start)
        self.threshold.configure(state="readonly")
        result = [
            (
                sum(self.skipped[k] for k in ("same", "offer", "incomplete")),
                t("searched", "gesucht"),
            ),
            (self.skipped["offer"], t("proposed", "Vorschläge")),
            (self.skipped["good"] + self.skipped["skip"], t("skipped", "ausgelassen")),
            (
                self.skipped["manual"] + self.skipped["incomplete"],
                t("inconclusive", "offen"),
            ),
        ]
        self.note.configure(text="    ·    ".join(f"{n} {s}" for n, s in result))
        self.select()

    def advance(self, n):
        if self.cancel.is_set():
            return
        self.count.configure(text=f"{n} / {len(self.pending)}")
        if n >= len(self.pending):
            self.halt()
            return
        i, row, side = self.pending[n]
        if row.card:
            self.note.configure(text=caption(row, side))
        self.job = task = self.ws.ui.app.pool.submit(
            low_quality, row, side, self.opt, self.limit, cancel=self.cancel
        )

        def done():
            if self.cancel.is_set() or self.job is not task:
                return
            if not task.done():
                self.win.after(70, done)
                return
            if task.exception():
                self.skipped["manual"] += 1
            else:
                status, current, new = task.result()
                self.skipped[status] += 1
                if status == "offer":
                    key = str(len(self.changes))
                    self.changes.append((i, side, current, new))
                    self.grid.insert(
                        "",
                        "end",
                        iid=key,
                        values=(
                            caption(row, side),
                            f"{current.ppi} ppi",
                            f"{new.ppi} ppi",
                            tr(new.source),
                        ),
                    )
            self.advance(n + 1)

        self.win.after(25, done)

    def select(self, event=None):
        keys = self.grid.selection()
        self.apply.configure(
            state="normal" if keys and self.cancel.is_set() else "disabled"
        )
        self.photos = []
        for image, title in self.labels:
            image.configure(image="")
            title.configure(text="")
        if not keys:
            return
        key = self.grid.focus()
        items = self.changes[int(key if key in keys else keys[-1])][2:]
        for (image, title), item in zip(self.labels, items):
            self.photos.append(thumbnail(item.image, self.win, (300, 166)))
            image.configure(image=self.photos[-1])
            title.configure(text=tr(item.source) + "   ·   " + item.description)

    def save(self):
        keys = self.grid.selection()
        if not keys or not self.cancel.is_set():
            return
        rows = list(self.ws.rows())
        try:
            for key in keys:
                i, side, _, new = self.changes[int(key)]
                rows[i] = choose(rows[i], side, new, self.ws.root)
        except (OSError, ValueError) as exc:
            error(self.win, exc)
            return
        self.ws.replace_rows(rows, self.changes[int(keys[0])][0])
        self.win.dismiss()
