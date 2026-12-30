"""ProxyCraft's ink-blue print desk, type ramp and native ttk controls."""

import os
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from proxycraft.catalog import ROOT
from proxycraft.icons import icon
from proxycraft.typefaces import BODY_FILE, DISPLAY, READING, TITLE_FILE, resource

# The deep blue card face, aqua edge, gold foil and warm crop marks of the app icon.
MAT = "#070f20"
NAVY = "#0b162b"
PAPER = "#101e34"
PANEL = "#13253e"
RAISED = "#192f4b"
EDGE = "#294460"
LINE = "#233750"
HOVER = "#214361"
SELECT = "#104650"
TEAL = "#35e7d4"
MINT = "#83f7e9"
GOLD = "#ffca62"
INK = "#fff4d8"
BODY = "#e3ecf4"
TEXT = "#a9c1d5"
DIM = "#8eaac2"
FAINT = "#69849c"
DANGER = "#ffae85"
BALANCE = "#0b2031"

# The name on the first card frame, and the rules text on the second.
_heading = DISPLAY
_reading = READING
_private = set()


def heading(px=16):
    return (_heading, -px, "bold")


def brand(parent):
    root = parent._root()
    if not hasattr(root, "_studio_logo"):
        with Image.open(ROOT / "assets" / "ProxyCraft.png") as original:
            mark = original.crop(original.getbbox())
            mark.thumbnail((43, 43), Image.Resampling.LANCZOS)
            root._studio_logo = ImageTk.PhotoImage(mark, master=root)
    tk.Label(parent, image=root._studio_logo, bg=NAVY, bd=0).pack(
        side="left", padx=(1, 10)
    )
    for word, color in [("Proxy", INK), ("Craft", TEAL)]:
        tk.Label(
            parent, text=word, font=heading(28), fg=color, bg=NAVY, padx=0, pady=0
        ).pack(side="left")
    tk.Frame(parent, bg=LINE, width=1, height=22).pack(side="left", padx=19)


def body(px=16, strong=False):
    return (_reading, -px, "bold" if strong or _reading == DISPLAY else "normal")


def typography(size=10, bold=False):
    """Match the original dialog roles with readable, consistent pixel sizes."""
    px = {
        8: 13,
        9: 14,
        10: 16,
        11: 17,
        12: 18,
        13: 20,
        14: 21,
        15: 22,
        16: 24,
        17: 26,
        19: 28,
    }.get(size, round(size * 1.5))
    return heading(px if size != 10 else 15) if bold else body(px)


def load_fonts():
    """Private registration never changes the user's installed font collection."""
    if os.name != "nt":
        return
    import ctypes

    add = ctypes.windll.gdi32.AddFontResourceExW
    add.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
    for name in (TITLE_FILE, BODY_FILE, "PlantinMTProBold.TTF"):
        file = resource(name)
        if (
            file.is_file()
            and Path(os.environ.get("WINDIR", "C:/Windows")) not in file.parents
        ):
            path = str(file.resolve())
            if path not in _private and add(path, 0x10, None):
                _private.add(path)


