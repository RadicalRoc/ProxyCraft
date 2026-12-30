"""Synchronized proof viewer, live type controls and deck-wide review."""

import tkinter as tk
from tkinter import ttk

from PIL import ImageTk

from proxycraft import theme as skin
from proxycraft.catalog import face, type_label
from proxycraft.dialogs import (
    DANGER,
    MINT,
    PAPER,
    TEAL,
    TEXT,
    action,
    dialog,
    label,
    section,
    table,
)
from proxycraft.i18n import t, tr
from proxycraft.layout import two_faces
from proxycraft.proof import SIZE, compare_face, detail, exported, visible_box
from proxycraft.style import ADJUST, edit_face


def _caption(row, side):
    card = face(row.card, side)
    return (
        (card.get("printed_name") or card["name"])
        + "   ·   "
        + (f"{card['set'].upper()} {card['collector_number']}")
    )


class View:
    """One viewport for both sides of the comparison. Never allocate an 8x bitmap."""

    def __init__(self, parent, split=False):
        self.zoom = 1
        self.center = (0.5, 0.5)
        self.ratio = 0.5
        self.drag = None
        self.data = None
        self.controls = section(parent, pad=8)
        row = self.controls
        self.split = tk.BooleanVar(value=split)
        self.mark = tk.BooleanVar(value=True)
        for text, variable in [
            (t("Slider", "Schieberegler"), self.split),
            (t("Highlight", "Markieren"), self.mark),
        ]:
            skin.switch(
                row,
                text=text,
                variable=variable,
                command=self.draw,
            ).pack(side="left", padx=(0, 8))
        action(row, "+", lambda: self.scale(1.25), compact=True).pack(side="right")
        self.level = label(row, "100 %", 10, bold=True, width=7)
        self.level.pack(side="right", padx=4)
        action(row, "−", lambda: self.scale(0.8), compact=True).pack(side="right")
        action(row, t("Fit", "Ganz"), self.reset, compact=True).pack(
            side="right", padx=5
        )
        action(row, t("Text", "Text"), self.body, compact=True).pack(side="right")
        status = section(parent, bottom=True, pad=10)
        self.message = label(status, "", 10, bold=True, wraplength=620)
        self.message.pack(fill="x")
        self.metrics = label(status, "", 9, color=TEXT)
        self.metrics.pack(fill="x")
        self.canvas = c = tk.Canvas(
            parent, bg=skin.MAT, highlightthickness=0, cursor="fleur"
        )
        c.pack(fill="both", expand=True)
        c.bind("<Configure>", lambda _: self.schedule())
        c.bind("<MouseWheel>", self.wheel)
        c.bind("<Button-1>", self.press)
        c.bind("<B1-Motion>", self.move)
        c.bind("<Double-1>", lambda _: self.reset())
        c.bind("<ButtonRelease-1>", lambda _: setattr(self, "drag", None))
        self.photo = []
        self.timer = None
        self.geom = None
        c.bind("<Destroy>", self.release)

    def release(self, event):
        # A future may still hold the Python controller. Dispose of Tk
        # variables and images on the UI thread, not during worker-side GC.
        if self.timer:
            self.canvas.after_cancel(self.timer)
            self.timer = None
        self.data = None
        self.photo.clear()
        self.split = self.mark = None

    def reset(self):
        self.zoom = 1
        self.center = (0.5, 0.5)
        self.ratio = 0.5
        self.draw()

    def body(self):
        self.center = (0.5, 0.775)
        self.zoom = 2
        self.draw()

    def scale(self, factor):
        self.zoom = max(1, min(8, self.zoom * factor))
        self.draw()

    def wheel(self, e):
        if not self.geom:
            return
        x, y, w, h = self.geom
        if not self.split.get() and e.x > x + w:
            x += w + 18
        pos = ((e.x - x) / w, (e.y - y) / h)
        z = max(1, min(8, self.zoom * (1.25 if e.delta > 0 else 0.8)))
        self.center = tuple(
            v + (max(0, min(1, p)) - 0.5) * (1 / self.zoom - 1 / z)
            for v, p in zip(self.center, pos)
        )
        self.zoom = z
        self.schedule()

    def press(self, e):
        if not self.geom:
            return
        x, y, w, h = self.geom
        self.drag = (
            e.x,
            e.y,
            self.center,
            self.split.get() and abs(e.x - (x + w * self.ratio)) < 24,
        )

    def move(self, e):
        if self.drag and self.geom:
            x, y, w, h = self.geom
            sx, sy, old, slider = self.drag
            if slider:
                self.ratio = max(0.015, min(0.985, (e.x - x) / w))
            else:
                self.center = (
                    old[0] + (sx - e.x) / w / self.zoom,
                    old[1] + (sy - e.y) / h / self.zoom,
                )
            self.schedule()

    def schedule(self):
        if not self.timer:
            self.timer = self.canvas.after(14, self.draw)

    def status(self, text, failed=False):
        self.data = None
        self.canvas.delete("all")
        self.metrics.configure(text="")
        self.message.configure(text=text, fg=DANGER if failed else TEXT)
        self.photo.clear()

    def show(self, data):
        self.data = data
        self.message.configure(
            text=data[2].summary(), fg=TEAL if data[2].clear else DANGER
        )
        self.metrics.configure(text=data[2].metrics())
        self.draw()

    def draw(self):
        canvas = self.canvas
        if self.timer:
            canvas.after_cancel(self.timer)
            self.timer = None
        if not self.data:
            return
        cw, ch = canvas.winfo_width(), canvas.winfo_height()
        if cw < 100 or ch < 100:
            return
        self.level.configure(text=f"{self.zoom * 100:.0f} %")
        canvas.delete("all")
        split = self.split.get()
        w = min(
            cw - 26 if split else (cw - 42) // 2, round((ch - 48) * SIZE[0] / SIZE[1])
        )
        h = round(w * SIZE[1] / SIZE[0])
        x = (cw - (w if split else 2 * w + 18)) // 2
        y = (ch - h + 22) // 2
        self.geom = (x, y, w, h)
        box = visible_box(self.center, self.zoom)
        self.center = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        first, second, report = self.data
        a, b = (detail(pic, box, (w, h)) for pic in (first, second))
        cut = round(w * self.ratio)
        if split:
            b.paste(a.crop((0, 0, cut, h)), (0, 0))
        self.photo = []
        for i, pic in enumerate([b] if split else [a, b]):
            left = x + i * (w + 18)
            self.photo.append(ImageTk.PhotoImage(pic, master=canvas))
            canvas.create_image(left, y, image=self.photo[-1], anchor="nw")
            if self.mark.get():
                for x0, y0, x1, y1 in report.areas:

                    def fit(f):
                        return min(1, max(0, f * self.zoom))

                    l, r = [left + w * fit(v / SIZE[0] - box[0]) for v in (x0, x1)]
                    top, bot = [y + h * fit(v / SIZE[1] - box[1]) for v in (y0, y1)]
                    if r - l > 1 and bot - top > 1:
                        canvas.create_rectangle(
                            l, top, r, bot, outline="#ff9a48", width=2
                        )
        if split:
            pos = x + cut
            canvas.create_line(pos, y, pos, y + h, fill=MINT, width=2)
            center = y + h // 2
            canvas.create_oval(
                pos - 14,
                center - 14,
                pos + 14,
                center + 14,
                outline=skin.NAVY,
                fill=MINT,
            )
            canvas.create_image(
                pos, center, image=skin.icon(canvas, "swap", skin.NAVY, 18)
            )
        for j, title in enumerate([t("ORIGINAL", "VORLAGE"), t("PROOF", "DRUCKBILD")]):
            pos = x + ((0.25 + 0.5 * j) * w if split else j * (w + 18) + w / 2)
            canvas.create_text(
                pos,
                y - 17,
                text=title,
                fill=MINT if j else skin.INK,
                font=skin.heading(14),
            )


