"""Manual size, duplex registration and output colour profiles."""

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from proxycraft import theme as skin
from proxycraft.calibration import patches, write_target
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
)
from proxycraft.i18n import t
from proxycraft.media import (
    BOUNDS,
    Calibration,
    profiles,
    read_json,
    save_profile,
    write_json,
)
from proxycraft.quality import printer_transform


def display_name(name):
    return {
        "Vinyl": "Vinyl",
        "Plain": t("Plain paper", "Normalpapier"),
        "Photo": t("Photo paper", "Fotopapier"),
    }.get(name, name)


def load_default(ws):
    key = read_json(ws.root / "default-medium.json", "")
    spec = profiles(ws.root).get(key) if isinstance(key, str) else None
    if not spec:
        return
    path = Path(spec["icc"]) if spec["icc"] else None
    if path and not path.is_file():
        ws.ui.status.configure(
            text=t(
                "Printer profile is missing. Check printer settings.",
                "Druckerprofil fehlt. Druckereinstellungen prüfen.",
            )
        )
        return
    ws.medium = key
    ws.calibration = Calibration(**spec["values"])
    ws.ui.vinyl.set(spec["vinyl"] and not path)
    ws.ui.profile = path


class Calibrator:
    def __init__(self, workspace):
        self.ws = workspace
        self.win = w = dialog(
            workspace.win,
            t("Printer calibration", "Druckerkalibrierung"),
            (954, 702),
            (820, 636),
        )
        self.stock = profiles(workspace.root)
        self.names = {display_name(k): k for k in self.stock}
        self.default = tk.BooleanVar(value=True)
        self.icc = workspace.ui.profile
        self.vinyl = tk.BooleanVar(value=workspace.ui.vinyl.get())
        self.name = tk.StringVar(value=display_name(workspace.medium))
        self.variables = {
            k: tk.StringVar(value=str(getattr(workspace.calibration, k)))
            for k in BOUNDS
        }
        bar = section(w, bg=skin.NAVY, pad=10)
        label(
            bar,
            t("Printer calibration", "Druckerkalibrierung"),
            15,
            bold=True,
            color=skin.INK,
        ).pack(side="left")
        label(
            bar,
            t("A4    /    LONG EDGE", "A4    /    LANGE KANTE"),
            9,
            bold=True,
            color=MINT,
        ).pack(side="right")
        footer = section(w, bottom=True)
        action(footer, t("Cancel", "Abbrechen"), w.dismiss).pack(side="left")
        action(
            footer,
            t("Save and apply", "Speichern und anwenden"),
            self.save,
            primary=True,
        ).pack(side="right")
        action(
            footer, t("Project only", "Nur im Projekt"), lambda: self.save(False)
        ).pack(side="right", padx=8)
        row = section(w, pad=7)
        label(row, t("Profile", "Profil"), 10, bold=True).pack(side="left")
        self.combo = ttk.Combobox(
            row, textvariable=self.name, values=tuple(self.names), width=24
        )
        self.combo.pack(side="left", padx=10)
        self.combo.bind("<<ComboboxSelected>>", self.choose)
        skin.switch(
            row,
            text=t("Save as default", "Als Standard speichern"),
            variable=self.default,
        ).pack(side="left")
        action(row, t("Create test PDF…", "Testbogen als PDF …"), self.export).pack(
            side="right"
        )
        self.note = label(
            w,
            t(
                "Choose a profile or type a new name. Print both pages at 100% without fitting.",
                "Profil auswählen oder neuen Namen eingeben. Beide Seiten mit 100 % ohne Anpassung drucken.",
            ),
            9,
            color=TEAL,
            wraplength=790,
        )
        self.note.pack(anchor="w", padx=14, pady=5)
        left = tk.Frame(w, bg=skin.PANEL, padx=13, pady=8)
        left.pack(side="left", fill="both", expand=True, padx=(12, 5), pady=(0, 12))
        right = tk.Frame(w, bg=skin.PANEL, padx=13, pady=8)
        right.pack(side="left", fill="both", expand=True, padx=(5, 12), pady=(0, 12))

        def title(panel, txt):
            label(panel, txt, 11, bold=True).pack(anchor="w", pady=(3, 5))

        def hint(panel, txt):
            label(panel, txt, 9, color=TEXT, wraplength=340).pack(
                anchor="w", pady=(0, 6)
            )

        def control(panel, caption, k, step=0.1, unit="%"):
            line = section(panel, pad=2)
            label(line, caption, 10).pack(side="left")
            label(line, unit, 9, color=TEXT, width=3).pack(side="right")
            lo, hi = BOUNDS[k]
            ttk.Spinbox(
                line,
                textvariable=self.variables[k],
                from_=lo,
                to=hi,
                width=8,
                increment=step,
            ).pack(side="right", padx=5)

        title(left, t("1    Print size", "1    Druckgröße"))
        hint(
            left,
            t(
                "Enter both 100 mm ruler readings. Recalculate once for each measured sheet.",
                "Beide 100-mm-Strecken messen. Pro gedrucktem Testbogen einmal neu berechnen.",
            ),
        )
        measure = section(left, pad=2)
        self.readings = []
        for axis in ("X", "Y"):
            label(measure, axis, 9, bold=True).pack(side="left")
            var = tk.StringVar(value="100")
            self.readings.append(var)
            ttk.Entry(measure, textvariable=var, width=7).pack(side="left", padx=(4, 9))
        label(measure, "mm", 9, color=TEXT).pack(side="left")
        action(measure, t("Calculate", "Berechnen"), self.calculate, compact=True).pack(
            side="right"
        )
        control(left, t("Width", "Breite"), "scale_x", 0.05)
        control(left, t("Height", "Höhe"), "scale_y", 0.05)
        title(left, t("2    Back alignment", "2    Rückseite"))
        hint(
            left,
            t(
                "Look from the back. Shift the green rings towards the black crosses. Positive = right or down.",
                "Von hinten auf den Bogen sehen. Die grünen Ringe zu den schwarzen Kreuzen verschieben. Plus = rechts oder unten.",
            ),
        )
        control(left, "X  /  " + t("horizontal", "waagerecht"), "back_x", 0.1, "mm")
        control(left, "Y  /  " + t("vertical", "senkrecht"), "back_y", 0.1, "mm")
        action(
            left,
            t("Reset corrections", "Korrekturen zurücksetzen"),
            self.reset,
            compact=True,
        ).pack(anchor="w", pady=6)
        title(right, t("3    Image colour", "3    Bildfarben"))
        hint(
            right,
            t(
                "Image corrections apply to card images. Text, PDFs placed directly and cut marks retain their colours.",
                "Korrekturen gelten für Bilder. Direkte PDF-Dateien, Live-Text und Schnittmarken behalten ihre Farben.",
            ),
        )
        for key, title in [
            ("brightness", t("Brightness", "Helligkeit")),
            ("contrast", t("Contrast", "Kontrast")),
            ("saturation", t("Saturation", "Sättigung")),
        ]:
            control(right, title, key, 1)
        self.preview = tk.Canvas(
            right, bg=skin.PANEL, height=56, width=300, highlightthickness=0
        )
        self.preview.pack(fill="x", pady=5)
        self.preview.bind("<Configure>", lambda _: self.paint())
        self.check = skin.switch(
            right,
            text=t("Vinyl correction", "Vinylkorrektur"),
            variable=self.vinyl,
            command=self.paint,
        )
        self.check.pack(anchor="w")
        line = section(right, pad=2)
        action(line, t("Load ICC…", "ICC laden …"), self.pick, compact=True).pack(
            side="left"
        )
        action(
            line, t("Clear", "Entfernen"), lambda: self.profile(None), compact=True
        ).pack(side="left", padx=6)
        self.profile_name = label(right, "", 9, color=TEAL, wraplength=340)
        self.profile_name.pack(anchor="w", pady=2)
        hint(
            right,
            t(
                "Use a measured RGB printer profile with this stock. Avoid double colour management.",
                "RGB-Profil des Druckmaterials verwenden. Doppelte Farbkorrektur vermeiden.",
            ),
        )
        self.traces = [
            (value, value.trace_add("write", self.paint))
            for value in self.variables.values()
        ]
        w.bind("<Destroy>", self.release, add="+")
        self.profile(self.icc)

    def release(self, event):
        if event.widget is self.win:
            for value, handle in self.traces:
                value.trace_remove("write", handle)
            self.traces.clear()
            self.variables.clear()
            self.readings.clear()
            self.default = self.vinyl = self.name = None

    def choose(self, event=None):
        data = self.stock[self.names[self.name.get()]]
        self.vinyl.set(data["vinyl"])
        self.profile(Path(data["icc"]) if data["icc"] else None)
        self.fill(Calibration(**data["values"]))

    def fill(self, values):
        for k, var in self.variables.items():
            var.set(f"{getattr(values, k):g}")

    def profile(self, path):
        self.icc = path
        if path:
            self.vinyl.set(False)
        self.check.configure(state="disabled" if path else "normal")
        self.profile_name.configure(
            text=path.name if path else t("No ICC profile", "Kein ICC-Profil")
        )
        self.paint()

    def pick(self):
        name = filedialog.askopenfilename(
            parent=self.win, filetypes=[("ICC / ICM", "*.icc *.icm")]
        )
        if name:
            try:
                printer_transform(name)
            except ValueError as exc:
                error(self.win, exc)
                return
            self.profile(Path(name))

    def reset(self):
        self.fill(Calibration())

    def tuning(self):
        try:
            return Calibration(
                **{
                    k: float(v.get().strip().replace(",", "."))
                    for k, v in self.variables.items()
                }
            )
        except ValueError as exc:
            raise ValueError(
                t("Check the numerical values. ", "Zahlenwerte prüfen. ") + str(exc)
            ) from exc

    def calculate(self):
        try:
            self.fill(
                self.tuning().measured(
                    *(float(v.get().replace(",", ".")) for v in self.readings)
                )
            )
            for var in self.readings:
                var.set("100")
            self.note.configure(
                text=t(
                    "Corrections applied. Print another test before measuring again.",
                    "Maßstab korrigiert. Zum erneuten Messen einen neuen Testbogen drucken.",
                )
            )
        except ValueError as exc:
            error(self.win, exc)

    def paint(self, *_):
        panel = self.preview
        try:
            rgb = patches(self.tuning(), self.vinyl.get(), None)
        except ValueError:
            return
        panel.delete("all")
        col = panel.winfo_width() / 12
        for n, color in enumerate(rgb):
            x, y = n % 12 * col, n // 12 * 28
            panel.create_rectangle(
                x, y, x + col, y + 27, outline=PAPER, fill="#%02x%02x%02x" % color
            )

    def key(self):
        shown = self.name.get().strip()
        if not shown or len(shown) > 80:
            raise ValueError(
                t(
                    "Use a name of 1–80 characters.",
                    "Profilname mit 1–80 Zeichen angeben.",
                )
            )
        return self.names.get(shown, shown)

    def export(self):
        name = filedialog.asksaveasfilename(
            parent=self.win,
            initialdir=self.ws.ui.target,
            initialfile=t("ProxyCraft printer check.pdf", "ProxyCraft Druckertest.pdf"),
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
        )
        if not name:
            return
        try:
            write_target(
                name,
                self.tuning(),
                medium=display_name(self.key()),
                vinyl=self.vinyl.get(),
                icc=self.icc,
            )
            self.note.configure(text=t("Saved  ·  ", "Gespeichert  ·  ") + str(name))
        except (ValueError, OSError) as exc:
            error(self.win, exc)

    def save(self, persist=True):
        ws = self.ws
        try:
            if self.icc:
                printer_transform(self.icc)
            tuning = self.tuning()
            name = self.key()
            if persist:
                save_profile(name, tuning, self.vinyl.get(), self.icc, ws.root)
                if self.default.get():
                    write_json(ws.root / "default-medium.json", name)
        except (ValueError, OSError) as exc:
            error(self.win, exc)
            return
        ws.checkpoint()
        ws.medium = name
        ws.calibration = tuning
        ws.ui.profile = self.icc
        ws.ui.vinyl.set(self.vinyl.get())
        ws.changed()
        self.win.dismiss()
