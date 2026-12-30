"""Modal confirmations and slot selection using the same type as the editor."""

import re
import tkinter as tk
from tkinter import ttk

from proxycraft import theme
from proxycraft.i18n import t
from proxycraft.icons import icon


class Modal:
    def __init__(self, parent, title, symbol, color):
        parent = self.parent = parent.winfo_toplevel()
        self.previous = parent.grab_current()
        self.focus = parent.focus_get()
        self.result = None
        win = self.win = tk.Toplevel(parent, bg=theme.PAPER)
        win.withdraw()
        win.title(
            "ProxyCraft" if title == "ProxyCraft" else f"ProxyCraft   /   {title}"
        )
        if parent.winfo_viewable():
            win.transient(parent)
        win.resizable(False, False)
        head = tk.Frame(win, bg=theme.NAVY, padx=19, pady=14)
        head.pack(fill="x")
        tk.Label(head, image=icon(head, symbol, color, 23), bg=theme.NAVY).pack(
            side="left"
        )
        tk.Label(
            head,
            text=title,
            bg=theme.NAVY,
            fg=theme.INK,
            font=theme.heading(19),
            wraplength=390,
            justify="left",
        ).pack(side="left", padx=(10, 0))
        self.foot = tk.Frame(win, bg=theme.PANEL, padx=14, pady=12)
        self.foot.pack(side="bottom", fill="x")
        self.content = tk.Frame(win, bg=theme.PAPER, padx=20, pady=18)
        self.content.pack(fill="both", expand=True)

    def done(self, value):
        self.result = value
        self.win.destroy()

    def wait(self, focus, escape=None, accept=None):
        win = self.win

        def enter(event):
            if isinstance(event.widget, ttk.Button):
                event.widget.invoke()
            elif accept:
                accept()
            else:
                focus.invoke()
            return "break"

        win.protocol("WM_DELETE_WINDOW", lambda: self.done(escape))
        win.bind("<Escape>", lambda event: self.done(escape))
        win.bind("<Return>", enter)
        win.bind("<KP_Enter>", enter)
        self.parent.update_idletasks()
        # Tk's placement helper uses the desktop work area and the owner.
        win.tk.call("tk::PlaceWindow", win, "widget", self.parent)
        try:
            win.grab_set()
            focus.focus_set()
            self.parent.wait_window(win)
        finally:
            if self.previous and self.previous.winfo_exists():
                self.previous.grab_set()
            if self.focus and self.focus.winfo_exists():
                self.focus.focus_set()
        return self.result


def error_text(message):
    """Keep the original renderer error available for copying with Ctrl+C."""
    if not isinstance(message, str):
        return message
    match = re.search(
        r"doc\.open\s*/\s*PSD import needs an estimated (\d{1,18}) bytes of pixel memory"
        r"(?: \(soft limit (\d{1,18}) bytes, hard limit \d{1,18} bytes\); explicit approval required"
        r"|; limit is (\d{1,18}) bytes[^\n]*)",
        message,
    )
    if not match:
        return message
    need, soft, hard = match.groups()
    needed = (int(need) + 2**20 - 1) // 2**20
    available = int(soft or hard) // 2**20
    hint = t(
        f"PhotoCraft needs about {needed} MiB to open the PSD template. "
        f"The current automatic import limit is {available} MiB.\n\n"
        "Free up memory and try again. Changing the print resolution will not shrink the template.\n\n"
        "Press Ctrl+C to copy the technical details.",
        f"PhotoCraft benötigt zum Öffnen der PSD-Vorlage etwa {needed} MiB. "
        f"Die aktuelle Grenze für den automatischen Import liegt bei {available} MiB.\n\n"
        "Gib Arbeitsspeicher frei und versuche es erneut. Eine niedrigere Druckauflösung verkleinert die Vorlage nicht.\n\n"
        "Mit Strg+C kopierst du die technischen Details.",
    )
    return message[: match.start()] + hint + message[match.end() :]


