"""Shared actions and layout for native desktop dialogs."""

import tkinter as tk
from tkinter import messagebox, ttk

from proxycraft.i18n import t, tr

INK = "#12273b"
TEAL = "#006c68"
PAPER = "#f3f6f7"
SOFT = "#e3efee"
TEXT = "#476178"
DANGER = "#aa4b13"
MINT = "#89efe0"


class Dialog(tk.Toplevel):
    """Keep window-owned worker polls out of Tcl after a dialog closes."""

    def __init__(self, *args, **kw):
        self.pending_timers = set()
        super().__init__(*args, **kw)

    def after(self, ms, func=None, *args):
        if func is None:
            return super().after(ms)

        def fire():
            self.pending_timers.discard(timer)
            func(*args)

        timer = super().after(ms, fire)
        self.pending_timers.add(timer)
        return timer

    def after_cancel(self, timer):
        self.pending_timers.discard(timer)
        return super().after_cancel(timer)

    def destroy(self):
        for timer in tuple(self.pending_timers):
            self.after_cancel(timer)
        super().destroy()
        self.dismiss = None


def dialog(parent, title, size=(800, 570), minimum=(610, 440)):
    window = Dialog(parent, bg=PAPER)
    window.title(f"ProxyCraft    /    {title}")
    window.transient(parent)
    w, h = size
    window.minsize(*minimum)
    window.geometry(
        f"{min(w, window.winfo_screenwidth() - 48)}x{min(h, window.winfo_screenheight() - 96)}"
    )

    def close():
        window.destroy()
        if parent.winfo_exists():
            parent.grab_set()

    window.dismiss = close
    window.bind("<Escape>", lambda event: window.dismiss())
    window.protocol("WM_DELETE_WINDOW", lambda: window.dismiss())
    window.grab_set()
    return window


def label(parent, title, size=10, *, color=INK, bold=False, **kw):
    return tk.Label(
        parent,
        text=title,
        bg=parent["bg"],
        fg=color,
        justify="left",
        anchor="w",
        font=("Segoe UI", size, "bold" if bold else "normal"),
        **kw,
    )


def action(parent, title, command, *, primary=False, compact=False, dark=False, **kw):
    bg = (MINT if primary else "#223f53") if dark else (TEAL if primary else SOFT)
    fg = (INK if primary else "white") if dark else ("white" if primary else INK)
    return tk.Button(
        parent,
        text=title,
        command=command,
        font=("Segoe UI", 9 if compact else 10, "bold"),
        fg=fg,
        bg=bg,
        bd=0,
        relief="flat",
        padx=8 if compact else 12,
        pady=5,
        cursor="hand2",
        activeforeground=INK,
        activebackground="#a6e6dc",
        **kw,
    )


def section(parent, *, bg="white", pad=12, side="top", bottom=False):
    container = tk.Frame(parent, bg=bg, padx=pad, pady=pad)
    container.pack(side="bottom" if bottom else side, fill="x")
    return container


def table(parent, columns, selectmode="extended", height=5):
    grid = ttk.Treeview(
        parent,
        columns=[c[0] for c in columns],
        show="headings",
        style="Cards.Treeview",
        selectmode=selectmode,
        height=height,
    )
    for key, title, width, expand in columns:
        grid.heading(key, text=title, anchor="w")
        grid.column(key, width=width, stretch=expand, minwidth=min(width, 60))
    scroll = ttk.Scrollbar(parent, orient="vertical", command=grid.yview)
    scroll.pack(side="right", fill="y")
    grid.configure(yscrollcommand=scroll.set)
    grid.pack(fill="both", expand=True)
    return grid


def error(parent, exc, title="ProxyCraft"):
    messagebox.showerror(title, tr(str(exc)) or type(exc).__name__, parent=parent)


def drop_zone(widget, callback):
    """TkDND is optional on systems that do not ship the native Tk extension."""
    try:
        from tkinterdnd2 import DND_FILES

        widget.drop_target_register(DND_FILES)

        def drop(event):
            try:
                callback(widget.tk.splitlist(event.data))
            except (OSError, ValueError, tk.TclError) as exc:
                error(widget.winfo_toplevel(), exc)
                return "refuse_drop"
            return "copy"

        widget.dnd_bind("<<Drop>>", drop)
        return True
    except (ImportError, RuntimeError, AttributeError, tk.TclError):
        return False


