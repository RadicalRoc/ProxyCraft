"""Deck input and selection for the A4 workspace."""

import queue
import tkinter as tk
from threading import Event
from tkinter import filedialog, ttk

from proxycraft.catalog import face, standard_frame, template_spec
from proxycraft.decks import read_deck, read_file, resolve_deck
from proxycraft.i18n import t,tr
from proxycraft.project import canonical_link


class DeckImport:
    def __init__(self, parent, initial="", *, updating=False):
        from proxycraft.batch_ui import INK, PAPER, TEAL, button, text

        self.parent = parent
        self.updating = updating
        self.cancel = Event()
        self.rows = []
        self.checked = set()
        self.special = set()
        self.win = w = tk.Toplevel(parent.win, bg=PAPER, padx=18, pady=14)
        w.title("ProxyCraft   /   Deckliste")
        w.transient(parent.win)
        w.minsize(630, 485)
        w.geometry(f"735x{min(660, w.winfo_screenheight() - 115)}")
        w.grab_set()
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda _: self.close())

        top = tk.Frame(w, bg=PAPER)
        top.pack(fill="x")
        text(top, "Deckliste", 16, True).pack(side="left")
        self.file = button(top, "Textdatei öffnen …", self.open_file)
        self.file.pack(side="right")
        footer = tk.Frame(w, bg=PAPER)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        button(footer, "Abbrechen", self.close).pack(side="left")
        self.action = button(footer, "Karten suchen", self.search, True)
        self.action.pack(side="right")
        self.back = button(footer, "‹ Eingabe", self.edit)
        self.append = tk.BooleanVar(value=bool(parent.paths) and not updating)
        if parent.paths and not updating:
            previous = "1 Karte" if len(parent.paths) == 1 else f"{len(parent.paths)} Karten"
            tk.Checkbutton(
                footer, variable=self.append, bg=PAPER, fg=INK, text=f"An {previous} anhängen"
            ).pack(side="left", padx=8)
        self.status = text(w, "", 10, True, TEAL, wraplength=585, justify="left")
        self.status.pack(side="bottom", fill="x", pady=(9, 0))
        self.bar = ttk.Progressbar(w)
        self.bar.pack(side="bottom", fill="x", pady=(8, 0))

        self.form = form = tk.Frame(w, bg=PAPER)
        text(
            form, "Archidekt- oder Moxfield-Link einfügen oder Karten zeilenweise eingeben.", 10
        ).pack(anchor="w", pady=(12, 4))
        text(
            form,
            "Beispiel   2 Sol Ring (CMM) 410     ·     1 Island     ·     1x Lightning Bolt",
            9,
            fg=TEAL,
        ).pack(anchor="w", pady=(0, 7))
        self.remember=tk.BooleanVar(value=bool(updating and initial))
        tk.Checkbutton(form, bg=PAPER,fg=INK,anchor="w",variable=self.remember,
            text=t("Remember public link in this project for updates",
                   "Öffentlichen Link für Updates im Projekt speichern")).pack(side="bottom",fill="x")
        choices = tk.Frame(form, bg=PAPER)
        choices.pack(side="bottom", fill="x", pady=(7, 0))
        self.side = tk.BooleanVar(value=False)
        self.tokens = tk.BooleanVar(value=False)
        self.language = ttk.Combobox(choices, values=("en", "de"), width=4, state="readonly")
        self.language.set(parent.lang)
        self.language.pack(side="right")
        text(choices, "Textliste  ", 9, True).pack(side="right")
        for label, variable in (
            ("Sideboard einbeziehen", self.side),
            ("Tokens einbeziehen", self.tokens),
        ):
            tk.Checkbutton(
                choices, variable=variable, text=label, bg=PAPER, fg=INK, anchor="w"
            ).pack(side="left", padx=(0, 14))
        self.input = tk.Text(
            form,
            height=8,
            width=35,
            font=("Consolas", 11),
            undo=True,
            fg=INK,
            wrap="word",
            padx=10,
            pady=10,
            relief="flat",
        )
        scroll = ttk.Scrollbar(form, command=self.input.yview)
        scroll.pack(side="right", fill="y")
        self.input.configure(yscrollcommand=scroll.set)
        self.input.pack(expand=True, fill="both")
        self.input.bind("<Control-Return>", lambda _: self.search())
        self.input.insert("1.0", initial)

        self.preview = preview = tk.Frame(w, bg=PAPER)
        tools = tk.Frame(preview, bg=PAPER)
        tools.pack(fill="x", pady=6)
        button(tools, "Alle", lambda: self.set_all(True)).pack(side="left")
        button(tools, "Keine", lambda: self.set_all(False)).pack(side="left", padx=4)
        text(tools, "Klicken oder Leertaste zum Auswählen", 9, fg=TEAL).pack(side="left", padx=5)
        self.standard = tk.BooleanVar(value=parent.standard_frames.get())
        self.frame_option = tk.Checkbutton(
            preview,
            variable=self.standard,
            bg=PAPER,
            fg=INK,
            anchor="w",
            text="Wenn der Sonderrahmen nicht passt, Motiv im Standardrahmen neu setzen",
        )
        self.table = ttk.Treeview(
            preview,
            columns=("use", "copies", "name", "edition", "source"),
            show="headings",
            style="Cards.Treeview",
            height=5,
        )
        for key, title, size in (
            ("use", "Druck", 56),
            ("copies", "Anz.", 48),
            ("name", "Karte", 228),
            ("edition", "Ausgabe", 130),
            ("source", "Zuordnung", 114),
        ):
            self.table.heading(key, text=title, anchor="w")
            self.table.column(key, width=size, minwidth=40, stretch=key == "name")
        self.table.tag_configure("missing", foreground="#ac4523")
        self.table.tag_configure("chosen", foreground=TEAL)
        self.table.tag_configure("off", foreground="#7a8996")
        self.table.bind("<ButtonRelease-1>", self.click)
        self.table.bind("<space>", lambda _: self.toggle(self.table.selection()))
        self.table.bind("<<TreeviewSelect>>", self.detail)
        scroll = ttk.Scrollbar(preview, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both", expand=True)
        self.edit()

    def edit(self, error=""):
        self.preview.pack_forget()
        self.back.pack_forget()
        self.form.pack(expand=True, fill="both")
        self.file.configure(state="normal")
        self.action.configure(text="Karten suchen", command=self.search, state="normal")
        self.status.configure(
            text=error
            or "Bei reinen Namen schlägt ProxyCraft eine Ausgabe vor. "
            "Mit Set und Sammlernummer bleibt das gewählte Motiv erhalten."
        )
        self.bar.configure(value=0)
        self.input.configure(state="normal")
        self.input.focus_set()

    def open_file(self):
        path = filedialog.askopenfilename(
            parent=self.win,
            title="Deckliste öffnen",
            filetypes=[("Deckliste", "*.txt *.dec *.dek"), ("Alle Dateien", "*.*")],
        )
        if path:
            try:
                raw = read_file(path)
            except (OSError, ValueError) as exc:
                self.status.configure(text=str(exc))
                return
            self.input.delete("1.0", "end")
            self.input.insert("1.0", raw)
            self.status.configure(text="Datei geladen. Mit „Karten suchen“ die Ausgaben prüfen.")

    def close(self):
        self.cancel.set()
        self.win.destroy()
        # A pending worker may hold a closure until a later GC cycle. Release
        # Tk variables immediately while still on the UI thread.
        self.append = self.side = self.tokens = self.standard = self.remember = None
        self.parent.win.grab_set()

    def search(self):
        if str(self.action.cget("state")) == "disabled":
            return "break"
        value = self.input.get("1.0", "end-1c").strip()
        if not value:
            self.status.configure(
                text="Bitte einen Decklink einfügen oder eine Deckliste eingeben."
            )
            return "break"
        side, tokens = self.side.get(), self.tokens.get()
        lang = self.language.get()
        self.input.configure(state="disabled")
        self.action.configure(state="disabled")
        self.file.configure(state="disabled")
        self.status.configure(text="Deckliste wird gelesen …")
        events = queue.Queue()

        def work():
            specs = read_deck(value, side, tokens)
            return resolve_deck(specs, lang, lambda *args: events.put(args), self.cancel)

        task = self.parent.app.pool.submit(work)

        def poll():
            if self.cancel.is_set():
                return
            while not events.empty():
                i, total, name = events.get()
                self.bar.configure(maximum=total, value=i)
                self.status.configure(text=f"Druckversion {i + 1} / {total}     ·     {name}")
            if not task.done():
                self.win.after(70, poll)
                return
            if task.cancelled():
                self.edit("Import abgebrochen.")
            elif error := task.exception():
                self.edit(str(error) or "Deck konnte nicht eingelesen werden.")
            else:
                try:
                    self.show(task.result())
                except (KeyError, ValueError, TypeError, IndexError, AttributeError) as exc:
                    self.edit(f"Unvollständige Kartendaten. Bitte Ausgabe prüfen. {exc}")

        self.win.after(35, poll)
        return "break"

    def show(self, rows):
        from proxycraft.batch_ui import code

        self.rows = rows
        self.form.pack_forget()
        self.preview.pack(fill="both", expand=True)
        self.back.pack(side="right", padx=5)
        self.action.configure(command=self.apply)
        self.bar.configure(maximum=1, value=1)
        self.table.delete(*self.table.get_children())
        self.special.clear()
        for i, match in enumerate(rows):
            spec = match.spec
            edition = code(match.card) if match.card else spec.edition
            kind = (
                "Ausgabe wählen"
                if not match.card
                else "Festgelegt"
                if spec.uid or spec.number
                else "Vorschlag"
            )
            if match.card:
                card = face(match.card, match.side)
                if template_spec(card) == "reference" and standard_frame(card):
                    self.special.add(i)
                    kind = "Sonderrahmen"
            self.table.insert(
                "", "end", iid=str(i), values=("", spec.quantity, spec.name, edition, kind)
            )
        if self.special:
            self.frame_option.pack(side="bottom", fill="x", before=self.table, pady=(4, 0))
        else:
            self.frame_option.pack_forget()
        self.set_all(True)

    def set_all(self, checked):
        self.checked = set(range(len(self.rows))) if checked else set()
        self.update()

    def click(self, event):
        item = self.table.identify_row(event.y)
        if item and self.table.identify_region(event.x, event.y) == "cell":
            self.toggle([item])

    def toggle(self, ids):
        for item in ids:
            self.checked.symmetric_difference_update({int(item)})
        self.update()
        self.detail()
        return "break"

    def detail(self, event=None):
        selection = self.table.selection()
        if selection:
            match = self.rows[int(selection[0])]
            if match.error:
                self.status.configure(text=match.spec.name + " · " + match.error[:170])

    def update(self):
        count = missing = 0
        for i, row in enumerate(self.rows):
            use = i in self.checked
            if use:
                count += row.spec.quantity
                if not row.card:
                    missing += row.spec.quantity
            self.table.set(str(i), "use", "✓" if use else "–")
            self.table.item(
                str(i), tags=("off" if not use else "chosen" if row.card else "missing",)
            )
        self.action.configure(text=t(f"Compare {count}",f"{count} vergleichen") if self.updating
            else t(f"Import {count}",f"{count} übernehmen"), state="normal" if count else "disabled")
        noun = "1 Karte" if count == 1 else f"{count} Karten"
        pending = "eine Karte" if missing == 1 else f"{missing} Karten"
        special = sum(self.rows[i].spec.quantity for i in self.checked & self.special)
        self.status.configure(
            text=f"{noun} ausgewählt. "
            + (
                f"Für {pending} bitte vor dem Druck ein Motiv wählen."
                if missing
                else f"Davon {special} mit Sonderrahmen. Die Bildqualität zeigt den vorgesehenen Rahmen."
                if special
                else "Die Motive lassen sich anschließend auf dem Bogen ändern."
            )
        )

    def apply(self):
        matches = [row for i, row in enumerate(self.rows) if i in self.checked]
        if not matches:
            return
        link=""
        if self.remember.get():
            try:
                link=canonical_link(self.input.get("1.0","end-1c").strip())
            except ValueError:
                pass
        try:
            if self.updating:
                from proxycraft.decks import snapshot
                from proxycraft.library import apply_saved
                incoming=apply_saved(snapshot(matches), self.parent.tools.root)
                standard=self.standard.get()
                self.close()
                self.parent.tools.preview_refresh(incoming,link,standard)
                return
            primary=not self.parent.paths or not self.append.get()
            self.parent.add_matches(matches, append=self.append.get())
            if primary:
                self.parent.tools.link=link
            elif self.parent.tools.link:
                self.parent.tools.link=""
            self.parent.tools.changed()
        except (ValueError, OSError) as exc:
            self.status.configure(text=str(exc))
            return
        if self.checked & self.special:
            self.parent.standard_frames.set(self.standard.get())
        self.close()
