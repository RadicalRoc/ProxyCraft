"""Read-only, cancellable source and layout inspection before an A4 job."""

import os
import tkinter as tk
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import filedialog, ttk

from PIL import Image, ImageOps

from proxycraft import notices as messagebox
from proxycraft import theme as skin
from proxycraft.batch import modal, paired_face
from proxycraft.catalog import face, locate
from proxycraft.engine import special_layout
from proxycraft.fullart import footer
from proxycraft.i18n import t, tr
from proxycraft.quality import (
    LIBRARY,
    auto_needed,
    native_ppi,
    printer_transform,
    select,
)
from proxycraft.sources import PROVIDERS


def inspect_face(entry, opt):
    from proxycraft.style import apply_style

    entry = apply_style(entry, opt)
    if not entry.card or (entry.direct and opt.mode != "force"):
        return (
            "Prüfen" if opt.mode == "force" else "Direkt",
            entry.path.stem,
            "–",
            "–",
            "–",
            "Edition wählen" if opt.mode == "force" else "Bestand",
        )
    card = face(entry.card, entry.side)
    name = card["name"]
    label = f"{name} · {card.get('set', '').upper()} {card.get('collector_number', '')}"
    template = locate(card, opt.templates)
    extracted = None
    with TemporaryDirectory() as temp:
        dest = Path(temp)
        if template:
            layout = "PSD · Text"
        else:
            alternate, result = special_layout(
                card, entry.art, dest, opt.templates, opt.standard_frames
            )
            if alternate:
                layout = "Standardrahmen · Text"
            else:
                plan, extracted, window = result
                layout = (
                    "Text + Fußzeile" if footer(card, plan) else "Text · Rasterdetails"
                )
                if not window:
                    return ("Full Art", label, "Rahmen + Motiv", "–", "–", layout)
        if entry.art:
            with Image.open(entry.art) as own:
                size = ImageOps.exif_transpose(own).size
            source = "Eigene Datei"
        else:
            img, source = select(card, opt.online, extracted)
            size = img.size
        if card.get("_crop"):
            from proxycraft.style import checked_crop

            x, y, r, b = checked_crop(card["_crop"])
            size = round(size[0] * (r - x)), round(size[1] * (b - y))
        ai = opt.upscale
        if ai == "auto":
            ai = (
                "2x"
                if auto_needed(size, opt.dpi) and size[0] * size[1] * 16 <= 85000000
                else "off"
            )
        # A composite includes parts of the lower-resolution reference.
        if " · Teilmotiv " in source:
            rating = "Teil"
        else:
            rating = (
                "Hoch"
                if native_ppi(size) >= 600
                else "Mittel"
                if native_ppi(size) >= 400
                else "Klein"
            )
        return (
            rating,
            label,
            source,
            f"{size[0]} × {size[1]} · {native_ppi(size)} ppi",
            {"off": "–", "2x": "2×", "4x": "4×"}[ai],
            layout,
        )


