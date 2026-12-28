"""Folder preview and per-copy edition selection for PhotoCraft."""

import io
import os
import queue
import re
import shutil
import subprocess
import tkinter as tk
from pathlib import Path
from threading import Event
from tkinter import filedialog, messagebox, ttk
from zipfile import ZipFile

from PIL import Image, ImageOps, ImageTk

from photocraft_batch import EXPORTED, Entry, Options, plan, run, scan, restore_choices, Stopped
from photocraft_catalog import face, fetch, resolve, search
from photocraft_sheets import cuts, slot

INK = "#142537"
TEAL = "#126f66"
PAPER = "#f4f6f5"


def button(parent, label, command, accent=False):
    return tk.Button(
        parent,
        text=label,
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
        text=value,
        anchor="w",
        fg=fg,
        font=("Segoe UI", size, "bold" if bold else "normal"),
        **kw,
    )


def small(entry):
    """Preview card faces, never PhotoCraft renders. PNGs with bleed show the trim box."""
    p = entry.path
    if entry.card:
        urls = face(entry.card, entry.side).get("image_uris", {})
        url = urls.get("normal") or urls.get("small") or urls.get("png")
        if not url:
            raise ValueError("Keine Vorschau dieser Ausgabe")
        source = io.BytesIO(fetch(url, "jpg", 30 * 86400))
    elif p.suffix.lower() == ".pcraft":
        with ZipFile(p) as z:
            source = io.BytesIO(z.read("thumb.png"))
    elif p.suffix.lower() == ".pdf":
        exe = shutil.which("pdftoppm")
        if not exe:
            raise ValueError("PDF öffnen für Vorschau")
        source = io.BytesIO(
            subprocess.check_output(
                [exe, "-png", "-singlefile", "-scale-to", "480", str(p)],
                timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        )
    else:
        source = p
    with Image.open(source) as im:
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

    def __init__(self, parent, index):
        self.parent, self.index = parent, index
        self.original = parent.paths[index]
        self.entry = parent.choices.get(index) or parent.entries.get(index) or Entry(self.original)
        w = self.win = tk.Toplevel(parent.win, bg=PAPER, padx=15, pady=12)
        w.title("Artwork wählen  /  " + self.original.name)
        w.transient(parent.win)
        w.grab_set()
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.token = 0
        self.side = self.entry.side
        self.page = 0
        self.cards = []
        top = tk.Frame(w, bg=PAPER)
        top.pack(fill="x")
        text(top, f"Platz {index % 9 + 1}     ", 12, True).pack(side="left")
        self.name = ttk.Entry(top, width=32)
        self.name.pack(side="left", ipady=4)
        self.name.bind("<Return>", lambda _: self.find())
        button(top, "Suchen", self.find, True).pack(side="left", padx=5)
        button(top, "Zurücksetzen", lambda: self.choose(None)).pack(side="right")
        if self.original.suffix.lower() != ".json":
            button(top, "Direkt", self.direct).pack(side="right", padx=4)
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
        button(bar, "‹  Zurück", lambda: self.display(self.page - 1)).pack(side="left")
        button(bar, "Weiter  ›", lambda: self.display(self.page + 1)).pack(side="right")
        self.count = text(bar, "", 10, True)
        self.count.pack(pady=5)
        match = EXPORTED.fullmatch(self.original.stem)
        name = self.entry.card["name"] if self.entry.card else match[4] if match else ""
        if not name and (numbered := re.fullmatch(r"\d+\s*[-–]\s*(.+)", self.original.stem)):
            name = numbered[1]
        self.name.insert(0, name)
        self.find()

    def close(self):
        self.token += 1
        self.win.destroy()
        self.parent.win.grab_set()

    def later(self, fn, done):
        token = self.token
        task = self.parent.app.pool.submit(lambda: fn() if token == self.token else None)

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
                    text=str(exc)[:155] + " · Kartennamen eingeben oder Auswahl erneut laden."
                )

        self.win.after(30, poll)

    def find(self):
        self.token += 1
        name = self.name.get().strip()
        lang = self.parent.lang
        if self.entry.card:
            lang = self.entry.card.get("lang", lang)
        self.status.configure(text="Drucke werden gesucht …")
        self.cards = []
        for b in self.buttons:
            b.configure(state="disabled", image="", text="")

        def read():
            if name:
                return search(name, lang), self.side
            return resolve("", self.original, lang)[:2]

        def found(pair):
            self.cards, self.side = pair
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
            text="Eine Ausgabe anklicken, um sie nur für diesen Platz zu übernehmen. Originaldatei setzt die Wahl zurück."
        )
        self.count.configure(
            text=f"{len(self.cards)} Ausgaben    ·    {page + 1} / {(len(self.cards) + 7) // 8}"
        )
        for i, b in enumerate(self.buttons):
            j = 8 * page + i
            b.configure(state="disabled", image="", text="", bg="#e7edec")
            if j >= len(self.cards):
                continue
            card = self.cards[j]
            title = code(card)
            b.configure(text=title + "\nLädt …")

            def ready(im, b=b, title=title, card=card):
                im.thumbnail((166, 218), Image.Resampling.LANCZOS)
                b.photo = ImageTk.PhotoImage(im)
                chosen = self.entry.card and self.entry.card.get("id") == card.get("id")
                b.configure(
                    image=b.photo, text=title, state="normal", bg="#a2dcd0" if chosen else "#dfe8e9"
                )
                b.bind(
                    "<Enter>",
                    lambda e: self.status.configure(
                        text=card["name"]
                        + "  ·  "
                        + card.get("set_name", "")
                        + "  ·  "
                        + card.get("artist", "")
                    ),
                )

            self.later(lambda card=card: small(Entry(self.original, card, self.side)), ready)

    def direct(self):
        try:
            self.parent.choices[self.index] = plan(self.original, Options(mode="ready"))
        except Exception as exc:
            self.status.configure(text=str(exc))
            return
        self.apply()

    def choose(self, j):
        if j is None:
            self.parent.choices.pop(self.index, None)
        else:
            c = self.cards[j]
            side = self.side if c.get("card_faces") else 0
            self.parent.choices[self.index] = Entry(
                self.original, c, side, None, "Auswahl in der A4-Vorschau"
            )
        self.apply()

    def apply(self):
        self.parent.entries.pop(self.index, None)
        self.parent.images.pop(self.index, None)
        self.close()
        self.parent.show(self.parent.page)


