"""Exercise the print workspace with Tk and synthetic offline card data."""

import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

try:
    import tkinter as tk
except ImportError:
    tk = None


def printing(code, number, language):
    return {
        "name": "Sample",
        "id": f"12345678-9abc-4def-8123-{int(number):012d}",
        "set": code,
        "collector_number": number,
        "lang": language,
        "type_line": "Artifact",
        "layout": "normal",
        "frame": "2015",
        "image_uris": {"normal": "sample.jpg"},
    }


@unittest.skipIf(tk is None, "Tk is not installed")
class PrintWorkspaceTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"No desktop for Tk: {exc}")
        self.addCleanup(self.root.destroy)
        self.root.attributes("-alpha", 0)
        self.root.report_callback_exception = self.report_exception
        self.errors = []

        from proxycraft.app import Studio
        from proxycraft.batch_ui import BatchWindow

        init = tk.Toplevel.__init__

        def hidden(widget, *args, **kwargs):
            init(widget, *args, **kwargs)
            widget.attributes("-alpha", 0)

        stack = ExitStack()
        self.addCleanup(stack.close)
        self.folder = Path(stack.enter_context(TemporaryDirectory()))
        self.source = self.folder / "older-export.png"
        Image.new("RGB", (63, 88)).save(self.source)
        stack.enter_context(patch.object(tk.Toplevel, "__init__", hidden))
        stack.enter_context(patch("proxycraft.decks.HOME", self.folder))
        stack.enter_context(patch("proxycraft.decks.printing", printing))
        stack.enter_context(
            patch("proxycraft.batch_ui.small", lambda _: Image.new("RGB", (63, 88)))
        )
        stack.enter_context(patch.object(Studio, "demo"))
        self.app = Studio(self.root, self.folder)
        self.app.data_home = self.folder
        self.addCleanup(self.app.pool.shutdown, wait=True, cancel_futures=True)
        self.ui = self.app.workspace = BatchWindow(self.app, startup=True)
        self.addCleanup(self.close_studio)
        self.root.update()

    def close_studio(self):
        self.ui.tools.close()
        for timer in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", timer)

    def report_exception(self, exception_type, exc, traceback):
        self.errors.append(exc)

    def wait_for(self, condition):
        until = time.monotonic() + 8
        while True:
            self.root.update()
            if self.errors:
                raise self.errors[0]
            if condition():
                return
            if time.monotonic() > until:
                self.fail("Timed out waiting for the print workspace.")
            time.sleep(0.01)

    def test_select_print_add_copies_and_return_from_editor(self):
        ui = self.ui
        self.assertFalse(ui.paths)
        self.assertTrue(ui.force)
        dialog = ui.deck(
            "1 Sample (ABC) 17\n2 Sample (ABC) 23\nSideboard\n1 Sample (ABC) 44"
        )
        dialog.search()
        self.wait_for(lambda: len(dialog.rows) == 2)
        dialog.set_all(False)
        dialog.toggle(["0"])
        dialog.action.invoke()
        self.wait_for(lambda: len(ui.images) == 1)
        self.assertEqual(len(ui.paths), 1)
        self.assertTrue(ui.next_slot)
        x0, y0, x1, y1 = ui.next_slot
        with patch.object(ui, "add_card") as add:
            ui.clicked(SimpleNamespace(x=(x0 + x1) / 2, y=(y0 + y1) / 2))
            add.assert_called_once_with()
        x0, y0, x1, y1 = ui.targets[8]
        with patch.object(ui, "add_card") as add:
            ui.clicked(SimpleNamespace(x=(x0 + x1) / 2, y=(y0 + y1) / 2))
            add.assert_called_once_with((False, 8))
        gallery = ui.add_card()
        gallery.name.insert(0, "2 Sample (ABC) 23 [de]")
        gallery.find()
        self.wait_for(lambda: str(gallery.buttons[0]["state"]) == "normal")
        self.assertEqual(gallery.quantity.get(), "2")
        self.assertEqual(gallery.language.get(), "de")
        gallery.buttons[0].invoke()
        self.wait_for(lambda: len(ui.images) == 3)
        self.assertEqual(
            [e.card["collector_number"] for e in ui.choices.values()],
            ["17", "23", "23"],
        )
        self.assertEqual(len(ui.pages), 1)
        ui.single()
        self.root.update()
        self.app.close()
        self.root.update()
        self.assertEqual(ui.win.state(), "normal")
        self.assertEqual(len(ui.paths), 3)
        ui.table.selection_set("1", "2")
        ui.remove()
        self.assertEqual(len(ui.paths), 1)
        ui.table.selection_set("0")
        ui.duplicate()
        self.assertEqual(len(ui.paths), 2)
        with patch("tkinter.messagebox.askyesno", return_value=True):
            ui.clear()
        self.assertFalse(ui.paths)
        self.assertTrue(self.source.exists())
        self.assertFalse(self.errors)

    def test_open_split_pdf_matches_actual_export_record(self):
        ui = self.ui
        ui.job = SimpleNamespace(
            pdfs=[Path("Sheet-001.pdf"), Path("MDFC-001.pdf"), Path("MDFC-002.pdf")]
        )
        ui.pages = [("Vorderseite", [24])]
        ui.tools.last_positions = {24: {"Platz": "MDFC 2 · Platz 5 ↔ 5"}}
        with patch("os.startfile", create=True) as launch:
            ui.open_sheet()
            launch.assert_called_once_with(Path("MDFC-002.pdf"))

    def test_sample_project_is_offline_and_uses_a_reserved_position_on_reprint(self):
        from proxycraft.layout import move
        from pypdf import PdfReader

        ui, ws = self.ui, self.ui.tools
        ui.target = self.folder
        ws.sample()
        self.wait_for(lambda: len(ui.images) == 3)
        self.assertEqual(len(ws.rows()), 3)
        self.assertEqual(ui.options().mode, "ready")
        self.assertFalse(ui.options().online)
        ws.replace_rows(move(ws.rows(), ui.options(), 0, 8))
        ui.start([0])
        self.wait_for(lambda: ui.job and not ui.busy)
        self.assertEqual(len(ui.job.pdfs), 1)
        self.assertIn("Platz 9", ui.job.records[0]["Platz"])
        self.assertIn("50 mm", PdfReader(ui.job.pdfs[0]).pages[0].extract_text())
        self.assertFalse(ws.printed)
        self.assertEqual(len(ws.exported), 1)

    def test_close_proof_during_pending_poll_and_redraw(self):
        from proxycraft.dialogs import dialog
        from proxycraft.proof_ui import View

        win = dialog(self.ui.win, "Proof")
        view = View(win)
        self.root.update()
        called = []
        win.after(60, lambda: called.append("late"))
        cancelled = win.after(120, lambda: called.append("cancelled"))
        win.after_cancel(cancelled)
        view.schedule()
        tracked = set(win.pending_timers) | {view.timer}
        win.dismiss()
        self.root.update()
        self.assertFalse(called)
        self.assertFalse(win.pending_timers)
        self.assertFalse(tracked.intersection(self.root.tk.call("after", "info")))
        self.assertIsNone(view.split)
        self.assertIsNone(view.mark)
        self.assertIsNone(view.timer)
        self.assertFalse(self.errors)

    def test_only_use_fallback_after_explicit_selection(self):
        from proxycraft.batch import FrameReview, Result

        ui = self.ui
        dialog = ui.deck("1 Sample (ABC) 17")
        dialog.search()
        self.wait_for(lambda: len(dialog.rows) == 1)
        dialog.action.invoke()
        self.wait_for(lambda: len(ui.images) == 1)
        options = []

        def verify(files, target, settings, notify, cancel, *, preflight):
            options.append((preflight, settings.standard_frames))
            if not settings.standard_frames:
                raise FrameReview(files, {0: "Sample"}, True)
            return Result(self.folder, [{"Platz": "Bogen 1"}], [])

        with (
            patch("proxycraft.batch_ui.run", side_effect=verify),
            patch("tkinter.messagebox.askyesno", side_effect=[False, True]),
        ):
            ui.start()
            self.wait_for(lambda: not ui.busy)
            self.assertFalse(ui.standard_frames.get())
            self.assertIsNone(ui.job)
            self.assertEqual(len(ui.paths), 1)
            self.assertEqual(ui.table.set("0", "state"), "Rahmen prüfen")
            ui.start()
            self.wait_for(lambda: ui.job and not ui.busy)
            self.assertTrue(ui.standard_frames.get())
            self.assertEqual(ui.job.count, 1)
            self.assertFalse(ui.errors)
        self.assertEqual(options, [(True, False), (True, False), (True, True)])


if __name__ == "__main__":
    unittest.main()
