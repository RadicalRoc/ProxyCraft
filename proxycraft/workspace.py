"""Project controller for the print sheet. Widgets never pass into background workers."""

from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
from concurrent.futures import ThreadPoolExecutor

from proxycraft.batch import Entry, FORMATS
from proxycraft.assets import UPSCALE_MODES
from proxycraft.catalog import HOME
from proxycraft.decks import read_file
from proxycraft.dialogs import TEAL, action, changes_window, drop_zone, error, label
from proxycraft.i18n import current, t
from proxycraft.ledger import History, compare, mark, merge_refresh, stamp
from proxycraft.layout import move, two_faces
from proxycraft.media import Calibration, PRESETS
from proxycraft.project import Project, recent, remember, load, save
from proxycraft.style import unify_basics

PROJECTS = [("ProxyCraft", "*.proxycraft")]
PICTURES = [
    ("PNG / JPEG / WebP / TIFF", "*.png *.jpg *.jpeg *.webp *.tiff *.tif *.bmp")
]


class Workspace:
    def __init__(self, ui, header):
        self.ui = ui
        self.win = w = ui.win
        self.root = getattr(ui.app, "data_home", HOME)
        self.recovery = self.root / "recovery" / "last.proxycraft"
        self.auto = getattr(ui.app, "autosave", False)
        self.file = None
        self.link = ""
        self.name = ""
        self.medium = "Vinyl"
        self.printed = self.exported = self.pending = ()
        self.last_job = ()
        self.last_stamps = ()
        self.last_positions = {}
        self.history = History()
        self.timer = None
        self.saves = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Project")
        self.last_save = None
        self.dirty = False
        self.applying = False
        self.drag_origin = None
        self.default_back = None
        self.calibration = Calibration()
        self.modern = tk.BooleanVar(value=False)
        self.hide_flavor = tk.BooleanVar(value=False)
        self.cache = ui.reuse
        self.preset = "maximum" if ui.dpi.get() == 2400 else "custom"
        self.startup = True
        from proxycraft.calibration_ui import load_default

        load_default(self)
        self.extension = drop_zone(ui.table, self.drop_files)
        drop_zone(ui.canvas, self.drop_files)

        # The native menu stays available even at compact laptop sizes.
        self.bar = tk.Menu(w, tearoff=False)
        w.configure(menu=self.bar)
        self.menu()
        self.title = label(header, "", 10, bold=True, color="#b4d7db")
        self.title.pack(side="left", padx=(10, 0))
        self.top = top = tk.Frame(w, bg="white", padx=12, pady=5)
        top.pack(fill="x", after=header)
        for title, fn in [
            (t("Open", "Öffnen"), self.open_project),
            (t("Save", "Speichern"), self.save_project),
            (t("Update deck", "Deck aktualisieren"), self.refresh_deck),
            (t("Changes", "Änderungen"), self.diff),
        ]:
            b = action(top, title, fn, compact=True)
            b.pack(side="left", padx=2)
            ui.controls.append((b, "normal"))
        for title, fn in [
            (t("Compare", "Vergleich"), self.proof),
            (t("Artwork", "Motive"), self.artwork),
            (t("Type", "Schrift"), self.type_window),
            (t("Printer", "Drucker"), self.calibrate),
        ]:
            b = action(top, title, fn, compact=True)
            b.pack(side="right", padx=2)
            ui.controls.append((b, "normal"))
        self.info = label(top, "", 9, color=TEAL, width=1)
        self.info.pack(side="left", expand=True, fill="x", padx=10)
        self.title_update()
        self.context = tk.Menu(w, tearoff=False)
        for title, cmd in [
            (t("Compare with original", "Mit Original vergleichen"), self.proof),
            (t("Choose printing", "Ausgabe wählen"), lambda: ui.edit(self.focus())),
            (t("Artwork library", "Artwork-Bibliothek"), self.artwork),
            (t("Edit type and text", "Schrift und Text bearbeiten"), self.type_window),
            (t("Set card back…", "Rückseite festlegen …"), self.set_back),
            (t("Mark printed", "Als gedruckt markieren"), self.confirm_selection),
            (t("Print selected", "Auswahl drucken"), self.selected_job),
            (t("Duplicate", "Duplizieren"), ui.duplicate),
            (t("Remove", "Entfernen"), ui.remove),
        ]:
            self.context.add_command(label=title, command=cmd)
        ui.table.bind("<Button-3>", self.context_at)
        ui.canvas.bind("<Button-3>", self.context_at)
        ui.canvas.bind("<ButtonPress-1>", self.press)
        ui.canvas.bind("<B1-Motion>", self.drag)
        ui.canvas.bind("<ButtonRelease-1>", self.drop)
        for binding, func in [
            ("<Control-s>", self.save_project),
            ("<Control-Shift-S>", lambda: self.save_project(True)),
            ("<Control-Shift-O>", self.open_project),
            ("<Control-z>", self.undo),
            ("<Control-y>", lambda: self.undo(True)),
            ("<Control-p>", self.selected_job),
            ("<Control-r>", self.refresh_deck),
            ("<F6>", self.proof),
            ("<F7>", self.artwork),
        ]:
            w.bind(binding, lambda e, fn=func: self.shortcut(e, fn))
        for value in (
            self.modern,
            self.hide_flavor,
            self.cache,
            ui.split,
            ui.duplex,
            ui.vinyl,
            ui.layered,
            ui.standard_frames,
            ui.recursive,
            ui.app.bleed,
            ui.app.online,
            ui.app.sharpen,
        ):
            value.trace_add("write", self.preference)
        ui.gap.bind("<ButtonRelease-1>", self.preference)
        ui.dpi.bind("<ButtonRelease-1>", self.tweak)
        ui.dpi.bind("<KeyRelease>", self.tweak)
        ui.mode.bind("<<ComboboxSelected>>", self.preference, add="+")
        ui.up.bind("<<ComboboxSelected>>", self.tweak, add="+")
        self.startup = False

    def menu(self):
        ui = self.ui

        def submenu(name):
            m = tk.Menu(self.bar, tearoff=False)
            self.bar.add_cascade(label=name, menu=m)
            return m

        def add(m, title, fn, key=""):
            m.add_command(label=title, command=lambda: self.safe(fn), accelerator=key)

        m = submenu(t("Project", "Projekt"))
        add(m, t("New project", "Neues Projekt"), self.new_project)
        add(
            m, t("Open project…", "Projekt öffnen …"), self.open_project, "Ctrl+Shift+O"
        )
        self.recents = tk.Menu(m, tearoff=False, postcommand=self.recent_menu)
        m.add_cascade(label=t("Recent projects", "Zuletzt geöffnet"), menu=self.recents)
        add(
            m,
            t("Recover last session", "Letzte Sitzung wiederherstellen"),
            self.recover,
        )
        m.add_separator()
        add(m, t("Save project", "Projekt speichern"), self.save_project, "Ctrl+S")
        add(
            m,
            t("Save project as…", "Speichern unter …"),
            lambda: self.save_project(True),
            "Ctrl+Shift+S",
        )
        add(m, t("Export list as text…", "Liste als Text sichern …"), ui.save_list)
        m.add_separator()
        add(
            m,
            t("Import list or link…", "Liste oder Link importieren …"),
            ui.deck,
            "Ctrl+O",
        )
        add(
            m,
            t("Update from deck…", "Deck aktualisieren …"),
            self.refresh_deck,
            "Ctrl+R",
        )
        add(m, t("Forget deck link", "Decklink vergessen"), self.forget)
        add(m, t("Find matching tokens…", "Passende Spielsteine suchen …"), self.tokens)
        m = submenu(t("Edit", "Bearbeiten"))
        add(m, t("Undo", "Rückgängig"), self.undo, "Ctrl+Z")
        add(m, t("Redo", "Wiederholen"), lambda: self.undo(True), "Ctrl+Y")
        m.add_separator()
        add(m, t("Add a card", "Karte hinzufügen"), ui.add_card, "Ctrl+N")
        add(m, t("Duplicate", "Duplizieren"), ui.duplicate, "Ctrl+D")
        add(m, t("Remove", "Entfernen"), ui.remove, "Del")
        add(m, t("Auto-arrange sheets", "Bögen automatisch anordnen"), self.compact)
        add(
            m,
            t("Move to sheet and slot…", "Auf Bogen und Platz verschieben …"),
            self.place,
        )
        m = submenu(t("Design", "Gestaltung"))
        add(
            m,
            t("Compare with original…", "Mit Original vergleichen …"),
            self.proof,
            "F6",
        )
        add(
            m,
            t("Check type across all cards…", "Schrift aller Karten prüfen …"),
            self.audit,
        )
        add(m, t("Artwork library…", "Artwork-Bibliothek …"), self.artwork, "F7")
        add(
            m,
            t("Edit type and text…", "Schrift und Text bearbeiten …"),
            self.type_window,
        )
        add(
            m,
            t("Check weak illustrations…", "Schwache Motive neu suchen …"),
            self.improve,
        )
        m.add_separator()
        add(m, t("Card back for selection…", "Rückseite für Auswahl …"), self.set_back)
        add(
            m,
            t("Default deck back…", "Rückseite fürs Deck …"),
            lambda: self.set_back(True),
        )
        add(
            m,
            t("Reset selected backs", "Eigene Rückseiten der Auswahl lösen"),
            lambda: self.set_back(clear=True),
        )
        add(
            m,
            t("Clear default back", "Deckrückseite entfernen"),
            lambda: self.set_back(True, True),
        )
        m.add_separator()
        add(m, t("Deck style…", "Deckstil …"), self.style)
        add(
            m,
            t("Use matching basic lands", "Standardländer vereinheitlichen"),
            self.basics,
        )
        add(m, t("Choose template folder…", "Vorlagenordner wählen …"), self.templates)
        m = submenu(t("Print", "Druck"))
        add(m, t("Print selection…", "Auswahl drucken …"), self.selected_job, "Ctrl+P")
        add(
            m,
            t("Changes since last PDF", "Änderungen seit letztem PDF"),
            lambda: self.diff(False),
        )
        add(
            m,
            t("Changes since last print", "Änderungen seit letztem Druck"),
            lambda: self.diff(True),
        )
        add(m, t("Resume interrupted job", "Auftrag fortsetzen"), self.resume)
        m.add_separator()
        add(
            m,
            t("Confirm last PDF printed", "Letzten Auftrag als gedruckt bestätigen"),
            self.confirm_job,
        )
        add(
            m,
            t("Mark selection printed", "Auswahl als gedruckt markieren"),
            self.confirm_selection,
        )
        add(
            m,
            t("Mark selection unprinted", "Druckmarkierung der Auswahl lösen"),
            lambda: self.confirm_selection(False),
        )
        add(
            m,
            t("Mark entire project printed", "Ganzes Projekt als gedruckt markieren"),
            lambda: self.confirm_selection(True, True),
        )
        m.add_separator()
        add(m, t("Printer calibration…", "Druckerkalibrierung …"), self.calibrate)
        add(m, t("Render cache…", "Render-Cache …"), self.cache_dialog)
        m = submenu("Language / Sprache")
        for code, title in [("de", "Deutsch"), ("en", "English")]:
            add(
                m,
                ("✓  " if code == current() else "     ") + title,
                lambda code=code: self.language(code),
            )
        m = submenu(t("Help", "Hilfe"))
        add(m, t("Quick start", "Kurzanleitung"), self.help)
        add(m, t("Open sample project", "Beispielprojekt öffnen"), self.sample)
        add(m, t("Set up rendering…", "Neusatz einrichten …"), self.setup)
        add(m, t("Updates and shortcut…", "Updates und Verknüpfung …"), self.updates)
        add(m, t("About ProxyCraft", "Über ProxyCraft"), self.about)

    def safe(self, fn):
        if self.ui.busy:
            self.win.bell()
            return
        try:
            return fn()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            error(self.win, exc)

    def shortcut(self, event, fn):
        if event.widget.winfo_class() in (
            "Entry",
            "TEntry",
            "Text",
            "TCombobox",
        ) and event.keysym in ("z", "y"):
            return
        self.safe(fn)
        return "break"

    def title_update(self):
        name = self.name or (
            self.file.stem if self.file else t("Untitled", "Unbenannt")
        )
        self.title.configure(
            text=(name[:18] + "…" if len(name) > 19 else name)
            + (" •" if self.dirty else "")
        )
        if self.pending:
            summary = t("Paused", "Pausiert")
        else:
            summary = (
                (f"{len(self.printed)} " + t("printed", "gedruckt"))
                if self.printed
                else ""
            )
        self.info.configure(text=summary)

    def selected(self):
        return sorted(map(int, self.ui.table.selection()))

    def focus(self):
        selected = self.selected()
        if selected:
            return selected[0]
        if self.ui.paths:
            return next(iter(self.ui.pages[self.ui.page][1]), 0)
        return None

    def rows(self):
        ui = self.ui
        return tuple(
            ui.choices.get(i) or ui.entries.get(i) or Entry(p)
            for i, p in enumerate(ui.paths)
        )

    def capture(self):
        return Project(
            self.rows(),
            self.ui.options(),
            self.printed,
            self.exported,
            self.link,
            self.medium,
            self.pending,
            self.name,
        )

    def checkpoint(self):
        if not self.applying:
            self.history.push(self.capture())
            self.pending = ()
            self.last_job = ()
            self.last_positions = {}
            self.changed()

    def preference(self, *_):
        if not self.applying and not self.startup:
            self.pending = ()
            self.changed()

    def changed(self):
        if self.applying:
            return
        self.dirty = True
        self.title_update()
        if not self.auto:
            return
        if self.timer:
            self.win.after_cancel(self.timer)
        self.timer = self.win.after(1200, self.autosave)

    def autosave(self):
        self.timer = None
        if not self.ui.paths:
            return
        if self.last_save and not self.last_save.done():
            self.timer = self.win.after(1000, self.autosave)
            return
        task = self.saves.submit(save, self.recovery, self.capture())
        self.last_save = task

        def poll():
            if not task.done():
                self.win.after(300, poll)
            elif task.exception():
                self.ui.status.configure(
                    text=t("Autosave failed · ", "Autospeichern fehlgeschlagen · ")
                    + str(task.exception())
                )

        self.win.after(300, poll)

    def close(self):
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        if self.auto and self.dirty and self.ui.paths:
            task = self.saves.submit(save, self.recovery, self.capture())
            try:
                task.result()
            except Exception as exc:
                if not messagebox.askyesno(
                    "ProxyCraft",
                    str(exc)
                    + "\n\n"
                    + t("Close without saving?", "Ohne Speichern schließen?"),
                    parent=self.win,
                ):
                    return False
        self.saves.shutdown(wait=False)
        return True

    def new_project(self):
        if not self.discard():
            return
        self.file = None
        self.history = History()
        self.apply(
            Project((), replace(self.ui.options(), back=None), medium=self.medium),
            clean=True,
        )

    def sample(self):
        from proxycraft.sample import sample_project

        if self.discard():
            state = sample_project(self.root, self.ui.options(), self.medium)
            self.file = None
            self.history = History()
            self.apply(state, clean=True)

    def discard(self):
        if not self.dirty or not self.ui.paths:
            return True
        answer = messagebox.askyesnocancel(
            "ProxyCraft",
            t(
                "Save your current project before continuing?",
                "Aktuelles Projekt vorher speichern?",
            ),
            parent=self.win,
        )
        return self.save_project() if answer else answer is False

    def save_project(self, as_new=False):
        if self.ui.busy:
            return False
        path = self.file
        if not path or as_new:
            folder = self.root / "Projects"
            folder.mkdir(exist_ok=True, parents=True)
            name = filedialog.asksaveasfilename(
                parent=self.win,
                title=t("Save project", "Projekt speichern"),
                defaultextension=".proxycraft",
                initialdir=str(path.parent if path else folder),
                initialfile=(self.name or "ProxyCraft") + ".proxycraft",
                filetypes=PROJECTS,
            )
            if not name:
                return False
            path = Path(name)
        try:
            save(path, replace(self.capture(), name=path.stem))
            remember(path, self.ui.app.templates, self.ui.target, self.root)
        except (ValueError, OSError) as exc:
            error(self.win, exc)
            return False
        self.name = path.stem
        self.file = path
        self.dirty = False
        self.title_update()
        self.ui.status.configure(text=t("Saved · ", "Gespeichert · ") + path.name)
        return True

    def recent_menu(self):
        self.recents.delete(0, "end")
        files = recent(self.root)
        for record in files:
            path = Path(record["file"])
            self.recents.add_command(
                label=path.stem + "    ·    " + path.parent.name,
                command=lambda p=path: self.safe(lambda: self.open_project(p)),
            )
        if not files:
            self.recents.add_command(label="—", state="disabled")

    def recover(self):
        if not self.recovery.is_file():
            messagebox.showinfo(
                "ProxyCraft",
                t("No recovery file yet.", "Noch keine automatische Sicherung."),
                parent=self.win,
            )
            return
        self.open_project(self.recovery, recovery=True)

    def open_project(self, path=None, *, recovery=False):
        if self.ui.busy:
            return
        if not path:
            path = filedialog.askopenfilename(
                parent=self.win,
                title=t("Open project", "Projekt öffnen"),
                filetypes=PROJECTS,
            )
        if not path or not self.discard():
            return
        path = Path(path).absolute()
        try:
            state = load(path, self.root / "projects")
            if not recovery:
                old = next(
                    (x for x in recent(self.root) if Path(x["file"]) == path), {}
                )
                if old.get("target") and Path(old["target"]).is_dir():
                    self.ui.target = Path(old["target"])
                if old.get("templates") and Path(old["templates"]).is_dir():
                    state = replace(
                        state,
                        options=replace(
                            state.options, templates=Path(old["templates"])
                        ),
                    )
                remember(path, state.options.templates, self.ui.target, self.root)
                state = replace(state, name=path.stem)
        except (ValueError, OSError) as exc:
            error(self.win, exc)
            return
        self.file = None if recovery else path
        self.history = History()
        self.apply(state, clean=not recovery)
        if self.pending:
            self.ui.status.configure(
                text=t("Print → Resume interrupted job", "Druck → Auftrag fortsetzen")
            )

    def forget(self):
        if self.link:
            self.checkpoint()
            self.link = ""
            self.changed()

    def undo(self, redo=False):
        if self.ui.busy:
            return
        state = self.history.step(self.capture(), redo)
        if state is not None:
            self.apply(state)
        else:
            self.win.bell()

    def apply(self, state, *, clean=False):
        ui = self.ui
        opt = state.options
        from proxycraft.batch_ui import MODES

        self.applying = True
        try:
            self.link, self.medium, self.name = state.link, state.medium, state.name
            self.printed, self.exported, self.pending = (
                state.printed,
                state.exported,
                state.pending,
            )
            self.last_job = ()
            self.last_positions = {}
            self.default_back = opt.back
            self.calibration = opt.calibration or Calibration()
            self.modern.set(opt.modern)
            self.hide_flavor.set(opt.hide_flavor)
            self.cache.set(opt.cache)
            self.preset = opt.preset
            ui.preset_field.current(
                tuple(PRESETS).index(opt.preset) if opt.preset in PRESETS else 3
            )
            ui.mode.current(tuple(MODES).index(opt.mode))
            ui.up.current(tuple(UPSCALE_MODES).index(opt.upscale))
            ui.dpi.set(opt.dpi)
            ui.res.configure(text=f"{opt.dpi} ppi")
            ui.lang = opt.lang
            ui.app.lang.set(opt.lang)
            ui.app.templates = opt.templates
            ui.profile = opt.profile
            ui.gap.set(opt.gap)
            ui.output.configure(text=ui.target.name)
            for var, value in [
                (ui.recursive, opt.recursive),
                (ui.vinyl, opt.vinyl),
                (ui.split, opt.split),
                (ui.duplex, opt.duplex),
                (ui.layered, opt.layered),
                (ui.standard_frames, opt.standard_frames),
                (ui.app.online, opt.online),
                (ui.app.sharpen, opt.sharpen),
                (ui.app.bleed, opt.bleed),
            ]:
                var.set(value)
            self.replace_rows(state.rows, record=False)
        finally:
            self.applying = False
        if clean:
            self.dirty = False
            self.title_update()
        else:
            self.changed()

    def replace_rows(self, rows, focus=0, record=True):
        self.ui.set_list(
            [r.path for r in rows], dict(enumerate(rows)), focus, record=record
        )

    def options(self, opt):
        return replace(
            opt,
            calibration=self.calibration,
            back=self.default_back,
            modern=self.modern.get(),
            hide_flavor=self.hide_flavor.get(),
            cache=self.cache.get(),
            preset=self.preset,
        )

    def choose_preset(self, event=None):
        ui = self.ui
        key = (*PRESETS, "custom")[ui.preset_field.current()]
        self.checkpoint()
        self.preset = key
        if key in PRESETS:
            spec = PRESETS[key]
            ui.dpi.set(spec["dpi"])
            ui.res.configure(text=f"{spec['dpi']} ppi")
            ui.up.current(tuple(UPSCALE_MODES).index(spec["upscale"]))
            ui.layered.set(spec["layered"])
        self.changed()

    def tweak(self, event=None):
        if not self.applying:
            self.preset = "custom"
            self.ui.preset_field.current(3)
            self.preference()

    def refresh_deck(self):
        if self.ui.busy:
            return
        from proxycraft.deck_ui import DeckImport

        return DeckImport(self.ui, self.link, updating=bool(self.ui.paths))

    def preview_refresh(self, incoming, link, standard, keep=True):
        opt = self.ui.options()
        rows = self.rows()
        merged, delta = merge_refresh(rows, incoming, opt, keep_choices=keep)

        def confirm():
            self.replace_rows(merged, delta.due[0] if delta.due else 0)
            self.link = link
            self.ui.standard_frames.set(standard)
            if delta.due:
                self.ui.table.selection_set(*map(str, delta.due))
            self.changed()

        return changes_window(
            self,
            [stamp(r, opt) for r in rows],
            [stamp(r, opt) for r in merged],
            delta,
            accept=confirm,
            original=(lambda: self.preview_refresh(incoming, link, standard, False))
            if keep
            else None,
        )

    def snapshot(self):
        options = self.ui.options()
        return tuple(stamp(row, options) for row in self.rows())

    def diff(self, use_printed=None):
        if not self.ui.paths:
            self.win.bell()
            return
        if use_printed is None:
            use_printed = bool(self.printed)
        before = self.printed if use_printed else self.exported
        after = self.snapshot()
        win = changes_window(self, before, after, compare(before, after))
        win.title(
            "ProxyCraft   /   "
            + (
                t("Since last confirmed print", "Seit letztem bestätigten Druck")
                if use_printed
                else t("Since last PDF", "Seit letztem PDF")
            )
        )
        return win

    def begin(self, indices):
        self.last_job = ()
        self.last_positions = {}
        self.last_stamps = self.snapshot()
        self.pending = tuple(indices)
        self.changed()
        if self.auto:
            if self.timer:
                self.win.after_cancel(self.timer)
            self.autosave()

    def finished(self, job, indices):
        if not job.stopped and job.pdfs:
            accepted = tuple(
                indices[i] for i, r in enumerate(job.records) if "Platz" in r
            )
            self.last_positions = {
                indices[i]: row for i, row in enumerate(job.records) if "Platz" in row
            }
            self.last_job = accepted
            self.exported = mark(self.exported, self.last_stamps, accepted)
            if len(accepted) == len(indices):
                self.pending = ()
        self.changed()
        if job.stopped:
            self.ui.detail.configure(
                text=t(
                    "Resume via Print. Completed renders are reused if the cache is on.",
                    "Über Druck fortsetzen. Mit Cache werden fertige Karten wiederverwendet.",
                )
            )

    def selected_job(self):
        ids = self.selected()
        if not ids:
            self.need_selection()
            return
        self.ui.start(ids)

    def confirm_job(self):
        if not self.last_job:
            messagebox.showinfo(
                "ProxyCraft",
                t("No completed print job yet.", "Noch kein abgeschlossener Auftrag."),
                parent=self.win,
            )
            return
        if self.last_stamps != self.snapshot():
            messagebox.showwarning(
                "ProxyCraft",
                t(
                    "The project changed. Select the printed cards instead.",
                    "Projekt geändert. Bitte die gedruckten Karten markieren.",
                ),
                parent=self.win,
            )
            return
        self.confirm_selection(ids=self.last_job)

    def confirm_selection(self, done=True, whole=False, ids=None):
        if ids is None:
            ids = list(range(len(self.ui.paths))) if whole else self.selected()
        if not ids:
            self.need_selection()
            return
        n = len(ids)
        if done and any(i in self.ui.unresolved() for i in ids):
            self.ui.review()
            return
        if not messagebox.askyesno(
            "ProxyCraft",
            (
                t(
                    f"Mark {n} copies as printed?",
                    f"{n} Exemplare als gedruckt markieren?",
                )
                if done
                else t(
                    f"Clear print history for {n} copies?",
                    f"Druckmarkierung für {n} Exemplare lösen?",
                )
            ),
            parent=self.win,
        ):
            return
        self.history.push(self.capture())
        self.printed = mark(self.printed, self.snapshot(), ids, done)
        self.changed()
        self.ui.status.configure(
            text=t("Print history updated.", "Druckverlauf aktualisiert.")
        )

    def resume(self):
        if not self.pending:
            messagebox.showinfo(
                "ProxyCraft",
                t(
                    "No interrupted job in this project. Recover the previous session from Project.",
                    "Kein offener Auftrag. Die letzte Sitzung lässt sich über Projekt wiederherstellen.",
                ),
                parent=self.win,
            )
            return
        ids = self.pending
        self.cache.set(True)
        self.ui.start(None if len(ids) == len(self.ui.paths) else list(ids))

    def need_selection(self):
        messagebox.showinfo(
            "ProxyCraft",
            t(
                "Choose a card in the list first.",
                "Bitte zuerst eine Karte in der Liste auswählen.",
            ),
            parent=self.win,
        )

    def drop_files(self, files):
        if self.ui.busy or not files:
            return
        paths = [Path(p) for p in files]
        first = paths[0]
        if len(paths) == 1:
            if first.is_dir():
                self.ui.load_folder(first)
                return
            suffix = first.suffix.lower()
            if suffix == ".proxycraft":
                self.open_project(first)
                return
            if suffix in (".txt", ".dec", ".dek"):
                self.ui.deck(read_file(first))
                return
        if any(p.suffix.lower() not in FORMATS or not p.is_file() for p in paths):
            raise ValueError(t("Unsupported file", "Dateiformat nicht unterstützt"))
        self.ui.set_list([*self.ui.paths, *paths], self.ui.choices, len(self.ui.paths))

    def context_at(self, event):
        if self.ui.busy:
            return
        if event.widget is self.ui.table:
            index = self.ui.table.identify_row(event.y)
        else:
            index = next(
                (
                    str(idx)
                    for idx, (x, y, w, h) in self.ui.rectangles.items()
                    if x <= event.x < x + w and y <= event.y < y + h
                ),
                "",
            )
        if not index:
            return
        if index not in self.ui.table.selection():
            self.ui.table.selection_set(index)
        try:
            self.context.tk_popup(event.x_root, event.y_root)
        finally:
            self.context.grab_release()
            self.win.grab_set()

    def press(self, event):
        ui = self.ui
        if ui.busy:
            return
        self.drag_origin = None
        for i, (x, y, w, h) in ui.rectangles.items():
            if x <= event.x < x + w and y <= event.y < y + h:
                self.drag_origin = (i, event.x, event.y)
                break

    def drag(self, event):
        ui = self.ui
        if not self.drag_origin or ui.busy:
            return
        i, x, y = self.drag_origin
        if abs(event.x - x) + abs(event.y - y) < 7:
            return
        ui.canvas.delete("drag")
        for slot, (a, b, c, d) in ui.targets.items():
            if a <= event.x < c and b <= event.y < d:
                ui.canvas.create_rectangle(
                    a + 3, b + 3, c - 3, d - 3, outline="#16cfb5", width=4, tags="drag"
                )
        ui.canvas.create_text(
            event.x + 12,
            event.y + 9,
            text=str(i + 1),
            fill="#f7ad56",
            font=("Segoe UI", 15, "bold"),
            tags="drag",
        )

    def drop(self, event):
        ui = self.ui
        start = self.drag_origin
        self.drag_origin = None
        ui.canvas.delete("drag")
        if ui.busy:
            return
        if not start or (abs(event.x - start[1]) + abs(event.y - start[2]) < 7):
            ui.clicked(event)
            return
        i = start[0]
        for pos, (a, b, c, d) in ui.targets.items():
            if a <= event.x < c and b <= event.y < d:
                if not self.can_place():
                    return
                page, back = ui.sheet_info[ui.page]
                rows = move(self.rows(), ui.options(), i, page * 9 + pos, back=back)
                if rows != self.rows():
                    self.replace_rows(rows, i)
                break

    def can_place(self):
        if any(
            i not in self.ui.entries and i not in self.ui.choices
            for i in range(len(self.ui.paths))
        ):
            self.ui.status.configure(
                text=t(
                    "Wait until all editions have been checked.",
                    "Bitte auf die Prüfung aller Ausgaben warten.",
                )
            )
            return False
        return True

    def compact(self):
        if self.ui.paths and self.can_place():
            self.replace_rows([replace(e, slot=None) for e in self.rows()])

    def place(self):
        from tkinter.simpledialog import askinteger

        i = self.focus()
        if i is None or not self.can_place():
            return
        page = askinteger(
            "ProxyCraft",
            t("Front sheet number", "Nummer des Vorderseitenbogens"),
            parent=self.win,
            minvalue=1,
            maxvalue=1 + len(self.ui.pages),
        )
        pos = (
            askinteger(
                "ProxyCraft",
                t("Slot 1 – 9", "Platz 1 – 9"),
                parent=self.win,
                minvalue=1,
                maxvalue=9,
            )
            if page
            else None
        )
        if pos:
            self.replace_rows(
                move(self.rows(), self.ui.options(), i, (page - 1) * 9 + pos - 1), i
            )

    def set_back(self, all_cards=False, clear=False):
        ids = self.selected()
        if not all_cards and not ids:
            self.need_selection()
            return
        path = None
        if not clear:
            name = filedialog.askopenfilename(
                parent=self.win,
                title=t("Choose card back", "Rückseite wählen"),
                filetypes=PICTURES + [("Single-card PDF", "*.pdf")],
            )
            if not name:
                return
            path = Path(name)
            from proxycraft.sheets import geometry, card_pdf
            from PIL import Image, ImageOps

            if path.suffix.lower() == ".pdf":
                card_pdf(path)
            else:
                with Image.open(path) as im:
                    geometry(*ImageOps.exif_transpose(im).size)
        if all_cards:
            self.checkpoint()
            self.default_back = path
            self.ui.refresh(keep=True)
        else:
            rows = list(self.rows())
            if not clear and any(two_faces(rows[i]) for i in ids):
                messagebox.showwarning(
                    "ProxyCraft",
                    t(
                        "Playable backs cannot be replaced. Select single-sided cards.",
                        "Spielbare Rückseiten bleiben geschützt. Bitte einseitige Karten markieren.",
                    ),
                    parent=self.win,
                )
                return
            for i in ids:
                rows[i] = replace(rows[i], back=path)
            self.replace_rows(rows, ids[0])
        self.changed()

    def style(self):
        from proxycraft.studio_tools import style_dialog

        return style_dialog(self)

    def basics(self):
        rows = self.rows()
        matched = unify_basics(rows, self.selected())
        count = sum(a != b for a, b in zip(rows, matched))
        if not count:
            messagebox.showinfo(
                "ProxyCraft",
                t(
                    "No different basic lands of the same kind.",
                    "Keine abweichenden Standardländer desselben Typs.",
                ),
                parent=self.win,
            )
        elif messagebox.askyesno(
            "ProxyCraft",
            t(
                f"Use one edition per basic land and language for {count} copies? Selected prints take priority.",
                f"Für {count} Standardländer je Typ und Sprache dieselbe Ausgabe verwenden? Die Auswahl hat Vorrang.",
            ),
            parent=self.win,
        ):
            self.replace_rows(matched)

    def templates(self):
        self.ui.app.pick_templates()
        self.preference()

    def language(self, code):
        if current() != code:
            from proxycraft.i18n import set_language

            set_language(code, save=True)
            data = (self.capture(), self.file, self.ui.target, self.dirty, self.history)
            self.ui.app.restart = data
            self.ui.app.root.quit()

    def _card_tool(self, func):
        i = self.focus()
        if i is None:
            self.need_selection()
            return
        row = self.rows()[i]
        if not row.card:
            self.ui.edit(i)
            return
        page, indices = self.ui.pages[self.ui.page]
        side = (
            int(page == "Rückseite")
            if self.ui.duplex.get() and two_faces(row) and i in indices
            else row.side
        )
        return func(self, i, side)

    def proof(self):
        from proxycraft.proof_ui import Proof

        return self._card_tool(Proof)

    def audit(self):
        from proxycraft.proof_ui import layout_audit

        return layout_audit(self)

    def type_window(self):
        from proxycraft.proof_ui import TypeEditor

        return self._card_tool(TypeEditor)

    def artwork(self):
        from proxycraft.art_ui import Artwork

        return self._card_tool(Artwork)

    def improve(self):
        from proxycraft.art_ui import Improvement

        return Improvement(self)

    def calibrate(self):
        from proxycraft.calibration_ui import Calibrator

        return Calibrator(self)

    def tokens(self):
        from proxycraft.studio_tools import token_dialog

        return token_dialog(self)

    def cache_dialog(self):
        from proxycraft.studio_tools import cache_dialog

        return cache_dialog(self)

    def about(self):
        from proxycraft.studio_tools import about

        return about(self)

    def help(self):
        from proxycraft.studio_tools import quick_start

        return quick_start(self)

    def setup(self):
        from proxycraft.setup_ui import Setup

        return Setup(self)

    def updates(self):
        from proxycraft.update_ui import check

        return check(self)
