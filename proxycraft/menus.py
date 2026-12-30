"""Keyboard-accessible in-window menus, including the native workspace's context actions."""

import tkinter as tk
from dataclasses import dataclass

from proxycraft import theme as ui
from proxycraft.i18n import current, t
from proxycraft.icons import icon


@dataclass(frozen=True)
class Item:
    title: str
    run: object = None
    key: str = ""
    nested: object = None


class Menu:
    """Menu descriptions can be built before the window is mapped."""

    def __init__(self, postcommand=None):
        self.items = []
        self.before = postcommand

    def add_command(self, *, label, command=None, accelerator="", state="normal"):
        self.items.append(
            Item(label, command if state == "normal" else None, accelerator)
        )

    def add_cascade(self, *, label, menu):
        self.items.append(Item(label, nested=menu))

    def add_separator(self):
        self.items.append(None)

    def delete(self, start, end):
        self.items.clear()


class Menus(Menu):
    def __init__(self, window):
        super().__init__()
        self.win = window
        self.popup = None
        self.anchor = None
        self.focus = None
        self.buttons = []
        self.rows = []
        self.active = None
        self.parent_menu = None
        window.bind("<ButtonPress-1>", self.outside, add="+")
        window.bind("<ButtonPress-3>", self.outside, add="+")
        window.bind("<F10>", self.keyboard, add="+")
        window.bind("<Configure>", self.resized, add="+")
        window.bind("<FocusOut>", self.lose_focus, add="+")

    def resized(self, event):
        if (
            event.widget is self.win
            and self.popup
            and self.bounds != (self.win.winfo_width(), self.win.winfo_height())
        ):
            self.close()

    def lose_focus(self, event):
        if self.popup and event.widget is self.popup:
            self.close(restore=False)

    def attach(self, parent, end):
        for j, entry in enumerate(self.items):
            lang = entry.title == "Language / Sprache"
            btn = ui.command(
                end if lang else parent,
                current().upper() if lang else entry.title,
                lambda index=j: self.toggle(index),
                symbol="globe" if lang else None,
                tip=entry.title if lang else None,
                role="Tool",
            )
            if not lang:
                btn.configure(
                    image=icon(btn, "down", ui.DIM, 13),
                    compound="right",
                    text=entry.title + " ",
                )
            btn.pack(side="left", padx=1)
            btn.bind("<Down>", lambda e, k=j: self.keyboard(e, k))
            self.buttons.append(btn)

    def keyboard(self, event=None, index=0):
        self.toggle(index)
        return "break"

    def toggle(self, index):
        anchor = self.buttons[index]
        if self.popup and self.anchor is anchor:
            self.close()
            return
        self.open(
            self.items[index].nested,
            anchor.winfo_rootx() - self.win.winfo_rootx(),
            anchor.winfo_rooty() - self.win.winfo_rooty() + anchor.winfo_height() + 6,
            anchor=anchor,
        )

    def outside(self, event):
        if not self.popup:
            return
        if (
            str(event.widget).startswith(str(self.popup) + ".")
            or event.widget is self.popup
        ):
            return
        if event.widget is self.anchor and event.num == 1:
            return
        self.close(restore=False)

    def close(self, restore=True):
        if self.popup:
            frame, self.popup = self.popup, None
            frame.destroy()
        if self.anchor:
            self.anchor.configure(style="Tool.TButton")
        self.anchor = None
        self.rows.clear()
        if restore and self.focus and self.focus.winfo_exists():
            self.focus.focus_set()
        self.focus = None

    def open(self, menu, x, y, *, anchor=None, parent=None):
        restore = self.focus or self.win.focus_get()
        self.close(restore=False)
        self.focus = restore
        self.anchor = anchor
        if anchor:
            anchor.configure(style="Highlight.TButton")
        self.parent_menu = parent
        self.pos = x, y
        self.menu = menu
        if menu.before:
            menu.before()
        group = self.popup = tk.Frame(
            self.win,
            bg=ui.PANEL,
            highlightthickness=1,
            highlightbackground=ui.EDGE,
            padx=4,
            pady=4,
            takefocus=True,
        )
        self.active = None
        if parent:
            self.row(Item(t("Back", "Zurück"), self.back), back=True)
            self.line()
        for item in menu.items:
            if item:
                self.row(item)
            else:
                self.line()
        self.bounds = self.win.winfo_width(), self.win.winfo_height()
        group.update_idletasks()
        if self.popup is not group:
            return
        w = min(self.bounds[0] - 16, max(227, group.winfo_reqwidth()))
        h = group.winfo_reqheight()
        group.place(
            x=max(8, min(x, self.bounds[0] - w - 8)),
            y=max(8, min(y, self.bounds[1] - h - 8)),
            width=w,
        )
        group.lift()
        group.bind("<KeyPress>", self.key)
        group.focus_set()
        self.move(1)

    def line(self):
        tk.Frame(self.popup, bg=ui.EDGE, height=1).pack(fill="x", padx=7, pady=4)

    def row(self, item, back=False):
        enabled = item.run or item.nested
        strip = tk.Frame(
            self.popup,
            bg=ui.PANEL,
            padx=10,
            pady=6,
            cursor="hand2" if enabled else "arrow",
        )
        strip.pack(fill="x")
        title = item.title
        if item.key:
            tk.Label(
                strip,
                text=item.key,
                fg=ui.DIM,
                bg=ui.PANEL,
                font=ui.body(14),
                padx=0,
                pady=0,
            ).pack(side="right", padx=(20, 0))
        if item.nested or back or title.startswith("✓"):
            symbol = "right" if item.nested else "left" if back else "check"
            tk.Label(strip, image=icon(strip, symbol, ui.TEAL, 16), bg=ui.PANEL).pack(
                side="left" if back else "right", padx=4
            )
        label = tk.Label(
            strip,
            text=title.removeprefix("✓").strip(),
            bg=ui.PANEL,
            fg=ui.BODY if enabled else ui.DIM,
            font=ui.body(16),
            anchor="w",
            padx=0,
            pady=0,
        )
        label.pack(side="left", fill="x", expand=True)
        if enabled:
            index = len(self.rows)
            self.rows.append((strip, item))
            for part in (strip, *strip.winfo_children()):
                part.bind("<Enter>", lambda e, i=index: self.select(i))
                part.bind("<ButtonRelease-1>", lambda e, i=index: self.choose(i))

    def select(self, index):
        if self.active == index or not self.popup:
            return
        for num in (self.active, index):
            if num is not None:
                strip = self.rows[num][0]
                for part in (strip, *strip.winfo_children()):
                    part.configure(bg=ui.SELECT if num == index else ui.PANEL)
        self.active = index

    def choose(self, index):
        if not self.popup or index is None:
            return
        item = self.rows[index][1]
        if item.nested:
            self.open(item.nested, *self.pos, anchor=self.anchor, parent=self.menu)
        elif item.run == self.back:
            self.back()
        elif item.run:
            self.close()
            item.run()

    def back(self):
        if self.parent_menu:
            self.open(self.parent_menu, *self.pos, anchor=self.anchor)
        else:
            self.close()

    def move(self, step):
        if self.rows:
            self.select(
                0 if self.active is None else (self.active + step) % len(self.rows)
            )

    def key(self, event):
        key = event.keysym
        if key in ("Escape", "Tab"):
            self.close()
        elif key in ("Up", "Down"):
            self.move(-1 if key == "Up" else 1)
        elif key in ("Home", "End") and self.rows:
            self.select(0 if key == "Home" else len(self.rows) - 1)
        elif key in ("Return", "space", "KP_Enter"):
            self.choose(self.active)
        elif (
            key == "Right"
            and self.active is not None
            and self.rows[self.active][1].nested
        ):
            self.choose(self.active)
        elif key == "Left" and self.parent_menu:
            self.back()
        elif key in ("Left", "Right") and self.anchor:
            self.toggle(
                (self.buttons.index(self.anchor) + (1 if key == "Right" else -1))
                % len(self.buttons)
            )
        elif event.char.isalnum():
            for i, (_, item) in enumerate(self.rows):
                if item.title.casefold().startswith(event.char.casefold()):
                    self.select(i)
                    break
        return "break"