class Proof:
    def __init__(self, workspace, index, side):
        self.ws = workspace
        self.index = index
        self.side = side
        self.next_task = None
        self.win = w = dialog(
            workspace.win, t("Print proof", "Druckvergleich"), (1110, 856), (700, 540)
        )
        bar = section(w, bg=skin.NAVY)
        action(bar, "‹", lambda: self.step(-1), dark=True).pack(side="left")
        action(bar, "›", lambda: self.step(1), dark=True).pack(
            side="left", padx=(4, 10)
        )
        self.button = action(bar, "", self.flip, dark=True)
        self.button.pack(side="right")
        action(
            bar,
            t("Edit type", "Schrift bearbeiten"),
            self.edit,
            dark=True,
            primary=True,
        ).pack(side="right", padx=8)
        self.caption = label(bar, "", 12, color=skin.INK, bold=True)
        self.caption.pack(side="left", fill="x", expand=True)
        foot = section(w, bottom=True, bg=PAPER, pad=8)
        action(foot, t("Close", "Schließen"), lambda: w.dismiss(), compact=True).pack(
            side="right"
        )
        self.source = label(foot, "", 9, color=TEXT)
        self.source.pack(side="left")
        self.viewer = View(w)
        w.bind("<Destroy>", self.release)
        w.bind("<Left>", lambda _: self.step(-1))
        w.bind("<Right>", lambda _: self.step(1))
        self.load()

    def release(self, event):
        if event.widget is self.win and self.next_task:
            self.next_task.cancel()
            self.next_task = None

    def step(self, delta):
        rows = self.ws.rows()
        for d in range(1, len(rows) + 1):
            idx = (self.index + delta * d) % len(rows)
            if rows[idx].card:
                self.index = idx
                self.side = rows[idx].side
                self.load()
                break

    def flip(self):
        if two_faces(self.ws.rows()[self.index]):
            self.side = 1 - self.side
            self.load()

    def edit(self):
        self.editor = TypeEditor(self.ws, self.index, self.side, self)

    def load(self):
        row = self.ws.rows()[self.index]
        self.caption.configure(text=_caption(row, self.side))
        self.button.configure(
            state="normal" if two_faces(row) else "disabled",
            text=t("Front", "Vorne") if self.side else t("Back", "Hinten"),
        )
        self.viewer.status(t("Preparing proof…", "Druckbild wird berechnet …"))
        existing = exported(self.ws, self.index, self.side)
        tip = t(
            "    ·    Scroll to zoom, drag to pan",
            "    ·    Mausrad zum Zoomen, ziehen zum Verschieben",
        )
        self.source.configure(text="")
        if self.next_task:
            self.next_task.cancel()
        future = self.next_task = self.ws.ui.app.pool.submit(
            compare_face,
            row,
            self.side,
            self.ws.ui.options(),
            existing,
            with_source=True,
        )

        def done():
            if self.next_task is not future:
                return
            if not future.done():
                self.win.after(70, done)
            elif future.exception():
                self.viewer.status(tr(str(future.exception())), True)
            else:
                images, source = future.result()
                self.source.configure(text=source + tip)
                self.viewer.show(images)

        done()


