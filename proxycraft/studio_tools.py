"""Small tools shared by both languages of the sheet workspace."""

import tkinter as tk
from dataclasses import replace
from threading import Event
from tkinter import ttk

from proxycraft import __version__, render_cache
from proxycraft import notices as messagebox
from proxycraft import theme as skin
from proxycraft.catalog import face
from proxycraft.dialogs import (
    MINT,
    PAPER,
    TEAL,
    TEXT,
    action,
    dialog,
    error,
    label,
    section,
    table,
)
from proxycraft.i18n import t
from proxycraft.tokens import suggestions


def token_dialog(workspace):
    ui = workspace.ui
    if not ui.paths:
        return workspace.need_selection()
    w = dialog(ui.win, t("Related tokens", "Passende Spielsteine"), (960, 590))
    header = section(w, bg=skin.NAVY, pad=16)
    label(header, t("Tokens", "Spielsteine"), 16, bold=True, color=skin.INK).pack(
        side="left"
    )
    count = label(header, "", 10, bold=True, color=MINT)
    count.pack(side="right")
    controls = section(w, bottom=True)
    action(controls, t("Cancel", "Abbrechen"), lambda: w.dismiss()).pack(side="left")
    items = []

    def add():
        indices = list(map(int, grid.selection()))
        if not indices:
            return
        try:
            ui.add_matches(
                [
                    replace(
                        items[i].match,
                        spec=replace(items[i].match.spec, quantity=int(quantity.get())),
                    )
                    for i in sorted(indices)
                ]
            )
        except (ValueError, OSError) as exc:
            error(w, exc)
            return
        w.dismiss()

    apply = action(
        controls,
        t("Add selection", "Auswahl hinzufügen"),
        add,
        primary=True,
        state="disabled",
    )
    apply.pack(side="right")
    quantity = ttk.Spinbox(controls, from_=1, to=50, width=5, state="readonly")
    quantity.set("1")
    quantity.pack(side="right", padx=10)
    label(controls, t("Copies per token", "Kopien je Spielstein")).pack(side="right")
    note = label(
        w,
        t("Looking up token links…", "Token-Verknüpfungen werden geprüft …"),
        10,
        color=TEXT,
        wraplength=725,
    )
    note.pack(fill="x", padx=12, pady=10)
    panel = tk.Frame(w, bg=skin.PANEL)
    panel.pack(fill="both", expand=True, padx=12, pady=(0, 12))
    grid = table(
        panel,
        [
            ("card", "Token", 174, False),
            ("code", t("Edition", "Ausgabe"), 93, False),
            ("by", t("Created by", "Erzeugt durch"), 230, True),
            ("status", t("In project", "Im Projekt"), 108, False),
        ],
    )
    grid.bind(
        "<<TreeviewSelect>>",
        lambda _: apply.configure(state="normal" if grid.selection() else "disabled"),
    )
    cancel = Event()
    close = w.dismiss

    def dismiss():
        cancel.set()
        close()

    w.dismiss = dismiss
    task = ui.app.pool.submit(suggestions, workspace.rows(), cancel)

    def poll():
        if not task.done():
            w.after(75, poll)
            return
        if task.exception():
            note.configure(text=str(task.exception()))
            return
        data, failed = task.result()
        items.extend(data)
        for i, item in enumerate(data):
            c = face(item.match.card, item.match.side)
            name = item.match.spec.name + (
                "  " + c["power"] + "/" + c["toughness"]
                if "power" in c and "toughness" in c
                else ""
            )
            grid.insert(
                "",
                "end",
                iid=str(i),
                values=(
                    name,
                    item.match.spec.edition,
                    ", ".join(item.creators),
                    t("Yes", "Ja") if item.present else "–",
                ),
            )
            if not item.present:
                grid.selection_add(str(i))
        n = sum(not s.present for s in data)
        count.configure(
            text=t(
                f"{n} missing  ·  {len(data)} found",
                f"{n} fehlen  ·  {len(data)} gefunden",
            )
        )
        note.configure(
            text=(
                t(
                    "Missing types are preselected. Check abilities and quantities before printing.",
                    "Fehlende Typen sind markiert. Bitte Fähigkeiten und Mengen vor dem Druck prüfen.",
                )
                if data
                else t(
                    "No token links in the card data.",
                    "Keine Token-Verknüpfungen in den Kartendaten.",
                )
            )
            + (
                t("  Could not verify ", "  Offen · ") + ", ".join(failed[:5])
                if failed
                else ""
            )
        )

    w.after(50, poll)
    w.grid_view = grid
    w.apply = apply
    return w


