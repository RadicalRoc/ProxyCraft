"""Opt-in update checks. Installation always requires an explicit user action."""

import os
import queue
import sys
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import ttk

from proxycraft import __version__, updates
from proxycraft import notices as messagebox
from proxycraft import theme as skin
from proxycraft.dialogs import (
    DANGER,
    MINT,
    TEAL,
    TEXT,
    action,
    dialog,
    error,
    label,
    section,
)
from proxycraft.i18n import t
from proxycraft.media import read_json, write_json


def _settings(ws):
    values = read_json(ws.root / "updates.json", {})
    if not isinstance(values, dict):
        values = {}
    last = values.get("last")
    return {
        "automatic": values.get("automatic") is True,
        "last": last if type(last) in (float, int) else 0,
    }


def automatic(ws):
    data = _settings(ws)
    if not data["automatic"] or 0 <= time.time() - data["last"] < 86400:
        return
    try:
        write_json(ws.root / "updates.json", dict(data, last=time.time()))
    except OSError:
        return
    task = ws.ui.app.pool.submit(updates.latest)

    def done():
        if not task.done():
            ws.win.after(400, done)
        elif not task.cancelled() and not task.exception() and task.result().newer:
            # Never interrupt an export, project edit or other active dialog.
            info = task.result()
            ws.info.configure(
                text=t("Update ", "Update ") + info.version + " ›", cursor="hand2"
            )
            ws.info.bind("<Button-1>", lambda e: ws.safe(lambda: check(ws, info)))

    ws.win.after(350, done)


