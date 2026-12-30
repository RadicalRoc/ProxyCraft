"""View-only drawing, navigation and magnification of the A4 canvas."""

from functools import lru_cache

from PIL import Image, ImageDraw, ImageTk

from proxycraft import theme as ui
from proxycraft.catalog import ROOT
from proxycraft.i18n import t
from proxycraft.icons import icon


@lru_cache(maxsize=3)
def mat(width, height, empty):
    # A quiet, regular grid keeps the page boundary legible. None of this is
    # consumed by the PDF writer or transforms physical sheet coordinates.
    gradient = Image.radial_gradient("L").resize(
        (width, height), Image.Resampling.BILINEAR
    )
    image = Image.composite(
        Image.new("RGB", (width, height), ui.MAT),
        Image.new("RGB", (width, height), "#10314a" if empty else "#0d213d"),
        gradient,
    )
    dots = ImageDraw.Draw(image, "RGBA")
    for x in range(width // 2 % 24, width, 24):
        for y in range(height // 2 % 24, height, 24):
            if (
                empty
                and abs(x - width / 2) < min(240, width * 0.44)
                and abs(y - height / 2) < 188
            ):
                continue
            dots.point((x, y), (140, 201, 246, 63))
    return image


def fit_scale(width, height):
    return max(0.1, min((width - 36) / 210, (height - 28) / 297))


def axis(delta, extent, view):
    limit = max(0, (extent - view) / 2 + 12)
    return min(limit, max(-limit, delta))


class Stage:
    LEVELS = (75, 100, 125, 150, 175, 200, 250, 300)

    def __init__(self, desk):
        self.desk = desk
        self.b = desk.ui
        self.canvas = c = self.b.canvas
        self.level = 100
        self.offset = (0, 0)
        self.origin = None
        self.bg = None
        self.bg_key = None
        self.sheet_images = {}
        self.mark = None
        self.last_key = None
        self.empty_buttons = [
            desk.button(
                c,
                t("Import decklist", "Deckliste importieren"),
                self.b.deck,
                "deck",
                "Import",
            ),
            desk.button(
                c,
                t("Single card", "Einzelkarte"),
                self.b.add_card,
                "plus",
                "Add",
                color=ui.MINT,
            ),
        ]
        c.bind("<Control-MouseWheel>", self.wheel)
        c.bind("<ButtonPress-2>", self.pan_start)
        c.bind("<B2-Motion>", self.pan)
        c.bind("<ButtonRelease-2>", self.pan_end)
        c.bind("<Double-Button-2>", lambda _: self.fit())

    def controls(self):
        desk, b = self.desk, self.b
        has = bool(b.paths)
        if not has:
            self.level = 100
            self.offset = 0, 0
        desk.minus.configure(
            state="normal" if has and self.level > self.LEVELS[0] else "disabled"
        )
        desk.plus.configure(
            state="normal" if has and self.level < self.LEVELS[-1] else "disabled"
        )
        desk.fit.configure(state="normal" if has and self.level != 100 else "disabled")
        desk.percent.configure(
            text=f"{self.level} %", state="normal" if has else "disabled"
        )
        mixed = has and b.pages[0][0] == "Bogen" and b.pages[-1][0] != "Bogen"
        narrow = desk.middle.winfo_width() < 520
        if narrow:
            b.jump.configure(text="")
            desk.fit.pack_forget()
        else:
            if not desk.fit.winfo_manager():
                desk.fit.pack(side="left")
            b.jump.configure(
                text=t("Duplex", "Duplex")
                if b.pages[b.page][0] == "Bogen"
                else t("Sheets", "Bögen")
            )
        if mixed and not b.jump.winfo_manager():
            b.jump.pack(side="left", padx=6)
        elif not mixed:
            b.jump.pack_forget()
        # The sheet controls always win over the optional instruction.
        space = (
            desk.middle.winfo_width()
            - desk.zoom.winfo_reqwidth()
            - b.page_label.winfo_reqwidth()
            - 114
        )
        if mixed:
            space -= b.jump.winfo_reqwidth() + 14
        if space > 310:
            if not b.hint.winfo_manager():
                b.hint.pack(side="right", fill="x", expand=True, padx=6)
        else:
            b.hint.pack_forget()
        for button in (desk.show_left, desk.show_right):
            button.configure(takefocus=True)

    def fit(self):
        self.level = 100
        self.offset = 0, 0
        self.controls()
        self.b.draw()
        return "break"

    def wheel(self, event):
        self.zoom(1 if event.delta > 0 else -1, (event.x, event.y))
        return "break"

    def zoom(self, direction, pointer=None):
        if not self.b.paths:
            return
        i = self.LEVELS.index(self.level)
        new = self.LEVELS[max(0, min(i + direction, len(self.LEVELS) - 1))]
        if new == self.level:
            return
        scale = new / self.level
        self.level = new
        if new <= 100:
            self.offset = 0, 0
        else:
            width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
            x, y = pointer or (width / 2, height / 2)
            dx, dy = self.offset
            self.offset = (
                dx * scale + (x - width / 2) * (1 - scale),
                dy * scale + (y - height / 2) * (1 - scale),
            )
        self.controls()
        self.b.draw()

    def pan_start(self, event):
        if self.level > 100:
            self.origin = event.x, event.y, *self.offset
            self.canvas.configure(cursor="fleur")
        return "break"

    def pan(self, event):
        if self.origin:
            x, y, dx, dy = self.origin
            self.offset = dx + event.x - x, dy + event.y - y
            self.b.draw()
        return "break"

    def pan_end(self, event):
        self.origin = None
        self.canvas.configure(cursor="hand2")
        return "break"

    def page(self, w, h, empty):
        c = self.canvas
        key = (w, h, empty)
        if key != self.bg_key:
            self.bg_key = key
            self.bg = ImageTk.PhotoImage(mat(w, h, empty), master=c)
        c.create_image(0, 0, anchor="nw", image=self.bg)
        k = fit_scale(w, h) * self.level / 100
        dx, dy = self.offset
        self.offset = dx, dy = axis(dx, k * 210, w), axis(dy, k * 297, h)
        x, y = (w - k * 210) / 2 + dx, (h - k * 297) / 2 + dy
        if not empty:
            for n, color in ((8, "#0a1a2e"), (5, "#071224"), (2, "#050d1c")):
                c.create_rectangle(
                    x - n,
                    y - n + 3,
                    x + 210 * k + n,
                    y + 297 * k + n + 3,
                    fill=color,
                    outline="",
                )
            c.create_rectangle(
                x, y, x + 210 * k, y + 297 * k, fill="#ffffff", outline=""
            )
        new_key = (self.b.generation, self.b.page, k)
        if new_key != self.last_key:
            self.sheet_images.clear()
            self.last_key = new_key
        return k, x, y

    def paint(self, index, image, w, h):
        cached = self.sheet_images.get(index)
        if cached is None or cached[0] is not image or cached[1] != (w, h):
            rescaled = ImageTk.PhotoImage(
                image.resize((w, h), Image.Resampling.LANCZOS), master=self.canvas
            )
            self.sheet_images[index] = (image, (w, h), rescaled)
        return self.sheet_images[index][2]

    def empty(self, w, h):
        c = self.canvas
        cx, cy = w // 2, h // 2
        span = min(w - 52, 520)
        height = min(h - 38, 388)
        compact = span < 394 or height < 334
        # The four crop corners echo the application's mark and indicate the
        # file drop surface. The actual controls are focusable ttk widgets.
        for sx in (-1, 1):
            for sy in (-1, 1):
                x, y = cx + sx * span / 2, cy + sy * height / 2
                c.create_line(
                    x - sx * 27, y, x, y, x, y - sy * 27, fill="#3e8497", width=2
                )
                c.create_line(
                    x - sx * 13, y, x, y, x, y - sy * 13, fill=ui.MINT, width=2
                )
        size = 105 if compact else 139
        if self.mark is None or self.mark[0] != size:
            with Image.open(ROOT / "assets" / "ProxyCraft.png") as original:
                logo = original.crop(original.getbbox())
                logo.thumbnail((size, size), Image.Resampling.LANCZOS)
                self.mark = (size, ImageTk.PhotoImage(logo, master=c))
        top = cy - (66 if compact else 86)
        c.create_image(cx, top, image=self.mark[1])
        for sign in (-1, 1):
            c.create_line(
                cx + sign * size * 0.61,
                top,
                cx + sign * size * 0.95,
                top,
                fill="#2c5665",
            )
            c.create_image(cx + sign * size, top, image=icon(c, "star", ui.GOLD, 10))
        c.create_text(
            cx,
            cy + 10,
            text=t("Start a print sheet", "Neuer Druckbogen"),
            font=ui.heading(25 if compact else 31),
            fill=ui.INK,
        )
        prompt = t(
            "Drop images, PDFs or a decklist here.",
            "Bilder, PDFs oder eine Deckliste hier ablegen.",
        )
        if not self.b.tools.extension:
            prompt = t(
                "Import a decklist or start with one card.",
                "Importiere eine Deckliste oder starte mit einer Karte.",
            )
        c.create_text(
            cx,
            cy + 50,
            text=prompt,
            font=ui.body(16 if compact else 18),
            width=max(205, span - 22),
            justify="center",
            fill="#bbd5e6",
        )
        first, second = self.empty_buttons
        if span < 310:
            c.create_window(cx, cy + 102, window=first)
        else:
            total = first.winfo_reqwidth() + second.winfo_reqwidth() + 12
            c.create_window(cx - total // 2, cy + 107, anchor="w", window=first)
            c.create_window(cx + total // 2, cy + 107, anchor="e", window=second)