class TypeEditor:
    def __init__(self, workspace, index, side, parent=None):
        self.parent = parent
        self.index = index
        self.side = side
        self.ws = workspace
        self.original = row = workspace.rows()[index]
        self.card = c = face(row.card, side)
        self.tested = None
        self.next_task = None
        self.win = w = dialog(
            parent.win if parent else workspace.win,
            t("Edit text", "Text bearbeiten"),
            (1192, 836),
            (913, 654),
        )
        bar = section(w, bg=skin.NAVY)
        label(bar, _caption(row, side), 13, color=skin.INK, bold=True).pack(side="left")
        label(
            bar, t("THIS FACE ONLY", "NUR DIESE SEITE"), 9, color=MINT, bold=True
        ).pack(side="right")
        bottom = section(w, bottom=True)
        action(bottom, t("Cancel", "Abbrechen"), w.dismiss).pack(side="left")
        self.apply = action(bottom, t("Apply", "Übernehmen"), self.save, primary=True)
        self.apply.pack(side="right")
        action(
            bottom, t("Refresh preview", "Vorschau aktualisieren"), self.preview
        ).pack(side="right", padx=8)
        area = tk.Frame(w, bg=skin.PANEL, padx=14, pady=8)
        area.pack(side="left", fill="y", padx=9, pady=9)
        self.fields = {}
        for key, text, lines, initial in [
            ("printed_name", t("Name", "Name"), 1, c.get("printed_name") or c["name"]),
            ("printed_type_line", t("Type", "Typzeile"), 1, type_label(c)),
            (
                "printed_text" if "printed_text" in c else "oracle_text",
                t("Rules", "Regeltext"),
                6,
                c.get("printed_text", c.get("oracle_text", "")),
            ),
            (
                "flavor_text",
                t("Flavor text", "Flavortext"),
                3,
                c.get("flavor_text", ""),
            ),
        ]:
            label(area, text, 9, bold=True).pack(anchor="w", pady=(4, 1))
            field = tk.Text(
                area,
                height=lines,
                width=37,
                wrap="word",
                undo=True,
                bd=0,
                highlightthickness=1,
                padx=4,
                pady=3,
                highlightbackground=skin.EDGE,
                font=skin.body(16),
            )
            field.insert("1.0", initial or "")
            field.pack(fill="both" if lines > 1 else "x", expand=lines > 1)
            self.fields[key] = (field, initial or "")
        label(area, t("Rules box", "Regeltextfeld"), 10, bold=True).pack(
            anchor="w", pady=(10, 1)
        )
        self.tuning = {}
        grid = tk.Frame(area, bg=skin.PANEL)
        grid.pack(fill="x")
        for idx, (key, caption, inc) in enumerate(
            [
                ("size", t("Size (pt)", "Größe (pt)"), 0.25),
                ("leading", t("Leading (pt)", "Abstand (pt)"), 0.25),
                ("x", "X (mm)", 0.1),
                ("y", "Y (mm)", 0.1),
            ]
        ):
            label(grid, caption, 9).grid(row=idx // 2 * 2, column=idx % 2, sticky="w")
            v = tk.StringVar(value=str(c.get("_type_adjust", {}).get(key, 0)))
            self.tuning[key] = v
            low, high = ADJUST[key]

            def nudge(k=key, var=v):
                try:
                    val = float(var.get())
                    if k in ("size", "leading") and 0 < val < 3:
                        var.set("0" if val > 2 else "8.5")
                except ValueError:
                    pass

            ttk.Spinbox(
                grid,
                textvariable=v,
                from_=low,
                to=high,
                increment=inc,
                width=12,
                command=nudge,
            ).grid(
                row=idx // 2 * 2 + 1,
                column=idx % 2,
                sticky="ew",
                padx=(0, 8),
                pady=(0, 4),
            )
            grid.columnconfigure(idx % 2, weight=1)
        label(
            area,
            t(
                "0 = automatic. Positive X / Y moves right / down.",
                "0 = automatisch. Positives X / Y nach rechts / unten.",
            ),
            9,
            color=TEXT,
            wraplength=262,
        ).pack(anchor="w")
        action(
            area,
            t("Reset typography", "Schriftwerte zurücksetzen"),
            self.reset,
            compact=True,
        ).pack(anchor="w", pady=4)
        panel = tk.Frame(w, bg=PAPER)
        panel.pack(fill="both", expand=True, pady=9, padx=(0, 9))
        self.viewer = View(panel, split=True)
        w.bind("<Destroy>", self.release)
        self.preview()

    def reset(self):
        for v in self.tuning.values():
            v.set("0")
        self.preview()

    def candidate(self):
        update = {}
        for key, (field, initial) in self.fields.items():
            value = field.get("1.0", "end-1c")
            if value != initial:
                if key in ("printed_name", "printed_type_line") and (
                    not value.strip() or "\n" in value
                ):
                    raise ValueError(
                        t(
                            "Use one non-empty line for the name and type.",
                            "Name und Typ müssen jeweils in einer Zeile stehen.",
                        )
                    )
                update[key] = value
        changes = {
            k: float(v.get().strip().replace(",", ".")) for k, v in self.tuning.items()
        }
        return edit_face(self.original, self.side, updates=update, adjustment=changes)

    def release(self, event):
        if event.widget is self.win:
            if self.next_task:
                self.next_task.cancel()
                self.next_task = None
            self.tuning.clear()

    def preview(self, commit=False):
        try:
            row = self.candidate()
        except ValueError as exc:
            self.viewer.status(tr(str(exc)), True)
            return
        if self.next_task:
            self.next_task.cancel()
        self.tested = None
        self.viewer.status(t("Checking fit…", "Textfeld wird geprüft …"))
        future = self.next_task = self.ws.ui.app.pool.submit(
            compare_face, row, self.side, self.ws.ui.options()
        )

        def ready():
            if self.next_task is not future:
                return
            if not future.done():
                self.win.after(70, ready)
            elif future.exception():
                self.viewer.status(tr(str(future.exception())), True)
            else:
                self.tested = row
                self.viewer.show(future.result())
                if commit:
                    self.save(False)

        ready()

    def save(self, refresh=True):
        try:
            value = self.candidate()
        except ValueError as exc:
            self.viewer.status(tr(str(exc)), True)
            return
        if value != self.tested:
            if refresh:
                self.preview(True)
            return
        rows = list(self.ws.rows())
        if rows[self.index] != value:
            rows[self.index] = value
            self.ws.replace_rows(rows, self.index)
        self.win.dismiss()
        if self.parent:
            self.parent.load()


def layout_audit(workspace):
    """Review all renderable faces in order. Never require re-rendering an existing job."""
    ui = workspace.ui
    opt = ui.options()
    work = []
    skipped = 0
    for i, row in enumerate(workspace.rows()):
        if not row.card:
            skipped += 1
            continue
        for side in (0, 1) if opt.duplex and two_faces(row) else (row.side,):
            work.append((i, row, side, exported(workspace, i, side)))
    if not work:
        return workspace.need_selection()
    w = dialog(ui.win, t("Type check", "Schriftprüfung"), (927, 635))
    header = section(w, bg=skin.NAVY)
    label(
        header, t("Check type", "Schriftprüfung"), 14, bold=True, color=skin.INK
    ).pack(side="left")
    count = label(header, "", 10, bold=True, color=MINT)
    count.pack(side="right")
    controls = section(w, bottom=True)
    stop = action(controls, t("Stop", "Stopp"), lambda: halt())
    stop.pack(side="left")

    def inspect():
        if grid.selection():
            i, _, side, _ = work[int(grid.selection()[0])]
            w.dismiss()
            Proof(workspace, i, side)

    show = action(
        controls, t("Compare", "Vergleichen"), inspect, primary=True, state="disabled"
    )
    show.pack(side="right")
    status = label(
        w,
        t(
            "Checks the last render or creates a 450 ppi proof. Double-click to inspect a face.",
            "Prüft das letzte Druckbild oder erstellt eine 450-ppi-Vorschau. Doppelklick öffnet den Vergleich.",
        ),
        10,
        color=TEXT,
        wraplength=790,
    )
    status.pack(fill="x", padx=12, pady=8)
    panel = tk.Frame(w, bg=skin.PANEL)
    panel.pack(fill="both", expand=True, padx=12, pady=(0, 10))
    grid = table(
        panel,
        [
            ("card", t("Card", "Karte"), 291, True),
            ("lines", t("Lines", "Zeilen"), 76, False),
            ("result", t("Review", "Prüfergebnis"), 309, True),
        ],
        selectmode="browse",
    )
    grid.tag_configure("review", foreground=DANGER)
    grid.tag_configure("clear", foreground=TEAL)
    grid.bind("<Double-1>", lambda _: inspect())
    grid.bind(
        "<<TreeviewSelect>>",
        lambda _: show.configure(state="normal" if grid.selection() else "disabled"),
    )
    w.grid_view = grid
    future = None
    stopped = False
    alerts = 0

    def halt():
        nonlocal stopped
        stopped = True
        if future:
            future.cancel()
        stop.configure(text=t("Close", "Schließen"), command=w.dismiss)

    def advance(n=0):
        nonlocal future, alerts
        count.configure(
            text=t(
                f"{n} / {len(work)} faces    ·    {alerts} to check    ·    {skipped} skipped",
                f"{n} / {len(work)} Seiten    ·    {alerts} prüfen    ·    {skipped} übersprungen",
            )
        )
        if stopped or n >= len(work):
            halt()
            return
        i, row, side, existing = work[n]
        future = ui.app.pool.submit(
            compare_face, row, side, opt, existing, dpi=450, metrics_only=True
        )

        def done():
            nonlocal alerts
            if stopped:
                return
            if not future.done():
                w.after(60, done)
                return
            if future.exception():
                result = tr(str(future.exception()))
                warn = True
                lines = "–"
            else:
                report = future.result()
                warn = not report.clear and report.flags != ("empty",)
                result = report.summary()
                lines = f"{len(report.original.rows)} › {len(report.proof.rows)}"
            grid.insert(
                "",
                alerts if warn else "end",
                iid=str(n),
                values=(_caption(row, side), lines, result),
                tags=("review" if warn else "clear",),
            )
            alerts += int(warn)
            advance(n + 1)

        w.after(30, done)

    old = w.dismiss

    def close():
        halt()
        old()

    w.dismiss = close
    advance()
    return w