def _notice(title, message, parent, kind):
    question = kind in {"yesno", "yesnocancel", "okcancel"}
    symbol, color = {
        "error": ("warning", theme.DANGER),
        "warning": ("warning", theme.GOLD),
        "info": ("info", theme.TEAL),
    }.get(kind, ("help", theme.TEAL))
    modal = Modal(parent, title, symbol, color)
    content = modal.content
    display = error_text(message) if kind == "error" else message
    label = tk.Label(
        content,
        text=display,
        wraplength=430,
        justify="left",
        anchor="w",
        fg=theme.BODY,
        bg=theme.PAPER,
        font=theme.body(17),
    )
    label.pack(fill="x")
    if label.winfo_reqheight() > min(280, modal.win.winfo_screenheight() // 3):
        label.destroy()
        body = tk.Text(
            content,
            width=50,
            height=11,
            bg=theme.PAPER,
            fg=theme.BODY,
            font=theme.body(16),
            wrap="word",
            relief="flat",
            highlightthickness=0,
        )
        bar = ttk.Scrollbar(content, command=body.yview)
        body.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        body.pack(fill="both", expand=True)
        body.insert("1.0", display)
        body.configure(state="disabled")

    def copy(event):
        modal.win.clipboard_clear()
        modal.win.clipboard_append(str(title) + "\n\n" + str(message))
        return "break"

    modal.win.bind("<Control-c>", copy)
    confirm = t("Yes", "Ja") if kind.startswith("yes") else "OK"
    primary = theme.command(
        modal.foot, confirm, lambda: modal.done(True), role="Primary", width=9
    )
    primary.pack(side="right", padx=(8, 0))
    focus = primary
    if kind.startswith("yes"):
        focus = theme.command(
            modal.foot, t("No", "Nein"), lambda: modal.done(False), width=9
        )
        focus.pack(side="right")
    escape = None if kind == "yesnocancel" else False
    if kind.endswith("cancel"):
        focus = theme.command(
            modal.foot, t("Cancel", "Abbrechen"), lambda: modal.done(escape)
        )
        focus.pack(side="left")
    answer = modal.wait(focus, escape)
    return answer if question else "ok"


def showerror(title, message, *, parent):
    return _notice(title, message, parent, "error")


def showwarning(title, message, *, parent):
    return _notice(title, message, parent, "warning")


def showinfo(title, message, *, parent):
    return _notice(title, message, parent, "info")


def askyesno(title, message, *, parent):
    return _notice(title, message, parent, "yesno")


def askokcancel(title, message, *, parent):
    return _notice(title, message, parent, "okcancel")


def askyesnocancel(title, message, *, parent):
    return _notice(title, message, parent, "yesnocancel")


def choose_position(parent, name, placed, index):
    """Use physical front sheets within the card's single- or double-sided group."""
    duplex, initial = placed[index]
    occupied = {pos for group, pos in placed if group == duplex}
    last = max(occupied) // 9 + 2
    modal = Modal(parent, t("Place card", "Karte platzieren"), "layout", theme.TEAL)
    content = modal.content
    tk.Label(
        content,
        text=name,
        fg=theme.INK,
        bg=theme.PAPER,
        font=theme.heading(17),
        wraplength=365,
    ).pack(pady=(0, 12))
    top = tk.Frame(content, bg=theme.PAPER)
    top.pack(fill="x")
    kind = t("Duplex front", "Duplex-Vorderseite") if duplex else t("Sheet", "Bogen")
    tk.Label(top, text=kind, bg=theme.PAPER, fg=theme.BODY, font=theme.body()).pack(
        side="left"
    )
    number = tk.StringVar(content, str(initial // 9 + 1))
    field = ttk.Spinbox(top, textvariable=number, from_=1, to=last, width=6)
    field.pack(side="right")
    grid = tk.Frame(content, bg=theme.NAVY, padx=6, pady=6)
    grid.pack(pady=12)
    note = tk.Label(
        content,
        text="",
        bg=theme.PAPER,
        fg=theme.TEXT,
        font=theme.body(15),
        wraplength=318,
        height=2,
        width=38,
    )
    note.pack()
    buttons = []
    slot = initial % 9

    def position():
        try:
            page = int(number.get())
            if 1 <= page <= last:
                return (page - 1) * 9 + slot
        except ValueError:
            pass
        return None

    def select(pos=None, *_):
        nonlocal slot
        if isinstance(pos, int):
            slot = pos
        dest = position()
        if dest is None:
            hint = t(
                f"Choose a sheet from 1 to {last}.",
                f"Bogen zwischen 1 und {last} wählen.",
            )
        elif dest == initial:
            hint = t(
                "Choose a slot on the front of the sheet.",
                "Platz auf der Vorderseite auswählen.",
            )
        elif dest in occupied:
            hint = t(
                "These two cards will swap places.",
                "Die beiden Karten tauschen ihre Plätze.",
            )
        else:
            hint = t("This slot is free.", "Dieser Platz ist frei.")
        note.configure(text=hint, fg=theme.TEXT if dest is not None else theme.DANGER)
        for i, button in enumerate(buttons):
            used = dest is not None and dest - slot + i in occupied
            button.configure(
                style=("Primary." if i == slot else "Highlight." if used else "")
                + "TButton"
            )
        apply.configure(state="disabled" if dest is None else "normal")

    def commit():
        if position() is not None:
            modal.done(position())

    for i in range(9):
        cell = theme.command(grid, str(i + 1), lambda i=i: select(i), width=5)
        cell.grid(row=i // 3, column=i % 3, ipady=10, padx=3, pady=3)
        buttons.append(cell)
    apply = theme.command(modal.foot, t("Place", "Platzieren"), commit, role="Primary")
    apply.pack(side="right")
    theme.command(modal.foot, t("Cancel", "Abbrechen"), lambda: modal.done(None)).pack(
        side="left"
    )
    trace = number.trace_add("write", select)
    select()
    try:
        return modal.wait(field, accept=commit)
    finally:
        number.trace_remove("write", trace)
