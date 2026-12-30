"""Offline release smoke test. Never include a path, deck entry or account in the report."""

from io import BytesIO
from pathlib import Path
import tempfile
import sys
import tkinter as tk

from PIL import Image
from pypdf import PdfReader

from proxycraft import __version__
from proxycraft.calibration import target
from proxycraft.catalog import ROOT, cv2, np
from proxycraft.engine import CLI
from proxycraft.i18n import current
from proxycraft.media import write_json
from proxycraft.setup_ui import missing_fonts, template_folder


def check(report):
    if report.suffix.lower() != ".json" or report.exists():
        raise ValueError("Choose a new JSON file")
    values = {
        "app": "ProxyCraft",
        "version": __version__,
        "language": current(),
        "standalone": bool(getattr(sys, "frozen", False)),
        "ok": False,
    }
    root = None
    studio = None
    try:
        from proxycraft.app import Studio, desktop
        from proxycraft.batch_ui import BatchWindow
        from proxycraft.preview import pdf_thumbnail
        from proxycraft.batch import run
        from proxycraft.project import save, load
        from proxycraft.sample import sample_project
        from proxycraft import art_ui, proof_ui, updates, update_ui, studio_tools
        import resvg_py

        values["tools"] = all(
            (resvg_py, art_ui, proof_ui, updates, update_ui, studio_tools)
        )
        values["graphics"] = bool(cv2.getVersionString() and np.__version__)
        values["renderer"] = Path(CLI).is_file()
        values["missing_font_files"] = missing_fonts()
        values["standard_frame"] = bool(template_folder())
        with Image.open(ROOT / "assets" / "ProxyCraft.ico") as im:
            values["icon_sizes"] = sorted(w for w, h in im.ico.sizes() if w == h)
        values["calibration_pages"] = len(PdfReader(BytesIO(target())).pages)
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            project = sample_project(folder)
            loaded = load(save(folder / "sample.proxycraft", project), folder / "test")
            job = run(loaded.rows, folder, loaded.options)
            pdf = PdfReader(job.pdfs[0])
            values["sheet"] = (
                job.count == 3
                and len(pdf.pages) == 1
                and "50 mm" in pdf.pages[0].extract_text()
            )
            values["pdf_preview"] = max(pdf_thumbnail(loaded.rows[0].path).size) >= 479
            root = desktop()
            root.withdraw()
            root.attributes("-alpha", 0)
            studio = Studio(root, folder)
            studio.data_home = folder
            studio.autosave = False
            ui = studio.workspace = BatchWindow(studio, startup=True)
            ui.win.attributes("-alpha", 0)
            root.update()
            values["desktop"] = bool(ui.win.winfo_exists() and len(ui.pages) == 1)
            values["drop"] = ui.tools.extension
            ui.tools.close()
            values["ok"] = all(
                [
                    values["tools"],
                    values["graphics"],
                    values["desktop"],
                    values["sheet"],
                    values["pdf_preview"],
                    values["calibration_pages"] == 2,
                    256 in values["icon_sizes"],
                ]
            )
    except Exception as exc:
        values["exception"] = type(exc).__name__
        raise
    finally:
        if studio:
            studio.pool.shutdown(wait=True, cancel_futures=True)
        if root:
            try:
                root.destroy()
            except tk.TclError:
                pass
        write_json(report, values)
    if not values["ok"]:
        raise RuntimeError("ProxyCraft diagnostics failed")