def style_dialog(workspace):
    ui = workspace.ui
    w = dialog(ui.win, t("Deck style", "Deckstil"), (660, 400), (570, 370))
    head = section(w, bg=skin.NAVY)
    label(
        head,
        t("Apply to the deck", "Für das gesamte Deck"),
        15,
        bold=True,
        color=skin.INK,
    ).pack(anchor="w")
    body = section(w, bg=PAPER, pad=18)
    custom = tk.BooleanVar(value=workspace.modern.get())
    flavor = tk.BooleanVar(value=workspace.hide_flavor.get())
    for var, title, hint in [
        (
            custom,
            t("Use a consistent modern frame", "Einheitliche moderne Rahmen"),
            t(
                "Use the normal PSD where compatible. Keep the chosen printing and illustration.",
                "Wo möglich die moderne Standardvorlage benutzen. Ausgabe und gewähltes Motiv bleiben erhalten.",
            ),
        ),
        (
            flavor,
            t("Hide flavor text", "Flavortext ausblenden"),
            t(
                "Reflow the rules in compatible text boxes. Your original data stays intact.",
                "Regeln in geeigneten Textfeldern neu umbrechen. Der Originaltext bleibt im Projekt erhalten.",
            ),
        ),
    ]:
        skin.switch(
            body,
            variable=var,
            text=title,
        ).pack(anchor="w")
        label(body, hint, color=TEXT, wraplength=505).pack(
            anchor="w", padx=24, pady=(0, 13)
        )
    label(
        body,
        t(
            "For basic lands, select your favorites and use Design › Use matching basic lands.",
            "Für einheitliche Standardländer Favoriten markieren und Gestaltung › Standardländer vereinheitlichen wählen.",
        ),
        9,
        wraplength=510,
        color=TEAL,
    ).pack(anchor="w")

    def apply():
        workspace.checkpoint()
        workspace.modern.set(custom.get())
        workspace.hide_flavor.set(flavor.get())
        ui.refresh(keep=True)
        w.dismiss()

    bar = section(w, bottom=True)
    action(bar, t("Cancel", "Abbrechen"), w.dismiss).pack(side="left")
    action(bar, t("Apply", "Übernehmen"), apply, primary=True).pack(side="right")
    return w


def cache_dialog(workspace):
    n, size = render_cache.usage()
    title = t("Render cache", "Render-Cache")
    description = t(
        "Completed images and live type are reused when rendering again. Changing artwork, text or resolution triggers a new render. Removing these temporary layers will not delete your projects or exports.",
        "Bei erneuter Ausgabe werden fertige Bilder und Textebenen wiederverwendet. Nach Änderungen an Motiv, Text oder Auflösung startet ein neuer Render. Deine Projekte und Exporte bleiben beim Leeren erhalten.",
    )
    if messagebox.askyesno(
        title,
        f"{n}   ·   {size / 1024**2:,.1f} MiB   /   6 GiB\n\n"
        + description
        + "\n\n"
        + t("Clear cache?", "Cache leeren?"),
        parent=workspace.win,
    ):
        render_cache.trim(0)


def about(workspace):
    from proxycraft.engine import CLI

    messagebox.showinfo(
        "ProxyCraft",
        f"ProxyCraft {__version__}\nRadicalRoc   ·   MPL-2.0\n\n"
        + t(
            "Independent desktop print studio based on Investigamer/Proxyshop. Uses card data from Scryfall.",
            "Eigenständiges Druckstudio auf Basis von Investigamer/Proxyshop. Verwendet Kartendaten von Scryfall.",
        )
        + f"\n\nPhotoCraft CLI\n{CLI}\n\ngithub.com/RadicalRoc/ProxyCraft",
        parent=workspace.win,
    )


def quick_start(workspace):
    w = dialog(workspace.win, t("Quick start", "Kurzanleitung"), (720, 580), (580, 520))
    header = section(w, bg=skin.NAVY, pad=16)
    skin.brand(header)
    label(
        header, t("Quick start", "Kurzanleitung"), 12, color=skin.MINT, bold=True
    ).pack(side="left")
    bar = section(w, bottom=True)
    action(bar, t("Close", "Schließen"), w.dismiss, primary=True).pack(side="right")
    panel = section(w, pad=16)
    for title, desc in [
        (
            t("1    Import", "1    Importieren"),
            t(
                "Paste an Archidekt or Moxfield link, import text or add one card. For private decks, export a text list with set and collector number.",
                "Decklink einfügen, Textliste importieren oder einzelne Karten hinzufügen. Bei privaten Decks die Textliste mit Set und Sammlernummer exportieren.",
            ),
        ),
        (
            t("2    Arrange", "2    Anordnen"),
            t(
                "Drag cards to move or swap them. Ctrl and the wheel zoom the sheet. Use F6 to compare a printing and its render.",
                "Karten ziehen oder tauschen. Strg und Mausrad zoomen den Bogen. Mit F6 Original und Neusatz vergleichen.",
            ),
        ),
        (
            t("3    Print", "3    Drucken"),
            t(
                "Choose your preset, export the sheet or use Ctrl+P for selected cards. Print portrait A4 at 100%. For duplex, flip on the long edge.",
                "Profil wählen und den Bogen exportieren. Strg+P erstellt eine PDF der Auswahl. A4 hochkant bei 100 % drucken. Bei Wendekarten über die lange Kante wenden.",
            ),
        ),
        (
            t("4    Update", "4    Aktualisieren"),
            t(
                "Confirm completed prints in Print and save with Ctrl+S. Update your deck with Ctrl+R and export changes only.",
                "Gedruckte Exemplare unter Druck bestätigen und mit Strg+S speichern. Strg+R aktualisiert das Deck. Über Änderungen nur neue Karten exportieren.",
            ),
        ),
    ]:
        label(panel, title, 11, color=TEAL, bold=True).pack(anchor="w")
        label(panel, desc, 10, color=TEXT, wraplength=535).pack(
            anchor="w", pady=(0, 12)
        )
    return w
