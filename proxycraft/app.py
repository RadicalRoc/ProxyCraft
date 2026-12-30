"""ProxyCraft - trading card print studio powered by PhotoCraft."""

import argparse
import io
import json
import os
import queue
import re
import subprocess
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

from proxycraft import notices as messagebox
from proxycraft import theme as skin
from proxycraft.assets import UPSCALE_MODES
from proxycraft.catalog import (
    APP_DIR,
    DEFAULT_OUTPUT,
    VERSION,
    face,
    fetch,
    label,
    locate,
    resolve,
)
from proxycraft.catalog import printing as lookup
from proxycraft.engine import dimensions, render, validate
from proxycraft.fullart import candidate
from proxycraft.i18n import preferred, set_language, t, tr


def output_file(folder, card, dpi):
    prefix = " ".join(
        str(card.get(k, "")) for k in ("set", "collector_number", "lang", "name")
    )
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", prefix.strip())[:112].strip(". ")
    for i in range(1, 10000):
        suffix = "" if i == 1 else f" ({i})"
        path = Path(folder) / f"{stem} - {dpi}ppi{suffix}.png"
        if not any(path.with_suffix(s).exists() for s in (".png", ".pcraft", ".pdf")):
            return path
    raise ValueError(t("Check the output folder.", "Ausgabeordner prüfen."))