def _fonts(root):
    global _heading, _reading
    load_fonts()

    # FR_PRIVATE fonts can be usable even when they are not enumerated by Tk.
    def available(name):
        return tkfont.Font(root, family=name, size=-16).actual("family") == name

    beleren, plantin = available(DISPLAY), available(READING)
    _heading = DISPLAY if beleren or not plantin else READING
    _reading = READING if plantin else DISPLAY
    root._studio_type = (_heading, _reading)
    for name in tkfont.names(root):
        big = name in ("TkHeadingFont", "TkCaptionFont", "TkMenuFont")
        family, size, weight = heading(15) if big else body(16)
        tkfont.nametofont(name, root=root).configure(
            family=family, size=size, weight=weight, slant="roman"
        )
    for option, value in {
        "*Font": body(),
        "*Foreground": BODY,
        "*Background": PAPER,
        "*activeBackground": HOVER,
        "*activeForeground": INK,
        "*disabledForeground": FAINT,
        "*selectBackground": SELECT,
        "*selectForeground": MINT,
        "*insertBackground": TEAL,
        "*highlightBackground": EDGE,
        "*highlightColor": TEAL,
        "*Menu.font": heading(15),
        "*Text.background": NAVY,
        "*Text.foreground": BODY,
        "*Text.insertBackground": TEAL,
        "*Entry.background": NAVY,
        "*Entry.insertBackground": TEAL,
        "*Listbox.background": PANEL,
        "*Listbox.foreground": BODY,
        "*Listbox.selectBackground": SELECT,
        "*Listbox.selectForeground": MINT,
        "*Listbox.font": body(),
        "*TCombobox*Listbox.font": body(),
        "*TCombobox*Listbox.background": PANEL,
        "*TCombobox*Listbox.foreground": BODY,
        "*TCombobox*Listbox.selectBackground": SELECT,
        "*TCombobox*Listbox.selectForeground": MINT,
        "*TCombobox*Listbox.relief": "flat",
        "*TCombobox*Listbox.borderWidth": 0,
    }.items():
        root.option_add(option, value, 80)


def rounded(size, fill, border=None, radius=8, width=1):
    """A small antialiased tile for ttk's scalable image elements."""
    s = 4
    w, h = (n * s for n in size)
    image = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(image)
    if fill is None and border is None:
        return image.resize(size)
    draw.rounded_rectangle(
        (0, 0, w - 1, h - 1),
        radius=radius * s,
        fill=fill,
        outline=border,
        width=width * s,
    )
    return image.resize(size, Image.Resampling.LANCZOS)


def photo(parent, im):
    return ImageTk.PhotoImage(im, master=parent)