class BatchWindow:
    def __init__(self, app):
        self.app = app
        self.lang = app.lang.get()
        self.source = app.folder
        self.target = next(
            app.folder.parent.glob("03*Druckfertige PDFs"), app.folder / "Druckboegen"
        )
        self.page = 0
        self.token = 0
        self.busy = False
        self.job = None
        self.paths = []
        self.entries = {}
        self.choices = {}
        self.images = {}
        self.errors = {}
        self.controls = []
        win = self.win = tk.Toplevel(app.root, bg=INK)
        win.title("Proxyshop  /  Ordner & A4")
        win.transient(app.root)
        win.grab_set()
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.minsize(910, 670)
        left = tk.Frame(win, bg=PAPER, padx=18, pady=10)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(win, bg=INK, padx=14, pady=10)
        right.pack(side="right", fill="y")

        def row():
            r = tk.Frame(left, bg=PAPER)
            r.pack(fill="x", pady=3)
            return r

        def control(w):
            w.pack(side="left")
            self.controls.append((w, str(w.cget("state"))))
            return w

        def toggle(r, label, default, cmd=None):
            v = tk.BooleanVar(value=default)
            control(
                tk.Checkbutton(
                    r, text=label, variable=v, bg=PAPER, fg=INK, command=cmd, activebackground=PAPER
                )
            )
            return v

        text(row(), "Ordner & A4", 17, True).pack(side="left")
        r = row()
        control(button(r, "Kartenordner …", lambda: self.pick(True), True))
        self.recursive = toggle(r, "Unterordner", False, self.refresh)
        control(button(r, "Neu laden", self.refresh))
        self.input = text(row(), "", 9, fg=TEAL, width=55)
        self.input.pack(fill="x")
        r = row()
        self.mode = control(
            ttk.Combobox(
                r,
                state="readonly",
                width=31,
                values=[
                    "Automatik · Karten und Motive",
                    "Fertige Karten direkt platzieren",
                    "Karten neu rendern",
                ],
            )
        )
        self.mode.current(0)
        self.mode.bind("<<ComboboxSelected>>", lambda _: self.refresh(keep=True))
        self.layered = toggle(r, ".pcraft", True)
        text(
            row(),
            f"Hybrid-PDF · {app.dpi.get()} ppi   ·   {self.lang.upper()}   ·   {app.up.get()}",
            9,
        ).pack(side="left")
        r = row()
        text(r, "Zwischenraum", 10, True).pack(side="left")
        self.gap = control(
            tk.Scale(
                r,
                from_=0,
                to=4,
                resolution=0.1,
                orient="horizontal",
                showvalue=False,
                length=205,
                highlightthickness=0,
                bg=PAPER,
                troughcolor="#c5dbd9",
                command=lambda _: self.draw(),
            )
        )
        self.mm = text(r, "0,0 mm", 10, True, TEAL)
        self.mm.pack(side="left", padx=5)
        r = row()
        self.vinyl = toggle(r, "Vinyl · Cyan/Blau sanfter", True)
        self.split = toggle(r, "PDF je Bogen", False)
        r = row()
        control(button(r, "Zielordner …", lambda: self.pick(False)))
        control(button(r, "Auswahl laden …", self.restore))
        self.output = text(r, self.target.name, 9, width=21)
        self.output.pack(side="left", padx=6)
        self.table = ttk.Treeview(
            left, show="headings", columns=("name", "state"), height=7, selectmode="browse"
        )
        for key, title, width in [("name", "Datei", 212), ("state", "Status", 201)]:
            self.table.heading(key, text=title)
            self.table.column(key, width=width, minwidth=60)
        self.table.tag_configure("review", foreground="#9a3a1c")
        self.table.tag_configure("chosen", foreground=TEAL)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        holder = row()
        self.table.pack(in_=holder, side="left", expand=True, fill="both")
        scroll.pack(in_=holder, side="right", fill="y")
        self.table.bind("<Double-1>", self.open_selected)
        self.table.bind("<Return>", self.open_selected)
        self.table.bind("<<TreeviewSelect>>", self.select)
        self.detail = text(
            row(), "", 9, fg=TEAL, width=55, wraplength=412, height=2, justify="left"
        )
        self.detail.pack(fill="x")
        self.bar = ttk.Progressbar(row())
        self.bar.pack(fill="x")
        self.status = text(row(), "", 10, True, width=48)
        self.status.pack(fill="x")
        r = row()
        self.start_button = button(r, "Rendern & A4", self.start, True)
        self.start_button.pack(side="left")
        self.stop_button = button(r, "Stopp", self.stop)
        self.stop_button.pack(side="left", padx=4)
        self.pdf_button = button(r, "PDF öffnen", lambda: os.startfile(self.job.pdfs[0]))
        self.pdf_button.pack(side="left")
        self.folder_button = button(r, "Ergebnis", lambda: os.startfile(self.job.folder))
        self.folder_button.pack(side="left", padx=4)
        nav = tk.Frame(right, bg=INK)
        nav.pack(fill="x", pady=(0, 8))
        button(nav, "‹", lambda: self.show(self.page - 1)).pack(side="left")
        button(nav, "›", lambda: self.show(self.page + 1)).pack(side="right")
        self.page_label = text(nav, "", 11, True, "white")
        self.page_label.pack(pady=5)
        self.canvas = tk.Canvas(
            right, width=386, height=546, bg="white", highlightthickness=0, cursor="hand2"
        )
        self.canvas.pack()
        self.canvas.bind("<Button-1>", self.clicked)
        text(right, "Karte anklicken, um die Ausgabe zu wählen.", 10, True, "white").pack(
            pady=(6, 0)
        )
        text(right, "63 × 88 mm   ·   A4   ·   Drucken bei 100 %", 9, False, "#b2d8d6").pack()
        self.refresh()

    def options(self):
        a = self.app
        return Options(
            ("auto", "ready", "render")[self.mode.current()],
            self.recursive.get(),
            self.gap.get(),
            self.vinyl.get(),
            self.split.get(),
            a.dpi.get(),
            self.lang,
            a.upscale_mode(),
            self.layered.get(),
            a.templates,
            a.bleed.get(),
            keep_unmatched=True,
        )

    def pick(self, source):
        p = filedialog.askdirectory(
            parent=self.win, initialdir=self.source if source else self.target
        )
        if p:
            if source:
                self.source = Path(p)
                self.refresh()
            else:
                self.target = Path(p)
                self.output.configure(text=self.target.name)

    def restore(self):
        if not self.paths:
            messagebox.showinfo(
                "Auswahl laden", "Bitte zuerst den Kartenordner wählen.", parent=self.win
            )
            return
        path = filedialog.askopenfilename(
            parent=self.win,
            initialdir=self.target,
            title="Protokoll des bisherigen Auftrags auswählen",
            filetypes=[("Auftragsprotokoll", "*.txt")],
        )
        if not path:
            return
        self.token += 1
        self.cancel = Event()
        self.lock(True)
        self.status.configure(text="Editionen aus dem Protokoll laden …")
        task = self.app.pool.submit(restore_choices, path, self.paths, self.cancel)

        def poll():
            if not task.done():
                self.win.after(80, poll)
                return
            self.lock(False)
            try:
                entries, failed = task.result()
                if self.cancel.is_set():
                    raise Stopped()
                self.choices.update(entries)
                self.refresh(keep=True)
                for i, entry in entries.items():
                    self.table.set(str(i), "state", code(entry.card) if entry.card else "Original")
                    self.table.item(str(i), tags=("chosen",))
                self.status.configure(text=f"{len(entries)} Plätze geladen · {len(failed)} prüfen")
                self.detail.configure(
                    text="Prüfen · " + ", ".join(failed)
                    if failed
                    else "Bisherige Editionen geladen. Grüne Markierung zeigt die gewählten Plätze."
                )
            except Stopped:
                self.status.configure(text="Laden abgebrochen")
                self.show(self.page)
            except Exception as exc:
                self.status.configure(text="Auswahl konnte nicht geladen werden")
                messagebox.showerror("Protokoll", str(exc), parent=self.win)
                self.show(self.page)

        self.win.after(60, poll)

    def refresh(self, keep=False):
        if self.busy:
            return
        try:
            files = (
                scan(self.source, self.recursive.get(), rerender=self.mode.current() == 2)
                if self.source.is_dir()
                else []
            )
        except OSError as exc:
            messagebox.showerror("Ordner", str(exc), parent=self.win)
            return
        prev = {v.path: v for v in self.choices.values()}
        self.paths = files
        self.choices = {i: prev[p] for i, p in enumerate(files) if p in prev}
        self.job = None
        self.entries.clear()
        self.errors.clear()
        self.images.clear()
        self.table.delete(*self.table.get_children())
        self.input.configure(text=str(self.source)[-60:])
        for i, p in enumerate(files):
            self.table.insert(
                "", "end", iid=str(i), values=(str(p.relative_to(self.source)), "Bereit")
            )
        self.bar.configure(value=0, maximum=max(1, len(files)))
        self.status.configure(
            text=f"{len(files)} Dateien   ·   {(len(files) + 8) // 9} Bogen"
            if files
            else "Bitte einen Kartenordner auswählen."
        )
        self.detail.configure(
            text="Vorschau der Vorlagen vor dem Rendern. Doppelklick auf eine Datei öffnet die Editionsauswahl."
        )
        self.lock(False)
        self.show(min(self.page, max(0, (len(files) - 1) // 9)) if keep else 0)

    def lock(self, busy):
        self.busy = busy
        self.app.pending = busy
        for w, state in self.controls:
            w.configure(state="disabled" if busy else state)
        self.start_button.configure(state="disabled" if busy or not self.paths else "normal")
        self.stop_button.configure(state="normal" if busy else "disabled")
        self.folder_button.configure(state="normal" if self.job and not busy else "disabled")
        self.pdf_button.configure(
            state="normal" if self.job and self.job.pdfs and not busy else "disabled"
        )

    def close(self):
        if self.busy:
            self.stop()
            return
        self.token += 1
        self.win.destroy()

    def select(self, event):
        if self.table.selection():
            i = int(self.table.selection()[0])
            self.detail.configure(
                text=self.paths[i].name + "  ·  " + self.table.set(str(i), "state")
            )
            if i // 9 != self.page:
                self.show(i // 9)

    def open_selected(self, event):
        if self.table.selection():
            self.edit(int(self.table.selection()[0]))

    def clicked(self, event):
        for i, (x, y, w, h) in self.rectangles.items():
            if x <= event.x < x + w and y <= event.y < y + h:
                self.edit(i)
                break

    def edit(self, index):
        if not self.busy:
            Editions(self, index)

    def draw(self):
        canvas = self.canvas
        canvas.delete("all")
        self.photos = []
        self.rectangles = {}
        gap = self.gap.get()
        self.mm.configure(text=f"{gap:.1f} mm".replace(".", ","))
        k = 386 / 210
        count = min(9, len(self.paths) - self.page * 9)
        xs, ys = cuts(count, gap)
        for x in xs:
            for y in [4, 537]:
                canvas.create_line(x * k, y, x * k, y + 5, fill="#65727b")
        for y in ys:
            for x in [3, 378]:
                canvas.create_line(x, y * k, x + 5, y * k, fill="#65727b")
        for pos in range(count):
            i = self.page * 9 + pos
            x, y = slot(pos, gap)
            x, y, w, h = round(x * k), round(y * k), round(63 * k), round(88 * k)
            self.rectangles[i] = x, y, w, h
            if i in self.images:
                im = ImageTk.PhotoImage(self.images[i].resize((w, h), Image.Resampling.LANCZOS))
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
                    width=w - 9,
                    text=self.paths[i].stem[:32] + ("\nPrüfen" if i in self.errors else "\n…"),
                    fill=INK,
                    justify="center",
                )
            if i in self.errors:
                canvas.create_rectangle(
                    x + 1, y + 1, x + w - 1, y + h - 1, outline="#de6425", width=3
                )
            elif i in self.choices:
                canvas.create_rectangle(
                    x + 1, y + 1, x + w - 1, y + h - 1, outline="#44d7b6", width=2
                )

    def show(self, page):
        if page < 0 or page >= max(1, (len(self.paths) + 8) // 9):
            return
        self.page = page
        self.page_label.configure(
            text=f"Bogen  {page + 1}  /  {max(1, (len(self.paths) + 8) // 9)}"
        )
        self.draw()
        self.token += 1
        token = self.token
        opt = self.options()
        pending = [i for i in self.rectangles if i not in self.images]

        def step():
            if token != self.token or not pending or self.busy:
                return
            i = pending.pop(0)
            p = self.paths[i]
            selected = self.choices.get(i)

            def load():
                try:
                    entry = selected or plan(p, opt)
                except Exception as exc:
                    try:
                        return None, small(Entry(p)), exc
                    except Exception:
                        raise exc
                return entry, small(entry), None

            task = self.app.pool.submit(load)

            def poll():
                if token != self.token:
                    return
                if not task.done():
                    self.win.after(55, poll)
                    return
                try:
                    entry, im, error = task.result()
                    im.thumbnail((205, 285))
                    self.images[i] = im
                    if error:
                        raise error
                    self.entries[i] = entry
                    self.errors.pop(i, None)
                    desc = code(entry.card) if entry.card else entry.reason
                    tag = "chosen" if selected else ""
                except Exception as exc:
                    self.errors[i] = str(exc)
                    desc = "Prüfen · " + str(exc)
                    tag = "review"
                if not self.job or selected:
                    self.table.set(str(i), "state", desc)
                    self.table.item(str(i), tags=(tag,))
                self.draw()
                step()

            self.win.after(40, poll)

        step()

    def stop(self):
        if self.busy:
            self.cancel.set()
            self.status.configure(text="Stopp nach dem laufenden Schritt …")
            self.stop_button.configure(state="disabled")

    def start(self):
        if self.busy or not self.paths:
            return
        self.token += 1
        self.lock(True)
        self.job = None
        self.cancel = Event()
        self.bar.configure(value=0)
        events = queue.Queue()
        files = [self.choices.get(i) or self.entries.get(i) or p for i, p in enumerate(self.paths)]
        for i in range(len(files)):
            self.table.set(str(i), "state", "Wartet")
        self.status.configure(text="Auftrag wird vorbereitet …")
        task = self.app.pool.submit(
            run, files, self.target, self.options(), lambda *args: events.put(args), self.cancel
        )

        def poll():
            done = task.done()
            while not events.empty():
                i, msg = events.get()
                if i >= 0:
                    self.table.set(str(i), "state", msg)
                    self.table.see(str(i))
                    self.table.item(str(i), tags=("review" if msg.startswith("Prüfen ·") else "",))
                    self.bar.configure(
                        value=i
                        + int(
                            msg.startswith(
                                ("Bogen ", "Prüfen ·", "Text ·", "Raster ·", "Original ·")
                            )
                        )
                    )
                    msg = f"{i + 1} / {len(files)}   ·   " + msg
                if not self.cancel.is_set():
                    self.status.configure(text=msg[:53])
            if not done:
                self.win.after(100, poll)
                return
            try:
                self.job = job = task.result()
                prefix = "Gestoppt" if job.stopped else "Fertig"
                self.status.configure(
                    text=f"{prefix}   ·   {job.count} Karten   ·   {len(job.records) - job.count} prüfen   ·   {len(job.pdfs)} PDF"
                )
                self.detail.configure(text="Details stehen in Protokoll.txt im Ergebnisordner.")
            except Exception as exc:
                self.status.configure(text="Auftrag fehlgeschlagen")
                messagebox.showerror("A4-Ausgabe", str(exc), parent=self.win)
            self.lock(False)
            self.show(self.page)

        self.win.after(90, poll)