class Studio:
    def upscale_mode(self):
        return tuple(UPSCALE_MODES)[self.up.current()]

    def __init__(self, root, folder, template=None):
        self.root = root
        self.root.option_add("*tearOff", False)
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.messages = queue.Queue()
        self.pending = False
        self.cards = []
        self.generation = 0
        self.art = None
        self.template = template
        self.folder = Path(folder)
        self.templates = None
        self.online = tk.BooleanVar(value=True)
        self.sharpen = tk.BooleanVar(value=True)
        self.files = []
        self.art_side = 0
        self.query = ""
        self.widgets = []
        root.title(
            t(
                f"ProxyCraft  ·  Single card  {VERSION}",
                f"ProxyCraft  ·  Einzelkarte  {VERSION}",
            )
        )
        root.minsize(890, 660)
        root.geometry(f"1100x{min(795, root.winfo_screenheight() - 90)}")
        root.configure(bg=skin.PAPER)
        root.protocol("WM_DELETE_WINDOW", self.close)
        skin.apply(root)
        head = tk.Frame(root, bg=skin.NAVY, padx=17, pady=10)
        head.pack(fill="x")
        skin.brand(head)
        tk.Frame(root, bg=skin.LINE, height=1).pack(fill="x")
        right = tk.Frame(root, bg=skin.NAVY, padx=14, pady=15, width=315)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        tk.Frame(root, bg=skin.LINE, width=1).pack(side="right", fill="y")
        left = tk.Frame(root, bg=skin.PAPER, padx=15, pady=10)
        left.pack(side="left", expand=True, fill="both")
        self._sections = []

        def row():
            f = tk.Frame(left, bg=left["bg"])
            f.pack(fill="x", pady=4)
            return f

        def caption(parent, text, size=10, color=skin.INK, bold=False, **kw):
            return tk.Label(
                parent,
                bg=parent["bg"],
                text=text,
                fg=color,
                anchor="w",
                font=skin.typography(size, bold),
                **kw,
            )

        def button(parent, title, func, accent=False, *, role=None, symbol=None):
            b = skin.command(
                parent,
                title,
                func,
                role=role or ("Primary" if accent else ""),
                symbol=symbol,
            )
            self.widgets.append((b, "normal"))
            return b

        def combo(parent, values, width):
            w = ttk.Combobox(parent, state="readonly", values=values, width=width)
            if values:
                w.current(0)
            self.widgets.append((w, "readonly"))
            return w

        def field(parent, width):
            w = ttk.Entry(parent, width=width)
            self.widgets.append((w, "normal"))
            w.bind("<Return>", lambda _: self.find())
            return w

        caption(
            head,
            t(f"Single card   ·   {VERSION}", f"Einzelkarte   ·   {VERSION}"),
            12,
            skin.TEXT,
        ).pack(side="left")
        button(
            head, t("Print sheets", "Druckbögen"), self.batch, True, symbol="sheet"
        ).pack(side="right")
        button(
            head,
            t("Open JSON", "JSON öffnen"),
            self.open_json,
            symbol="file",
            role="Tool",
        ).pack(side="right", padx=9)

        def section(title, symbol):
            bar = row()
            self._sections.append(bar)
            tk.Label(
                bar, bg=bar["bg"], image=skin.icon(bar, symbol, skin.TEAL, 20)
            ).pack(side="left")
            caption(bar, title, 12, skin.INK, True).pack(side="left", padx=(6, 10))
            tk.Frame(bar, height=1, bg=skin.EDGE).pack(
                side="left", fill="x", expand=True
            )
            return bar

        section(t("Card or illustration", "Karte oder Artwork"), "art")
        r = row()
        self.name = field(r, 18)
        self.name.pack(side="left", fill="x", expand=True)
        self.lang = combo(r, ["en", "de"], 4)
        self.lang.pack(side="left", padx=7)
        button(r, t("Identify", "Erkennen"), self.find, True, symbol="search").pack(
            side="right"
        )
        r = row()
        button(r, t("Identify image…", "Bild erkennen …"), self.browse).pack(
            side="left"
        )
        self.art_text = caption(
            r, t("Use printing artwork", "Automatisch aus der Ausgabe"), 9, skin.TEXT
        )
        self.art_text.configure(width=1)
        self.art_text.pack(side="left", padx=9, fill="x", expand=True)
        skin.tooltip(self.art_text, lambda: self.art_text.cget("text"))
        button(r, t("Remove", "Entfernen"), self.clear_art).pack(side="right")
        button(r, t("Use as art…", "Als Motiv …"), lambda: self.browse(True)).pack(
            side="right", padx=4
        )
        r = row()
        caption(r, "Set").pack(side="left")
        self.code = field(r, 6)
        self.code.pack(side="left", padx=6)
        caption(r, t("No.", "Nr.")).pack(side="left")
        self.number = field(r, 8)
        self.number.pack(side="left", padx=6)
        button(r, t("Load printing", "Druck laden"), self.exact).pack(side="left")
        button(r, t("Edit text…", "Kartentext …"), self.edit, symbol="type").pack(
            side="right"
        )
        self.code.bind("<Return>", lambda _: self.exact())
        self.number.bind("<Return>", lambda _: self.exact())
        section(t("Printing and frame", "Druck und Rahmen"), "layout")
        r = row()
        self.options = combo(r, [], 34)
        self.options.pack(side="left", fill="x", expand=True)
        self.side = combo(r, [t("Front", "Vorderseite")], 12)
        self.side.pack(side="right", padx=(8, 0))
        self.options.bind("<<ComboboxSelected>>", lambda _: self.select())
        self.side.bind("<<ComboboxSelected>>", lambda _: self.preview())
        self.reason = caption(
            row(),
            t(
                "Enter a name or select an illustration.",
                "Name eingeben oder eine Illustration auswählen.",
            ),
            9,
            skin.TEXT,
        )
        self.reason.pack(fill="x")
        skin.tooltip(self.reason, lambda: self.reason.cget("text"))
        r = row()
        self.mode = combo(
            r,
            [
                t("Automatic", "Automatisch"),
                t("Original image", "Originalbild"),
                t("Custom PSD", "Eigene PSD"),
            ],
            14,
        )
        self.mode.pack(side="left")
        if template:
            self.mode.current(2)
        self.mode.bind("<<ComboboxSelected>>", lambda _: self.change_mode())
        button(r, t("Templates…", "Vorlagenordner …"), self.pick_templates).pack(
            side="left", padx=7
        )
        self.chosen = caption(r, "", 9, skin.TEXT)
        self.chosen.pack(side="left", fill="x", expand=True)
        r = section(t("Output", "Ausgabe"), "export")
        self.measure = caption(r, "", 10, skin.TEAL, True)
        self.measure.pack(side="right", padx=(4, 0))
        for title, variable in [
            (t("Sharpen", "Schärfen"), self.sharpen),
            (t("Art search", "Bildsuche"), self.online),
        ]:
            check = skin.switch(
                r,
                text=title,
                variable=variable,
            )
            check.pack(side="right", padx=3)
            self.widgets.append((check, "normal"))
        self.bleed = tk.BooleanVar(value=False)
        self.dpi = skin.Slider(left, 300, 2400, 50, lambda _: self.update_dpi())
        self.dpi.set(2400)
        self.dpi.pack(fill="x", pady=3)
        self.widgets.append((self.dpi, "normal"))
        self.update_dpi()
        r = row()
        self.up = combo(r, list(map(tr, UPSCALE_MODES.values())), 18)
        self.up.pack(side="left")
        self.layered = tk.BooleanVar(value=True)
        project = skin.switch(
            r,
            text=t(".pcraft file", ".pcraft-Projekt"),
            variable=self.layered,
        )
        project.pack(side="left", padx=7)
        self.widgets.append((project, "normal"))
        bleed = skin.switch(
            r,
            text=t("Bleed", "Mit Beschnitt"),
            variable=self.bleed,
            command=self.update_dpi,
        )
        bleed.pack(side="left")
        self.widgets.append((bleed, "normal"))
        r = row()
        button(r, t("Output folder…", "Zielordner …"), self.browse_output).pack(
            side="left"
        )
        self.destination = caption(r, self.folder.name, 9, skin.TEXT)
        self.destination.configure(width=1)
        self.destination.pack(side="left", expand=True, fill="x", padx=8)
        skin.tooltip(self.destination, lambda: str(self.folder))
        button(
            r, t("Export", "Exportieren"), self.export, role="Export", symbol="export"
        ).pack(side="right")
        self.bar = ttk.Progressbar(left, mode="indeterminate", length=200)
        self.bar.pack(fill="x", pady=(7, 4))
        self.status = caption(
            left, t("Ready", "Bereit"), 9, skin.TEXT, wraplength=485, justify="left"
        )
        self.status.pack(fill="x")
        preview = tk.Frame(right, bg=right["bg"])
        preview.pack(fill="x")
        tk.Label(
            preview, image=skin.icon(preview, "eye", skin.TEAL, 18), bg=right["bg"]
        ).pack(side="left", padx=(0, 7))
        self.title = caption(
            preview, t("PRINT PREVIEW", "DRUCKVORSCHAU"), 10, skin.MINT, True
        )
        self.title.pack(side="left", fill="x", expand=True)
        self.image = tk.Label(
            right,
            text=t("Your preview", "Deine Kartenvorschau"),
            bg=right["bg"],
            fg=skin.TEXT,
        )
        r = tk.Frame(right, bg=right["bg"])
        r.pack(fill="x", side="bottom")
        button(r, t("Folder", "Ordner"), self.open_folder).pack(side="left")
        self.pdf_action = button(
            r, t("Open PDF", "PDF öffnen"), self.open_pdf, role="Highlight"
        )
        self.pdf_action.pack(side="left", padx=5)
        self.project_action = button(r, t("Project", "Projekt"), self.open_project)
        self.project_action.pack(side="right")
        self.output_actions()
        self.notice = caption(right, "", 9, skin.TEXT, wraplength=275, justify="left")
        self.notice.pack(side="bottom", fill="x", pady=8)
        self.description = caption(
            right, "", 12, skin.INK, True, wraplength=275, justify="left"
        )
        self.description.pack(side="bottom", fill="x")
        self.image.pack(expand=True, fill="both", pady=9)
        self.preview_source = None
        self.image.bind("<Configure>", self.preview_size)

        def responsive(event):
            if event.widget is not root or event.width < 50:
                return
            side = max(304, min(400, int(event.width * 0.32)))
            right.configure(width=side)
            self.notice.configure(wraplength=side - 36)
            self.description.configure(wraplength=side - 36)
            spacing = max(0, min(21, (event.height - 660) // 6))
            for bar in self._sections:
                bar.pack_configure(pady=(spacing + 4, 4))

        root.bind("<Configure>", responsive, add="+")
        self.name.focus_set()
        self.demo()

    def output_actions(self):
        for action, suffix in (
            (self.pdf_action, ".pdf"),
            (self.project_action, ".pcraft"),
        ):
            ready = any(p.suffix.lower() == suffix and p.is_file() for p in self.files)
            action.configure(state="normal" if ready else "disabled")

    def batch(self):
        from proxycraft.batch_ui import BatchWindow

        if hasattr(self, "workspace") and self.workspace.win.winfo_exists():
            self.root.withdraw()
            w = self.workspace
            changed = w.lang != self.lang.get()
            settings_changed = (
                w.up.current() != self.up.current() or w.dpi.get() != self.dpi.get()
            )
            w.lang = self.lang.get()
            w.up.current(self.up.current())
            w.dpi.set(self.dpi.get())
            if settings_changed:
                w.tools.tweak()
            elif changed:
                w.tools.preference()
            w.win.deiconify()
            w.win.grab_set()
            if changed:
                w.refresh(keep=True)
        else:
            self.workspace = BatchWindow(self)

    def demo(self):
        card = json.loads((APP_DIR / "assets/demo.json").read_text("utf8"))
        self.demo_card = dict(card)
        self.populate(
            (
                [card],
                0,
                t(
                    "Demo · Enter a name or select a picture to get started.",
                    "Demo · zum Start einen Namen eingeben oder ein Bild wählen.",
                ),
            )
        )

    def close(self):
        if self.pending:
            self.root.bell()
            return
        # An editor opened from the sheets is a secondary view. Closing the
        # editor must not discard the user's current print queue.
        workspace = getattr(self, "workspace", None)
        if (
            workspace
            and workspace.startup
            and workspace.win.winfo_exists()
            and workspace.win.state() == "withdrawn"
        ):
            self.batch()
            return
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def run(self, func, callback, message):
        if self.pending:
            return
        self.pending = True
        for widget, _ in self.widgets:
            widget.configure(state="disabled")
        self.status.configure(text=message)
        self.bar.start(14)
        task = self.pool.submit(func)

        def poll():
            while not self.messages.empty():
                self.status.configure(text=tr(self.messages.get()))
            if not task.done():
                self.root.after(120, poll)
                return
            self.bar.stop()
            self.pending = False
            for widget, state in self.widgets:
                widget.configure(state=state)
            self.output_actions()
            try:
                self.status.configure(text=t("Ready", "Bereit"))
                callback(task.result())
            except Exception as exc:
                self.status.configure(text=t("Operation stopped", "Vorgang angehalten"))
                messagebox.showerror("ProxyCraft", tr(str(exc)), parent=self.root)

        self.root.after(120, poll)

    def update_dpi(self):
        d = self.dpi.get()
        width, height = dimensions(d, self.bleed.get())
        self.measure.configure(text=f"{d} ppi  ·  {width} × {height} px")

    def browse(self, as_art=False):
        f = filedialog.askopenfilename(
            filetypes=[("Illustration", "*.jpg *.jpeg *.png *.tif *.tiff *.webp")]
        )
        if f:
            self.art = Path(f)
            self.art_text.configure(text=self.art.name[:24])
            if as_art and self.cards:
                self.art_side = self.side.current()
                self.status.configure(
                    text=t(
                        "Custom illustration for this face.",
                        "Eigenes Motiv für die ausgewählte Seite.",
                    )
                )
            else:
                self.name.delete(0, "end")
                self.find()

    def clear_art(self):
        self.art = None
        self.art_text.configure(
            text=t("Use printing artwork", "Automatisch aus der Ausgabe")
        )

    def find(self):
        name = self.name.get().strip()
        lang = self.lang.get()
        art = self.art
        if not name and not art:
            self.status.configure(
                text=t(
                    "Enter a name or select an illustration.",
                    "Bitte einen Namen eingeben oder ein Artwork wählen.",
                )
            )
            return
        self.cards = []
        self.options.configure(values=[])
        self.options.set("")
        self.run(
            lambda: resolve(name, art, lang),
            self.populate,
            t(
                "Comparing artwork and available printings…",
                "Vergleiche Artwork und verfügbare Drucke …",
            ),
        )

    def exact(self):
        args = self.code.get(), self.number.get(), self.lang.get()
        self.cards = []
        self.options.configure(values=[])
        self.options.set("")
        self.run(
            lambda: (
                [lookup(*args)],
                0,
                t(
                    "Set and collector number supplied",
                    "Set und Sammlernummer vorgegeben",
                ),
            ),
            self.populate,
            t("Loading printing…", "Lade Druck …"),
        )

    def open_json(self):
        f = filedialog.askopenfilename(
            filetypes=[(t("Card data", "Kartendaten"), "*.json")]
        )
        if f:

            def read():
                card = json.loads(Path(f).read_text("utf-8-sig"))
                validate(card)
                return [card], 0, t("Local card data", "Lokale Kartendaten")

            self.run(read, self.populate, t("Loading JSON…", "Lade JSON …"))

    def populate(self, result):
        self.query = self.name.get().strip()
        self.cards, side, note = result
        self.reason.configure(text=tr(note))
        self.options.configure(
            values=[
                label(c) if c.get("set") and c.get("collector_number") else c["name"]
                for c in self.cards
            ]
        )
        self.options.current(0)
        self.art_side = side
        self.select(side)

    def select(self, side=0):
        if not self.cards:
            return
        c = self.cards[self.options.current()]
        dual = bool(c.get("card_faces") and c["card_faces"][0].get("image_uris"))
        self.side.configure(
            values=[t("Front", "Vorderseite"), t("Back", "Rückseite")]
            if dual
            else [t("Front", "Vorderseite")]
        )
        self.side.current(c.get("_token_side", side) if dual else 0)
        self.preview()

    def current(self):
        return face(self.cards[self.options.current()], self.side.current())

    def layout(self):
        if self.mode.current() == 1:
            return None
        if self.mode.current() == 2:
            return self.template
        return locate(self.current(), self.templates)

    def change_mode(self):
        if self.mode.current() == 2:
            name = filedialog.askopenfilename(
                filetypes=[
                    (
                        t("Compatible PSD template", "Kompatible Proxyshop-Vorlage"),
                        "*.psd",
                    )
                ]
            )
            if name:
                self.template = Path(name)
            else:
                self.mode.current(0)
        self.preview()

    def pick_templates(self):
        folder = filedialog.askdirectory()
        if folder:
            self.templates = Path(folder)
            self.mode.current(0)
            self.preview()

    def preview(self):
        if not self.cards:
            return
        self.generation += 1
        gen = self.generation
        c = self.current()
        try:
            path = self.layout()
        except Exception as exc:
            self.status.configure(text=tr(str(exc)))
            return
        live = self.mode.current() == 0 and candidate(c)
        self.chosen.configure(
            text=path.name
            if path
            else t("Full art · Check type", "Full Art · Text prüfen")
            if live
            else t("Original image", "Originalbild")
            if self.mode.current() == 1
            else t("Check typesetting", "Neusatz prüfen")
        )
        self.title.configure(
            text=t("REFERENCE   /   ", "REFERENZ   /   ") + c.get("set", "Demo").upper()
        )
        self.description.configure(text=c.get("printed_name", c["name"]))
        self.notice.configure(
            text=(
                t(
                    "PSD with live text. The preview shows the selected printing.",
                    "PSD mit echten Textebenen. Die Vorschau zeigt die gewählte Ausgabe.",
                )
                if path
                else t(
                    "During export, matching white text is typeset again when the layout can be verified. Edit it in the .pcraft project.",
                    "Weiße Schrift wird beim Export geprüft und bei sicherem Treffer neu gesetzt. Bearbeitung im .pcraft-Projekt.",
                )
                if live
                else t(
                    "Original frame with raster text. Custom illustrations require a recognized opening in the frame.",
                    "Originalrahmen mit gerasterter Schrift. Eigene Illustration nur bei erkanntem Bildfenster.",
                )
                if self.mode.current() == 1
                else t(
                    "Checking this frame. Export needs a supported layout for live text.",
                    "Sonderrahmen wird geprüft. Kein Export als fertiges Kartenbild bei fehlendem Neusatz.",
                )
            )
        )
        self.preview_source = None
        self.image.configure(
            image="", text=t("Loading preview…", "Vorschau wird geladen …")
        )
        url = c.get("image_uris", {}).get("normal")
        demo = (
            c == getattr(self, "demo_card", None)
            and not self.art
            and self.mode.current() == 0
        )
        if demo:
            self.title.configure(text=t("SAMPLE PRINT", "BEISPIELDRUCK"))
            self.notice.configure(
                text=t(
                    "Sample in a standard frame. Export uses your local rendering setup.",
                    "Beispiel mit Standardrahmen. Der Export verwendet deine lokalen Vorlagen.",
                )
            )
        fallback = self.art or APP_DIR / (
            "assets/cloud-preview.png" if demo else "assets/cloud-navigator.png"
        )

        def read():
            source = io.BytesIO(fetch(url, "jpg", 30 * 86400)) if url else fallback
            with Image.open(source) as im:
                im.thumbnail((440, 615))
                return im.copy()

        task = self.pool.submit(read)

        def poll():
            if gen != self.generation:
                return
            if not task.done():
                self.root.after(120, poll)
                return
            try:
                self.show(task.result())
            except Exception:
                self.image.configure(
                    text=t("Preview unavailable", "Keine Vorschau verfügbar"), image=""
                )

        self.root.after(90, poll)

    def show(self, im):
        self.preview_source = im.copy()
        self.preview_size()

    def preview_size(self, event=None):
        if self.preview_source is None:
            return
        im = self.preview_source.copy()
        width, height = self.image.winfo_width(), self.image.winfo_height()
        if width > 10 and height > 10:
            im.thumbnail((width - 6, height - 6), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(im, master=self.root)
        self.image.configure(image=self.photo, text="")

    def edit(self):
        if not self.cards:
            return
        if not self.layout():
            if self.mode.current() == 0:
                messagebox.showinfo(
                    t("Special layout", "Sonderlayout"),
                    t(
                        "The .pcraft export aligns type to the printing. Edit recognized lines in PhotoCraft afterward.",
                        "Beim Export mit .pcraft wird die Schrift am Druckbild ausgerichtet. Erkannte Zeilen kannst du danach in PhotoCraft bearbeiten.",
                    ),
                    parent=self.root,
                )
                return
            messagebox.showinfo(
                t("Original image", "Originalbild"),
                t(
                    "The original image contains raster text.",
                    "Im Originalbild ist die Schrift gerastert.",
                ),
                parent=self.root,
            )
            return
        dialog = tk.Toplevel(self.root)
        dialog.title(t("Edit card text", "Kartentext bearbeiten"))
        c = self.current()
        editor = tk.Text(
            dialog, width=68, height=19, wrap="word", padx=12, pady=12, undo=True
        )
        fields = (
            "name",
            "mana_cost",
            "type_line",
            "oracle_text",
            "flavor_text",
            "power",
            "toughness",
            "printed_name",
            "printed_type_line",
            "printed_text",
            "loyalty",
        )
        editor.insert(
            "1.0",
            json.dumps(
                {k: c[k] for k in fields if k in c}, ensure_ascii=False, indent=2
            ),
        )
        editor.pack(fill="both", expand=True)

        def save():
            try:
                values = json.loads(editor.get("1.0", "end"))
                if not isinstance(values, dict) or not set(values).issubset(fields):
                    raise ValueError(
                        t("Only edit text fields.", "Nur Textfelder bearbeiten.")
                    )
                edited = {**{k: v for k, v in c.items() if k not in fields}, **values}
                validate(edited)
                if any(
                    c.get(k) != edited.get(k)
                    for k in ("oracle_text", "printed_text", "flavor_text")
                ):
                    values["_custom_text"] = True
                target = self.cards[self.options.current()]
                if "_side" in c:
                    target = target["card_faces"][c["_side"]]
                for key in fields:
                    target.pop(key, None)
                target.update(values)
                dialog.destroy()
                self.preview()
            except Exception as e:
                messagebox.showerror(t("Input", "Eingabe"), tr(str(e)), parent=dialog)

        skin.command(dialog, t("Apply", "Übernehmen"), save, role="Primary").pack(
            pady=8
        )
        dialog.transient(self.root)
        dialog.grab_set()

    def browse_output(self):
        path = filedialog.askdirectory()
        if path:
            self.folder = Path(path)
            self.destination.configure(text=self.folder.name)

    def open_folder(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        os.startfile(str(self.folder))

    def open_pdf(self):
        pdf = next((p for p in self.files if p.suffix.lower() == ".pdf"), None)
        if pdf and pdf.is_file():
            os.startfile(str(pdf))
        else:
            self.status.configure(
                text=t(
                    "Export a card PDF first.", "Zuerst eine Karte als PDF exportieren."
                )
            )

    def open_project(self):
        project = next((p for p in self.files if p.suffix.lower() == ".pcraft"), None)
        if project and project.is_file():
            from proxycraft.engine import CLI

            subprocess.Popen([str(Path(CLI).with_name("photocraft.exe")), str(project)])
        else:
            self.status.configure(
                text=t(
                    "Export a card with a PhotoCraft project first.",
                    "Zuerst eine Karte mit PhotoCraft-Projekt exportieren.",
                )
            )

    def export(self):
        if not self.cards or self.name.get().strip() != self.query:
            self.find()
            return
        try:
            card = self.cards[self.options.current()]
            c = self.current()
            dpi = self.dpi.get()
            path = self.layout()
            output = output_file(self.folder, c, dpi)
            art = self.art if self.side.current() == self.art_side else None
            if not c.get("image_uris") and not art and c["name"] == "Cloud Navigator":
                art = APP_DIR / "assets/cloud-navigator.png"
            if art:
                with Image.open(art) as im:
                    ratio = im.width / im.height
                if (
                    0.69 < ratio < 0.75
                    and c.get("image_uris")
                    and messagebox.askyesno(
                        t("Whole card image?", "Ganzes Kartenbild?"),
                        t(
                            "The image has card proportions. Use it for identification and keep the selected printing’s illustration?",
                            "Das Bild hat Kartenformat. Nur zur Erkennung verwenden und das Artwork der Ausgabe einsetzen?",
                        ),
                        parent=self.root,
                    )
                ):
                    art = None
            if path is None:
                if art and (c.get("border_color") == "borderless" or c.get("full_art")):
                    if not messagebox.askyesno(
                        t("Original frame", "Originalrahmen"),
                        t(
                            "The artwork reaches the edge and cannot be replaced separately. Continue with the selected printing’s artwork?",
                            "Das Motiv reicht bis zum Kartenrand. Die Illustration lässt sich hier nicht getrennt ersetzen. Mit dem Motiv der gewählten Edition fortfahren?",
                        ),
                        parent=self.root,
                    ):
                        return
                    art = None
                card = dict(card, _reference=True, _raster=self.mode.current() == 1)
            args = (
                card,
                path,
                art,
                output,
                self.layered.get(),
                self.messages.put,
                dpi,
                self.upscale_mode(),
                self.side.current(),
            )
            bleed = self.bleed.get()
            online, sharpen = self.online.get(), self.sharpen.get()

            def produce():
                messages = []

                def report(message):
                    if "Textebenen" in message or "gerastert" in message:
                        messages.append(tr(message))
                    self.messages.put(message)

                return render(
                    *args[:5],
                    report,
                    *args[6:],
                    bleed=bleed,
                    online=online,
                    sharpen=sharpen,
                ), messages

            self.run(
                produce, self.done, t("Preparing export…", "Export wird vorbereitet …")
            )
        except Exception as e:
            messagebox.showerror("Export", tr(str(e)), parent=self.root)

    def done(self, result):
        paths, messages = result
        self.generation += 1
        self.files = paths
        self.output_actions()
        self.status.configure(
            text=t("Saved   ·   ", "Gespeichert   ·   ") + paths[0].name
        )
        self.title.configure(text="EXPORT   /   PNG + PDF")
        with Image.open(paths[0]) as im:
            self.notice.configure(
                text=f"{im.width} × {im.height} px   ·   {round(im.info['dpi'][0])} ppi"
                + ("\n" + messages[-1].rstrip(" …") if messages else "")
            )
            im.thumbnail((440, 615))
            self.show(im)


def desktop():
    from proxycraft.catalog import ROOT

    try:
        from tkinterdnd2 import TkinterDnD
    except ImportError:
        TkinterDnD = None
    skin.load_fonts()
    root = tk.Tk()
    if TkinterDnD:
        try:
            root.TkdndVersion = TkinterDnD._require(root)
        except (RuntimeError, tk.TclError):
            pass
    if os.name == "nt":
        try:
            root.iconbitmap(default=str(ROOT / "assets/ProxyCraft.ico"))
        except tk.TclError:
            pass
    root.icon_image = ImageTk.PhotoImage(
        Image.open(ROOT / "assets/ProxyCraft.png").resize((64, 64))
    )
    root.iconphoto(True, root.icon_image)
    return root


def gui(
    template,
    folder,
    source=None,
    selection=None,
    render_all=True,
    dpi=2400,
    online=True,
    sharpen=True,
    deck=None,
    project=None,
):
    from proxycraft.batch_ui import BatchWindow

    if os.name == "nt":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "RadicalRoc.ProxyCraft"
        )
    previous = None
    while True:
        root = desktop()
        app = Studio(root, folder, template)
        app.autosave = True
        app.online.set(online)
        app.sharpen.set(sharpen)
        app.dpi.set(dpi)
        app.update_dpi()
        if template is None:
            app.workspace = ui = BatchWindow(
                app,
                startup=True,
                source=None if previous else source,
                selection=None if previous else selection,
                render_all=render_all,
            )
            if previous:
                state, ui.tools.file, ui.target, dirty, ui.tools.history = previous
                ui.tools.apply(state, clean=not dirty)
            elif project:
                root.after_idle(lambda: ui.tools.open_project(project))
            elif deck:
                root.after_idle(lambda: ui.deck(deck))
            elif not source and ui.tools.recovery.exists():
                ui.status.configure(
                    text=t(
                        "Project › Recover last session",
                        "Projekt › Letzte Sitzung wiederherstellen",
                    )
                )
            from proxycraft.update_ui import automatic

            root.after(3500, lambda: automatic(ui.tools))
        root.mainloop()
        if not hasattr(app, "restart"):
            break
        previous = app.restart
        if not ui.tools.close():
            del app.restart
            root.mainloop()
            break
        ui.token += 1
        ui.generation += 1
        app.pool.shutdown(wait=True, cancel_futures=True)
        for timer in root.tk.splitlist(root.tk.call("after", "info")):
            # Callbacks can belong to a child widget. Leave command cleanup
            # to that widget when the interpreter is torn down.
            root.tk.call("after", "cancel", timer)
        root.destroy()
        # Release the previous Tcl interpreter before launching worker threads
        # for the new language.
        import gc

        del ui, app, root
        gc.collect()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "project_file", type=Path, nargs="?", help="Open a .proxycraft project"
    )
    parser.add_argument("--project", type=Path, help="Open a .proxycraft project")
    parser.add_argument(
        "--language",
        choices=("de", "en"),
        default=preferred(),
        help="Interface language",
    )
    parser.add_argument("--version", action="version", version=f"ProxyCraft {VERSION}")
    parser.add_argument(
        "--diagnostics", type=Path, help="Run offline checks and write a new JSON file"
    )
    parser.add_argument(
        "--deck", help="Public Moxfield or Archidekt URL or plain text decklist path"
    )
    parser.add_argument("--template", type=Path)
    parser.add_argument("--folder", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--source", type=Path, help="Card folder to load in the A4 workspace"
    )
    parser.add_argument(
        "--render-all",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Re-render all cards in the A4 workspace",
    )
    parser.add_argument(
        "--selection", type=Path, help="Job report for restoring printings"
    )
    parser.add_argument("--card", type=Path)
    parser.add_argument("--name")
    parser.add_argument("--art", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--dpi", type=int, default=2400)
    parser.add_argument("--upscale", choices=tuple(UPSCALE_MODES), default="auto")
    parser.add_argument(
        "--no-art-search",
        "--no-mtgpics",
        action="store_true",
        help="Disable additional online artwork sources",
    )
    parser.add_argument(
        "--no-sharpen", action="store_true", help="Disable illustration sharpening"
    )
    parser.add_argument("--back", action="store_true")
    parser.add_argument("--png-only", action="store_true")
    args = parser.parse_args()
    set_language(args.language)
    if args.diagnostics:
        from proxycraft.diagnostics import check

        check(args.diagnostics)
        return
    project = args.project or args.project_file
    if project and (
        project.suffix.lower() != ".proxycraft"
        or (args.project and args.project_file)
        or any(
            (
                args.template,
                args.source,
                args.selection,
                args.name,
                args.deck,
                args.card,
                args.art,
                args.out,
            )
        )
    ):
        parser.error(
            t("Choose one .proxycraft project.", "Eine .proxycraft-Datei angeben.")
        )
    if args.deck:
        from proxycraft.decks import deck_endpoint, read_file

        if any(
            (args.template, args.selection, args.card, args.name, args.art, args.out)
        ):
            parser.error(
                t(
                    "--deck opens the sheet editor and requires a separate selection.",
                    "--deck öffnet die Druckbögen und benötigt eine eigene Auswahl.",
                )
            )
        try:
            if "://" in args.deck or re.match(
                r"^(?:www\.)?(?:moxfield|archidekt)\.com/", args.deck, re.I
            ):
                deck_endpoint(args.deck)
            else:
                args.deck = read_file(args.deck)
        except (ValueError, OSError) as exc:
            parser.error(tr(str(exc)))
    if not any((args.card, args.name, args.art, args.out)):
        gui(
            args.template,
            args.folder,
            args.source,
            args.selection,
            args.render_all,
            args.dpi,
            not args.no_art_search,
            not args.no_sharpen,
            deck=args.deck,
            **({"project": project} if project else {}),
        )
        return
    if not args.out:
        parser.error(t("--out is required", "--out fehlt"))
    try:
        side = 0
        if args.card:
            card = json.loads(args.card.read_text("utf-8-sig"))
        else:
            cards, side, note = resolve(args.name or "", args.art)
            card = cards[0]
            print(tr(note), label(card))
        render(
            card,
            args.template,
            args.art,
            args.out,
            not args.png_only,
            lambda message: print(tr(message)),
            args.dpi,
            args.upscale,
            1 if args.back else side,
            pdf=not args.png_only,
            online=not args.no_art_search,
            sharpen=not args.no_sharpen,
        )
    except Exception as exc:
        parser.exit(1, tr(str(exc)) + "\n")


if __name__ == "__main__":
    main()