class Skin:
    """All Photos and styles belong to one Tcl interpreter, also on language changes."""

    def __init__(self, root):
        self.root = root
        self.images = []
        self.style = style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(
            ".",
            background=PAPER,
            foreground=BODY,
            font=body(),
            bordercolor=EDGE,
            darkcolor=NAVY,
            lightcolor=EDGE,
            selectbackground=SELECT,
            selectforeground=MINT,
            troughcolor=NAVY,
            focuscolor=TEAL,
        )
        style.map(".", foreground=[("disabled", FAINT)])
        self.buttons()
        self.inputs()
        self.sliders()
        self.tables()

    def keep(self, image):
        result = photo(self.root, image)
        self.images.append(result)
        return result

    def button(
        self,
        role,
        base,
        over,
        active,
        fg,
        line=None,
        ring=None,
        *,
        font=None,
        inset=(11, 8),
        anchor="center",
        radius=7,
        disabled=("#16263a", "#758fa6"),
    ):
        style = self.style
        name = role + ".TButton" if role else "TButton"
        shape = role + ".shell" if role else "Base.shell"

        def tile(fill, edge):
            return self.keep(rounded((24, 24), fill, edge, radius))

        style.element_create(
            shape,
            "image",
            tile(base, line),
            ("disabled", tile(disabled[0], None)),
            ("pressed", tile(active, ring)),
            ("focus", tile(over, ring or TEAL)),
            ("active", tile(over, ring)),
            border=radius + 1,
            padding=0,
            sticky="nsew",
        )
        style.layout(
            name,
            [
                (
                    shape,
                    {
                        "sticky": "nsew",
                        "children": [
                            (
                                "Button.padding",
                                {
                                    "sticky": "nsew",
                                    "children": [("Button.label", {"sticky": "nsew"})],
                                },
                            )
                        ],
                    },
                )
            ],
        )
        style.configure(
            name,
            foreground=fg,
            background=PAPER,
            anchor=anchor,
            padding=inset,
            font=font or heading(15),
            relief="flat",
            borderwidth=0,
            width=0,
        )
        style.map(
            name,
            foreground=[("disabled", disabled[1]), ("active", fg)],
            background=[("disabled", PAPER), ("active", PAPER)],
        )

    def buttons(self):
        main = (TEAL, "#71f7e6", "#1acbbd", BALANCE)
        basic = (RAISED, HOVER, SELECT, BODY, EDGE, "#46718a")
        flat = (None, RAISED, HOVER, BODY)
        self.button("", *basic)
        self.button("Primary", *main)
        self.button("Tiny", *basic, inset=(8, 6), font=heading(14))
        self.button("TinyPrimary", *main, inset=(8, 6), font=heading(14))
        self.button("Import", *main, inset=(10, 10), font=heading(16))
        self.button(
            "Add",
            "#103e46",
            "#13565a",
            "#155e63",
            MINT,
            "#216d6e",
            TEAL,
            inset=(10, 10),
            font=heading(16),
        )
        self.button(
            "Export",
            GOLD,
            "#ffda88",
            "#f0ac40",
            NAVY,
            ring="#fff4b1",
            inset=(19, 11),
            font=heading(17),
            radius=9,
            disabled=("#423926", "#d4b377"),
        )
        self.button("Icon", *flat, inset=(6, 6), disabled=(None, FAINT))
        self.button("Tool", *flat, inset=(8, 7), disabled=(None, FAINT))
        self.button("Tab", *flat, inset=(10, 7), disabled=(None, FAINT))
        self.button("Quiet", *flat, font=body(15), inset=(7, 6), disabled=(None, FAINT))
        self.button(
            "Highlight", SELECT, "#13565a", "#165e62", MINT, inset=(9, 7), ring=TEAL
        )
        self.button(
            "Caution", "#4b2e2e", "#633738", "#7d3531", "#ffc9b3", inset=(13, 8)
        )
        self.button(
            "Recent",
            PANEL,
            RAISED,
            HOVER,
            BODY,
            LINE,
            EDGE,
            inset=(11, 10),
            anchor="w",
            font=body(16),
        )
        self.button("Menu", *flat, inset=(11, 6), anchor="w", font=body(16))
        self.button(
            "Tile",
            PANEL,
            RAISED,
            HOVER,
            BODY,
            LINE,
            TEAL,
            inset=(3, 3),
            font=heading(13),
        )
        self.button(
            "Picked",
            SELECT,
            HOVER,
            SELECT,
            MINT,
            TEAL,
            MINT,
            inset=(3, 3),
            font=heading(13),
        )

    def inputs(self):
        style = self.style

        def tile(fill, edge):
            return self.keep(rounded((20, 20), fill, edge, 6))

        style.element_create(
            "Form.field",
            "image",
            tile(NAVY, EDGE),
            ("disabled", tile(PAPER, LINE)),
            ("focus", tile(NAVY, TEAL)),
            ("hover", tile(NAVY, "#47718a")),
            border=7,
            padding=(1, 1, 6, 1),
            sticky="nsew",
        )
        for control in ("Entry", "Combobox", "Spinbox"):
            name = "T" + control
            original = style.layout(name)
            children = original[0][1].get("children", [])
            if control == "Combobox":
                # Clam normally places its arrow outside the text field.
                children = [
                    ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
                    (
                        "Combobox.padding",
                        {
                            "sticky": "nswe",
                            "children": [("Combobox.textarea", {"sticky": "nswe"})],
                        },
                    ),
                ]
            if control == "Spinbox":
                children = [
                    (
                        "Spinbox.arrows",
                        {
                            "side": "right",
                            "sticky": "ns",
                            "children": [
                                ("Spinbox.uparrow", {"side": "top", "sticky": "ew"}),
                                (
                                    "Spinbox.downarrow",
                                    {"side": "bottom", "sticky": "ew"},
                                ),
                            ],
                        },
                    ),
                    (
                        "Spinbox.padding",
                        {
                            "sticky": "nswe",
                            "children": [("Spinbox.textarea", {"sticky": "nswe"})],
                        },
                    ),
                ]
            style.layout(
                name, [("Form.field", {"sticky": "nswe", "children": children})]
            )
            style.configure(
                name,
                padding=(9, 6),
                font=body(16),
                foreground=BODY,
                background=NAVY,
                fieldbackground=NAVY,
                insertcolor=TEAL,
                arrowcolor=TEXT,
                arrowsize=16,
                borderwidth=0,
                relief="flat",
                bordercolor=NAVY,
                lightcolor=NAVY,
                darkcolor=NAVY,
            )
            style.map(
                name,
                foreground=[("disabled", FAINT), ("readonly", BODY)],
                fieldbackground=[("disabled", PAPER), ("readonly", NAVY)],
                background=[("disabled", PAPER), ("active", NAVY)],
                arrowcolor=[("active", TEAL), ("disabled", FAINT)],
                selectbackground=[("readonly", "!focus", NAVY), ("focus", SELECT)],
                selectforeground=[("readonly", "!focus", BODY), ("focus", MINT)],
            )
        style.configure("Search.TEntry", padding=(32, 7, 30, 7))

        # The switch and label share a single keyboard focus target.
        def switch(on, hover=False, off=False):
            ink = (
                EDGE
                if off
                else (MINT if hover else TEAL)
                if on
                else ("#4b7088" if hover else "#35516b")
            )
            img = Image.new("RGBA", (38, 20))
            img.alpha_composite(rounded((31, 18), ink, radius=9), (0, 1))
            dot = rounded(
                (12, 12), (NAVY if on else INK) if not off else FAINT, radius=6
            )
            img.alpha_composite(dot, (16 if on else 3, 4))
            return self.keep(img)

        style.element_create(
            "Toggle.icon",
            "image",
            switch(False),
            ("disabled", "selected", switch(True, off=True)),
            ("disabled", switch(False, off=True)),
            ("active", "selected", switch(True, True)),
            ("selected", switch(True)),
            ("active", switch(False, True)),
        )
        for key, bg in (("", PAPER), ("Panel", PANEL), ("Header", NAVY)):
            name = key + ".TCheckbutton" if key else "TCheckbutton"
            style.layout(
                name,
                [
                    (
                        "Checkbutton.padding",
                        {
                            "sticky": "nsew",
                            "children": [
                                ("Toggle.icon", {"side": "left"}),
                                ("Checkbutton.label", {"side": "left", "sticky": "w"}),
                            ],
                        },
                    )
                ],
            )
            style.configure(
                name, background=bg, foreground=BODY, padding=(0, 3), font=body(16)
            )
            style.map(
                name,
                foreground=[("disabled", FAINT), ("focus", MINT), ("active", INK)],
                background=[("active", bg), ("selected", bg), ("disabled", bg)],
            )

    def sliders(self):
        style = self.style

        def tile(size, color, radius, stroke=None):
            return self.keep(rounded(size, color, stroke, radius))

        style.element_create(
            "Track.line", "image", tile((12, 5), EDGE, 2), border=2, sticky="ew"
        )
        style.element_create(
            "Track.slider",
            "image",
            tile((16, 16), TEAL, 8),
            ("disabled", tile((16, 16), FAINT, 8)),
            ("active", tile((16, 16), MINT, 8)),
            ("focus", tile((16, 16), GOLD, 8)),
        )
        style.layout(
            "Horizontal.TScale",
            [
                (
                    "Track.line",
                    {
                        "sticky": "ew",
                        "children": [("Track.slider", {"side": "left", "sticky": ""})],
                    },
                )
            ],
        )
        style.configure("Horizontal.TScale", background=PAPER)
        style.map(
            "Horizontal.TScale", background=[("disabled", PAPER), ("active", PAPER)]
        )
        for orientation in ("Vertical", "Horizontal"):
            axis = "ns" if orientation == "Vertical" else "ew"
            shape = (7, 24) if axis == "ns" else (24, 7)

            def thumb(color):
                return tile(shape, color, 3)

            element = orientation + ".Slender.thumb"
            style.element_create(
                element,
                "image",
                thumb("#35516b"),
                ("active", thumb("#5783a2")),
                ("pressed", thumb(TEAL)),
                border=3,
                sticky="nsew",
            )
            style.layout(
                orientation + ".TScrollbar",
                [
                    (
                        "Scrollbar.trough",
                        {
                            "sticky": "nswe",
                            "children": [(element, {"sticky": "nswe", "expand": True})],
                        },
                    )
                ],
            )
            style.configure(
                orientation + ".TScrollbar",
                troughcolor=PAPER,
                lightcolor=PAPER,
                darkcolor=PAPER,
                borderwidth=0,
                arrowsize=8,
                gripcount=0,
            )
        style.element_create(
            "Studio.trough", "image", tile((4, 4), LINE, 0), sticky="nsew"
        )
        style.element_create(
            "Studio.pbar", "image", tile((4, 4), TEAL, 0), sticky="nsew"
        )
        style.layout(
            "Horizontal.TProgressbar",
            [
                (
                    "Studio.trough",
                    {
                        "sticky": "nsew",
                        "children": [("Studio.pbar", {"side": "left", "sticky": "ns"})],
                    },
                )
            ],
        )
        style.configure(
            "Horizontal.TProgressbar",
            troughcolor=LINE,
            background=TEAL,
            bordercolor=LINE,
            lightcolor=TEAL,
            darkcolor=TEAL,
            thickness=3,
            borderwidth=0,
        )

    def tables(self):
        style = self.style
        for name in ("Treeview", "Cards.Treeview", "Queue.Treeview"):
            queue = name == "Queue.Treeview"
            style.configure(
                name,
                rowheight=37 if queue else 32,
                background=PAPER,
                fieldbackground=PAPER,
                foreground=BODY,
                font=body(16),
                relief="flat",
                borderwidth=0,
                indent=0,
                lightcolor=PAPER,
                darkcolor=PAPER,
                bordercolor=PAPER,
            )
            style.map(
                name, background=[("selected", SELECT)], foreground=[("selected", MINT)]
            )
            style.configure(
                name + ".Heading",
                font=heading(14),
                padding=(4, 6),
                foreground=TEXT,
                background=PANEL,
                bordercolor=PANEL,
                lightcolor=PANEL,
                darkcolor=PANEL,
                relief="flat",
                borderwidth=0,
            )
            style.map(
                name + ".Heading",
                background=[("active", RAISED)],
                foreground=[("active", INK)],
            )
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure("Queue.Treeview", font=body(15), rowheight=39)
        style.layout("Queue.Treeview.Item", [("Treeitem.image", {"sticky": ""})])
        style.configure("Queue.Treeview.Heading", padding=(4, 6))
        for name in ("Tool", "Icon", "Quiet"):
            style.map(
                name + ".TButton", background=[("disabled", NAVY), ("!disabled", NAVY)]
            )
        style.configure("Header.TButton", background=NAVY)