def check(ws, info=None):
    win = dialog(ws.win, t("Updates", "Updates"), (650, 428), (575, 394))
    top = section(win, bg=skin.NAVY, pad=16)
    label(top, "ProxyCraft", 16, bold=True, color=skin.INK).pack(side="left")
    label(top, "v" + __version__, 11, bold=True, color=MINT).pack(side="right")
    controls = section(win, bottom=True)
    dismiss = action(controls, t("Close", "Schließen"), lambda: win.dismiss())
    dismiss.pack(side="left")
    labeltext = label(
        win,
        t("Checking GitHub…", "GitHub wird geprüft …"),
        12,
        bold=True,
        wraplength=552,
    )
    labeltext.pack(anchor="w", padx=16, pady=(14, 6))
    summary = label(win, "", 10, color=TEXT, wraplength=544)
    summary.pack(anchor="w", padx=16)
    bar = ttk.Progressbar(win, mode="indeterminate")
    bar.pack(fill="x", padx=18, pady=8)
    bar.start()
    auto = tk.BooleanVar(value=_settings(ws)["automatic"])

    def toggle():
        try:
            write_json(
                ws.root / "updates.json", dict(_settings(ws), automatic=auto.get())
            )
        except OSError as exc:
            auto.set(not auto.get())
            error(win, exc)

    skin.switch(
        win,
        variable=auto,
        command=toggle,
        text=t(
            "Automatically check GitHub once a day on startup",
            "Beim Start einmal täglich automatisch auf GitHub prüfen",
        ),
    ).pack(anchor="w", padx=14, pady=4)
    label(
        win,
        t(
            "Only the public release is queried. No project data is sent.",
            "Die Abfrage betrifft nur das öffentliche Release. Projektdaten bleiben lokal.",
        ),
        9,
        color=TEXT,
        wraplength=535,
    ).pack(anchor="w", padx=17)
    link = action(
        controls,
        t("Release notes", "Versionshinweise"),
        lambda: webbrowser.open(updates.RELEASES),
    )
    link.pack(side="left", padx=8)
    busy = False
    close = win.dismiss

    def safe_close():
        if busy:
            win.bell()
        else:
            close()

    win.dismiss = safe_close
    if getattr(sys, "frozen", False) and os.name == "nt":

        def desktop():
            if not messagebox.askyesno(
                "ProxyCraft",
                t(
                    "Create or replace the ProxyCraft desktop shortcut for this folder?",
                    "Desktop-Verknüpfung für diesen ProxyCraft-Ordner anlegen oder ersetzen?",
                ),
                parent=win,
            ):
                return
            try:
                updates.shortcut(Path(sys.executable), ws.ui.app.folder)
                summary.configure(text=t("Shortcut saved.", "Verknüpfung gespeichert."))
            except Exception as exc:
                error(win, exc)

        action(
            win,
            t("Create desktop shortcut", "Desktop-Verknüpfung erstellen"),
            desktop,
            compact=True,
        ).pack(anchor="w", padx=16, pady=6)

    def failed(exc):
        labeltext.configure(
            text=t("Update unavailable", "Update nicht verfügbar"), fg=DANGER
        )
        summary.configure(text=str(exc)[:204])

    def ready(item):
        bar.stop()
        bar.configure(mode="determinate", value=100)
        link.configure(command=lambda: webbrowser.open(item.notes))
        if not item.newer:
            labeltext.configure(
                text=t("You’re up to date.", "ProxyCraft ist aktuell."), fg=TEAL
            )
            summary.configure(
                text=t("Latest version on GitHub", "Aktuelle Version auf GitHub")
                + "   ·   "
                + item.version
            )
            return
        labeltext.configure(
            text=t("Available", "Verfügbar")
            + "    "
            + item.version
            + f"   ·   {item.size / 1024**2:.1f} MB",
            fg=TEAL,
        )
        summary.configure(
            text=t(
                "Installs a verified Windows x64 package alongside this version and updates the desktop shortcut. Your projects and any Git checkout stay in place.",
                "Installiert das geprüfte Windows-x64-Paket neben dieser Version und aktualisiert die Desktop-Verknüpfung. Projekte und Git-Arbeitskopie bleiben erhalten.",
            )
        )
        if os.name != "nt":
            return
        button = action(
            controls,
            t("Install…", "Installieren …"),
            lambda: install(item, button),
            primary=True,
        )
        button.pack(side="right")

    def install(item, button):
        nonlocal busy
        if not messagebox.askyesno(
            "ProxyCraft",
            t(
                f"Download and install {item.version} for this user and update the desktop shortcut?",
                f"{item.version} herunterladen, für diesen Benutzer installieren und die Desktop-Verknüpfung aktualisieren?",
            ),
            parent=win,
        ):
            return
        busy = True
        dismiss.configure(state="disabled")
        button.configure(state="disabled")
        progress = queue.Queue()
        bar.configure(value=0)
        labeltext.configure(
            text=t("Downloading and verifying…", "Paket laden und prüfen …")
        )

        def work():
            exe = updates.install(item, progress=progress.put)
            return exe

        job = ws.ui.app.pool.submit(work)

        def done():
            nonlocal busy
            while not progress.empty():
                bar.configure(value=100 * progress.get())
            if not job.done():
                win.after(100, done)
                return
            busy = False
            dismiss.configure(state="normal")
            if job.exception():
                failed(job.exception())
                button.configure(state="normal")
                return
            exe = job.result()
            try:
                updates.shortcut(exe, ws.ui.app.folder)
            except Exception as exc:
                error(win, exc)
            labeltext.configure(
                text=t("Installed", "Installiert") + "    " + item.version
            )
            summary.configure(text=str(exe))

            def restart():
                if not ws.discard():
                    return
                try:
                    updates.launch(
                        exe, ws.ui.app.folder, ws.file if not ws.dirty else None
                    )
                except OSError as exc:
                    error(win, exc)
                    return
                close()
                ws.ui.close()

            button.configure(
                text=t("Open update", "Update öffnen"), state="normal", command=restart
            )

        win.after(100, done)

    if info is not None:
        ready(info)
    else:
        task = ws.ui.app.pool.submit(updates.latest)

        def poll():
            if not task.done():
                win.after(100, poll)
                return
            if task.exception():
                bar.stop()
                failed(task.exception())
                return
            ready(task.result())

        win.after(100, poll)
    return win