def changes_window(workspace, before, after, delta, *, accept=None, original=None):
    """A read-only audit until the user applies a refresh or explicitly prints changes."""
    ui = workspace.ui
    win = dialog(ui.win, t("Deck changes", "Deckänderungen"), (912, 648))
    top = section(win, bg=INK, pad=16)
    label(
        top,
        t("Review deck update", "Deckänderungen prüfen")
        if accept
        else t("Print queue", "Nachdruck"),
        16,
        color="white",
        bold=True,
    ).pack(anchor="w")
    summary = "     ·     ".join(
        f"{n} {name}"
        for n, name in [
            (len(delta.new), t("new", "neu")),
            (len(delta.changed), t("changed", "geändert")),
            (len(delta.removed), t("removed", "entfernt")),
            (len(delta.same), t("unchanged", "unverändert")),
        ]
    )
    label(top, summary, color=MINT, bold=True).pack(anchor="w", pady=(4, 0))
    buttons = section(win, bottom=True)
    action(buttons, t("Cancel", "Abbrechen"), win.dismiss).pack(side="left")

    def confirm():
        win.dismiss()
        if accept:
            accept()
        elif delta.due:
            ui.start(delta.due)

    action(
        buttons,
        t("Apply update", "Änderungen übernehmen")
        if accept
        else t("Print changes", "Änderungen drucken") + f"  ({len(delta.due)})",
        confirm,
        primary=True,
        state="normal" if accept or delta.due else "disabled",
    ).pack(side="right")
    if original:

        def reset():
            win.dismiss()
            original()

        action(
            buttons, t("Use incoming editions…", "Importausgaben prüfen …"), reset
        ).pack(side="right", padx=8)
    if not accept:

        def select():
            win.dismiss()
            ui.filter.set("")
            ui.table.selection_set(*map(str, delta.due))
            if delta.due:
                ui.table.see(str(delta.due[0]))

        action(buttons, t("Select changes", "Änderungen markieren"), select).pack(
            side="right", padx=8
        )
    info = section(win, bg=PAPER, pad=10)
    detail = (
        t(
            "Local artwork and locked printings are preserved. No files are removed.",
            "Lokale Motive und gesperrte Ausgaben bleiben erhalten. Keine Dateien werden gelöscht.",
        )
        if original
        else t(
            "Updates affect this project only.",
            "Änderungen gelten nur für dieses Projekt.",
        )
        if accept
        else t(
            "Only new or changed copies will be included. Confirm actual prints separately.",
            "Nur neue oder geänderte Exemplare werden ausgegeben. Gedruckte Karten separat bestätigen.",
        )
    )
    label(info, detail, 9, color=TEXT, wraplength=560).pack(side="left")
    all_rows = tk.BooleanVar(value=False)
    area = tk.Frame(win, bg="white")
    area.pack(fill="both", expand=True, padx=12, pady=(0, 12))
    grid = table(
        area,
        [
            ("state", t("Change", "Änderung"), 143, False),
            ("title", t("Card", "Karte"), 250, True),
            ("before", t("Previous", "Bisher"), 145, False),
            ("after", t("Current", "Aktuell"), 145, False),
        ],
    )
    grid.tag_configure("change", foreground=TEAL)
    grid.tag_configure("remove", foreground=DANGER)

    def fill():
        grid.delete(*grid.get_children())

        def add(category, a=None, b=None, tag="change"):
            version = b or a
            grid.insert(
                "",
                "end",
                values=(
                    category,
                    version.name,
                    a.edition.upper() if a else "–",
                    b.edition.upper() if b else "–",
                ),
                tags=(tag,),
            )

        for i in delta.new:
            add(t("New", "Neu"), None, after[i])
        for i, j in delta.changed:
            old, new = before[j], after[i]
            name = (
                t("Artwork", "Motiv")
                if new.illustration != old.illustration
                else (
                    t("Printing", "Ausgabe")
                    if old.edition != new.edition
                    else t("Design", "Gestaltung")
                )
            )
            add(name, old, new)
        for i in delta.removed:
            add(t("Removed", "Entfernt"), before[i], None, "remove")
        if all_rows.get() or not (delta.due or delta.removed):
            for i in delta.same:
                add(t("Unchanged", "Unverändert"), before[delta.links[i]], after[i], "")

    tk.Checkbutton(
        info,
        text=t("Show all", "Alle anzeigen"),
        variable=all_rows,
        bg=PAPER,
        command=fill,
    ).pack(side="right")
    fill()
    win.grid_view = grid
    win.confirm = confirm
    return win