def _caption(event):
    """Use a dark system caption on supported Windows versions."""
    window = event.widget
    if not isinstance(window, (tk.Tk, tk.Toplevel)) or window.overrideredirect():
        return
    import ctypes

    try:
        handle = ctypes.c_void_p(int(window.wm_frame(), 0))
        value = ctypes.c_int(1)
        # DWMWA_USE_IMMERSIVE_DARK_MODE. Other window managers are unaffected.
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            handle, 20, ctypes.byref(value), ctypes.sizeof(value)
        )
    except (AttributeError, OSError, tk.TclError, ValueError):
        pass


def apply(root):
    if not hasattr(root, "_studio_skin"):
        _fonts(root)
        root._studio_icons = {}
        root._studio_skin = Skin(root)
        if os.name == "nt":
            root.bind_class("Toplevel", "<Map>", _caption, add="+")
            root.bind("<Map>", _caption, add="+")


def command(
    parent, text, callback, *, role="", symbol=None, color=None, size=17, tip=None, **kw
):
    if symbol:
        fg = color or (
            BALANCE if role in {"Primary", "Import", "TinyPrimary", "Export"} else TEXT
        )
        normal = icon(parent, symbol, fg, size, 6 if text else 0)
        disabled = icon(parent, symbol, FAINT, size, 6 if text else 0)
        kw.update(image=(normal, "disabled", disabled), compound="left")
    btn = ttk.Button(
        parent,
        text=text,
        command=callback,
        cursor="hand2",
        style=role + ".TButton" if role else "TButton",
        **kw,
    )
    if tip:
        tooltip(btn, tip)
    return btn


