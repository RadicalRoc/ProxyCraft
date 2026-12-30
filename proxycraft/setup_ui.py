"""Choose local renderer dependencies. No downloads or changes to installed fonts."""

import json
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from proxycraft import engine
from proxycraft import theme as skin
from proxycraft.catalog import APP_DIR, CONFIG, HOME, RENDER_FONTS, SETTINGS, font_path
from proxycraft.dialogs import (
    DANGER,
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
from proxycraft.media import write_json


def missing_fonts(folder=None):
    return [name for name in RENDER_FONTS if not font_path(name, folder).is_file()]


def template_folder():
    roots = [Path(v) for v in SETTINGS.get("templates", [])] + [
        APP_DIR / "templates",
        HOME / "templates",
    ]
    return next((path for path in roots if (path / "normal.psd").is_file()), None)


def save_settings(cli, templates, fonts, upscayl, config=CONFIG):
    # Preserve optional symbol and catalogue sources, including legacy installations.
    current = json.loads(config.read_text("utf-8-sig")) if config.is_file() else {}
    if not isinstance(current, dict):
        raise ValueError(t("Invalid settings file.", "Ungültige Einstellungsdatei."))
    if cli:
        file = Path(cli)
        if (
            file.name.lower() not in ("photocraft-cli.exe", "photocraft-cli")
            or not file.is_file()
        ):
            raise ValueError(
                t("Choose photocraft-cli.exe.", "Bitte photocraft-cli.exe auswählen.")
            )
        current["cli"] = str(file.resolve())
    else:
        current.pop("cli", None)
    if templates:
        p = Path(templates)
        if not p.is_dir() or not any(p.glob("*.psd")):
            raise ValueError(
                t(
                    "Select a folder containing PSD files.",
                    "Einen Ordner mit PSD-Dateien wählen.",
                )
            )
        others = [v for v in current.get("templates", []) if Path(v) != p]
        current["templates"] = [str(p.resolve()), *others]
    for key, folder in (("fonts", fonts), ("upscayl", upscayl)):
        if not folder:
            current.pop(key, None)
            continue
        p = Path(folder)
        if not p.is_dir():
            raise FileNotFoundError(str(p))
        if key == "upscayl" and not (p / "bin/upscayl-bin.exe").is_file():
            raise ValueError(
                t(
                    "Select the Upscayl resources folder.",
                    "Den resources-Ordner von Upscayl wählen.",
                )
            )
        current[key] = str(p.resolve())
    write_json(config, current)
    return current


class Setup:
    def __init__(self, workspace):
        self.ws = workspace
        w = self.win = dialog(
            workspace.win,
            t("Set up rendering", "Neusatz einrichten"),
            (850, 661),
            (690, 585),
        )
        head = section(w, bg=skin.NAVY, pad=14)
        label(
            head,
            t("Rendering setup", "Neusatz einrichten"),
            14,
            bold=True,
            color=skin.INK,
        ).pack(side="left")
        bottom = section(w, bottom=True)
        action(bottom, t("Cancel", "Abbrechen"), w.dismiss).pack(side="left")
        action(bottom, t("Save", "Speichern"), self.save, primary=True).pack(
            side="right"
        )
        action(bottom, t("Check", "Prüfen"), self.check).pack(side="right", padx=8)
        text = section(w, bg=PAPER)
        label(
            text,
            t(
                "For new renders, select PhotoCraft CLI, compatible templates and your card fonts. "
                "You can place finished images and PDFs without installing a renderer.",
                "Für den Neusatz PhotoCraft CLI, passende Vorlagen und Kartenschriften auswählen. "
                "Fertige Bilder und PDFs lassen sich auch ohne Renderer platzieren.",
            ),
            10,
            color=TEXT,
            wraplength=653,
        ).pack(anchor="w")
        self.paths = {}
        self.hints = {}
        for key, title, path in [
            ("cli", "PhotoCraft CLI", engine.CLI if Path(engine.CLI).is_file() else ""),
            (
                "templates",
                t("PSD templates", "PSD-Vorlagen"),
                workspace.ui.app.templates or template_folder(),
            ),
            ("fonts", t("Font files", "Schriftdateien"), SETTINGS.get("fonts")),
            (
                "upscayl",
                "Upscayl  /  resources   ·   " + t("optional", "optional"),
                SETTINGS.get("upscayl"),
            ),
        ]:
            box = section(w, pad=6)
            bar = tk.Frame(box, bg=skin.PANEL)
            bar.pack(fill="x")
            label(bar, title, 10, bold=True).pack(side="left", padx=5)
            hint = self.hints[key] = label(bar, "", 9, color=TEAL)
            hint.pack(side="right", padx=7)
            row = section(box, pad=4)
            self.paths[key] = tk.StringVar(value=str(path or ""))
            action(
                row,
                t("Select…", "Wählen …"),
                lambda k=key: self.choose(k),
                compact=True,
            ).pack(side="right", padx=(8, 0))
            ttk.Entry(row, textvariable=self.paths[key]).pack(
                side="left", fill="x", expand=True
            )
        self.note = label(w, "", 9, color=TEXT, wraplength=652)
        self.note.pack(anchor="w", padx=15, pady=8)
        self.check()

    def choose(self, key):
        if key == "cli":
            chosen = filedialog.askopenfilename(
                parent=self.win, filetypes=[("PhotoCraft CLI", "photocraft-cli.exe")]
            )
        else:
            chosen = filedialog.askdirectory(parent=self.win, mustexist=True)
        if chosen:
            self.paths[key].set(chosen)
            self.check()

    def check(self):
        missing = missing_fonts(self.paths["fonts"].get().strip())
        files = {k: Path(v.get().strip()) for k, v in self.paths.items()}
        for key, ok in (
            ("templates", (files["templates"] / "normal.psd").is_file()),
            ("cli", files["cli"].is_file()),
            ("fonts", not missing),
            ("upscayl", (files["upscayl"] / "bin/upscayl-bin.exe").is_file()),
        ):
            title = t("Found", "Gefunden") if ok else t("Not found", "Nicht gefunden")
            if key == "fonts":
                title = f"{len(RENDER_FONTS) - len(missing)} / {len(RENDER_FONTS)}"
            if key == "templates":
                title = "normal.psd  ·  " + title
            self.hints[key].configure(text=title, fg=TEAL if ok else DANGER)
        info = t(
            "Also install the required fonts for PhotoCraft. Missing files depend on the layout.",
            "Benötigte Schriften zusätzlich für PhotoCraft installieren. Fehlende Dateien hängen vom Layout ab.",
        )
        self.note.configure(text=info + ("   " + ", ".join(missing) if missing else ""))

    def save(self):
        try:
            values = {k: v.get().strip() for k, v in self.paths.items()}
            data = save_settings(**values, config=self.ws.root / CONFIG.name)
        except (ValueError, OSError) as exc:
            error(self.win, exc)
            return
        SETTINGS.clear()
        SETTINGS.update(data)
        engine.CLI = engine.find_cli()
        from proxycraft import fullart, pdf

        pdf.font_file.cache_clear()
        fullart.font.cache_clear()
        self.ws.ui.app.templates = (
            Path(values["templates"]) if values["templates"] else None
        )
        self.ws.preference()
        self.win.dismiss()