def quality_window(parent):
    from proxycraft.batch_ui import TEAL, button, text

    win = tk.Toplevel(parent.win, bg=skin.PANEL)
    win.title(t("ProxyCraft   /   Image quality", "ProxyCraft   /   Bildqualität"))
    win.geometry(
        f"{min(1140, win.winfo_screenwidth() - 60)}x{min(720, win.winfo_screenheight() - 90)}"
    )
    win.minsize(890, 510)
    win.transient(parent.win)
    win.grab_set()

    def row(bg=skin.PANEL):
        area = tk.Frame(win, bg=bg, padx=16, pady=7)
        area.pack(fill="x")
        return area

    head = row(skin.NAVY)
    text(head, t("Image quality", "Bildqualität"), 16, True, skin.INK).pack(side="left")

    def close():
        win.destroy()
        parent.win.grab_set()

    win.protocol("WM_DELETE_WINDOW", close)
    button(head, t("Back to sheets", "Zurück zum Bogen"), close).pack(side="right")
    controls = row()

    def open_library():
        LIBRARY.mkdir(parents=True, exist_ok=True)
        os.startfile(LIBRARY)

    button(controls, t("Local artwork…", "Lokale Motive …"), open_library).pack(
        side="right"
    )
    for title, var in [
        (
            t("Check additional image sources", "Zusätzliche Bildquellen prüfen"),
            parent.app.online,
        ),
        (
            t("Sharpen artwork only", "Nur Illustration nachschärfen"),
            parent.app.sharpen,
        ),
    ]:
        skin.switch(
            controls,
            text=title,
            variable=var,
            command=lambda: restart(),
        ).pack(side="left", padx=4)
    text(
        row(),
        t(
            "Searches use public card IDs and titles. Your local images stay on this PC.",
            "Online werden öffentliche Karten-IDs und Kartentitel abgefragt. Lokale Bilder bleiben auf diesem PC.",
        ),
        9,
        fg=TEAL,
    ).pack(anchor="w")
    setting = row(skin.PAPER)
    profile = text(setting, "", 9, True, TEAL)

    def update():
        profile.configure(
            text=(
                t("RGB printer profile · ", "RGB-Druckerprofil · ")
                + parent.profile.name[:43]
                + t(" · Vinyl off", " · Vinyl aus")
                if parent.profile
                else t(
                    "Use sheet settings · no ICC profile",
                    "Farben wie im Druckbogen · kein ICC-Profil",
                )
            )
        )

    def clear():
        parent.profile = None
        update()

    def choose():
        name = filedialog.askopenfilename(
            parent=win,
            title=t("Measured RGB printer profile", "Gemessenes RGB-Druckerprofil"),
            filetypes=[("ICC / ICM", "*.icc *.icm")],
        )
        if not name:
            return
        try:
            printer_transform(name)
        except Exception as exc:
            messagebox.showerror(
                t("Printer profile", "Druckerprofil"), tr(str(exc)), parent=win
            )
            return
        if messagebox.askokcancel(
            t("Colour in the print PDF", "Farbmanagement im Druck-PDF"),
            t(
                "Requires re-rendering every card. Vinyl will be turned off. Disable extra colour adjustments in your print dialog and driver. Use this profile?",
                "Nur für den vollständigen Neusatz. Vinyl wird deaktiviert. Zusätzliche Farbkorrektur im Druckdialog und Treiber ausschalten. Profil verwenden?",
            ),
            parent=win,
        ):
            parent.profile = Path(name)
            parent.vinyl.set(False)
            update()

    button(setting, t("Load ICC…", "ICC laden …"), choose).pack(side="left")
    button(setting, t("Remove", "Entfernen"), clear).pack(side="left", padx=6)
    profile.pack(side="left", padx=5)
    update()
    state = row()
    note = text(state, "", 10, True, TEAL)
    button(state, t("Check again", "Erneut prüfen"), lambda: restart()).pack(
        side="right"
    )
    note.pack(side="left")
    text(
        row(),
        t(
            "Estimated before upscaling for standard frames · High from 600 ppi, medium from 400 ppi. Partial images use the printing for the edges.",
            "Vor KI-Skalierung im Standardfenster · Hoch ab 600 ppi, Mittel ab 400 ppi. Bei Teilmotiven stammen die Ränder aus der Druckvorlage.",
        ),
        9,
    ).pack(anchor="w")
    area = tk.Frame(win, bg=skin.PANEL, padx=16, pady=8)
    area.pack(fill="both", expand=True)
    titles = [
        "Nr.",
        "Qualität",
        "Karte und Edition",
        "Bildquelle",
        "Pixel",
        "KI",
        "Geplanter Satz",
    ]
    table = ttk.Treeview(area, columns=titles, show="headings", selectmode="browse")
    scroll = ttk.Scrollbar(area, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    table.pack(fill="both", expand=True)
    for title, width in zip(titles, [45, 78, 275, 201, 158, 43, 141]):
        table.heading(title, text=tr(title), anchor="w")
        table.column(
            title,
            width=width,
            minwidth=38,
            stretch=title in ("Karte und Edition", "Bildquelle"),
            anchor="w",
        )
    for level, color in [
        ("Hoch", TEAL),
        ("Teil", "#8ed6ff"),
        ("Mittel", skin.GOLD),
        ("Klein", skin.DANGER),
        ("Prüfen", "#ff907f"),
    ]:
        table.tag_configure(level, foreground=color)
    indexes = {}

    def jump(event):
        key = table.identify_row(event.y)
        if key in indexes:
            i = indexes[key]
            close()
            parent.filter.set("")
            parent.go_to(i)
            parent.edit(i)

    table.bind("<Double-1>", jump)
    version = 0

    def restart():
        nonlocal version
        version += 1
        current = version
        table.delete(*table.get_children())
        indexes.clear()
        opt = parent.options()
        counts = {"Hoch": 0, "Klein": 0, "Teil": 0, "Prüfen": 0, "Online": 0}

        def step(i=0, side=0):
            if current != version:
                return
            if i >= len(parent.paths):
                note.configure(
                    text=t(
                        f"{len(indexes)} faces   ·   {counts['Online']} larger images, {counts['Teil']} partial   ·   {counts['Hoch']} high   ·   {counts['Klein']} low   ·   {counts['Prüfen']} to review",
                        f"{len(indexes)} Seiten   ·   {counts['Online']} größere Motive, davon {counts['Teil']} teilweise   ·   {counts['Hoch']} hoch   ·   {counts['Klein']} klein   ·   {counts['Prüfen']} offen",
                    )
                )
                return
            entry = parent.choices.get(i) or parent.entries.get(i)
            if not entry and i not in parent.errors:
                note.configure(
                    text=t(
                        f"Finding printings   ·   {i + 1} / {len(parent.paths)}",
                        f"Editionen werden ermittelt   ·   {i + 1} / {len(parent.paths)}",
                    )
                )
                win.after(180, lambda: step(i, side))
                return
            duplex = opt.duplex and modal(entry)
            if duplex:
                entry = paired_face(entry, side)
            task = parent.app.pool.submit(inspect_face, entry, opt) if entry else None
            note.configure(
                text=t(
                    f"Checking source   ·   {i + 1} / {len(parent.paths)}   ·   {counts['Online']} larger online images",
                    f"Prüfe Bildquelle   ·   {i + 1} / {len(parent.paths)}   ·   {counts['Online']} größere Online-Motive",
                )
            )

            def poll():
                if current != version:
                    return
                if task and not task.done():
                    win.after(75, poll)
                    return
                try:
                    if not task:
                        raise ValueError(parent.errors.get(i, "Edition prüfen"))
                    values = task.result()
                except Exception as exc:
                    values = (
                        "Prüfen",
                        parent.paths[i].stem,
                        tr(str(exc))[:65],
                        "–",
                        "–",
                        "Edition prüfen",
                    )
                level = values[0]
                if level in counts:
                    counts[level] += 1
                if values[2].split(" · ", 1)[0] in PROVIDERS:
                    counts["Online"] += 1
                number = f"{i + 1}" + (("b" if side else "a") if duplex else "")
                display = [tr(v) if j in (0, 2, 5) else v for j, v in enumerate(values)]
                key = table.insert("", "end", values=(number, *display), tags=(level,))
                indexes[key] = i
                if duplex and not side:
                    step(i, 1)
                else:
                    step(i + 1)

            win.after(30, poll)

        step()

    restart()