def tooltip(widget, title):
    """No global callbacks: close hints even if their dialog gets torn down."""
    timer = None
    tip = None

    def hide(event=None):
        nonlocal timer, tip
        if timer is not None:
            widget.after_cancel(timer)
            timer = None
        if tip is not None:
            tip.destroy()
            tip = None

    def show():
        nonlocal timer, tip
        timer = None
        if not widget.winfo_ismapped():
            return
        text = title() if callable(title) else title
        if not text:
            return
        tip = tk.Toplevel(widget, background=EDGE)
        tip.withdraw()
        tip.overrideredirect(True)
        tk.Label(
            tip,
            text=text,
            font=body(15),
            bg=RAISED,
            fg=INK,
            padx=10,
            pady=5,
            wraplength=360,
        ).pack(padx=1, pady=1)
        tip.update_idletasks()
        x = min(
            widget.winfo_rootx(), widget.winfo_screenwidth() - tip.winfo_reqwidth() - 8
        )
        y = widget.winfo_rooty() + widget.winfo_height() + 5
        if y + tip.winfo_reqheight() > widget.winfo_screenheight() - 45:
            y = widget.winfo_rooty() - tip.winfo_reqheight() - 5
        tip.geometry(f"+{max(0, x)}+{max(0, y)}")
        tip.deiconify()

    def schedule(event):
        nonlocal timer
        hide()
        timer = widget.after(550, show)

    widget.bind("<Enter>", schedule, add="+")
    for event in ("<Leave>", "<ButtonPress>", "<Unmap>", "<Destroy>"):
        widget.bind(event, hide, add="+")


def switch(parent, *, text, variable, command=None, **kw):
    # All check buttons in the studio use the same keyboard-accessible switch.
    bg = parent["bg"]
    style = {PANEL: "Panel.TCheckbutton", NAVY: "Header.TCheckbutton"}.get(
        bg, "TCheckbutton"
    )
    return ttk.Checkbutton(
        parent,
        text=text,
        variable=variable,
        command=command,
        cursor="hand2",
        style=style,
        **kw,
    )


class Slider(ttk.Scale):
    """Retain the integer/decimal contract of the print engine's resolution fields."""

    def __init__(self, parent, low, high, step, callback):
        self.step = step
        self.callback = callback
        super().__init__(
            parent,
            from_=low,
            to=high,
            orient="horizontal",
            command=self._notify,
            takefocus=True,
            cursor="hand2",
        )
        for key, direction in (("Left", -1), ("Right", 1), ("Down", -1), ("Up", 1)):
            self.bind("<" + key + ">", lambda event, d=direction: self.nudge(d))

    def nudge(self, direction):
        if not self.instate(["disabled"]):
            self.set(self.get() + direction * self.step)
        return "break"

    def get(self):
        value = round(super().get() / self.step) * self.step
        return int(value) if isinstance(self.step, int) else round(value, 2)

    def _notify(self, raw):
        self.callback(str(self.get()))
