"""Offline checks for the print workspace, font resources and view-only geometry."""

import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader

from proxycraft import catalog, typefaces
from proxycraft.batch import Entry
from proxycraft.calibration import target
from proxycraft.icons import PATHS, _masks
from proxycraft.sample import sample_pdf


class InterfaceTests(unittest.TestCase):
    def test_import_limits_show_localized_help_and_retain_job_context(self):
        from proxycraft import i18n
        from proxycraft.notices import error_text

        prefix = "Cloud Navigator\n"
        why = (
            "doc.open /   PSD import needs an estimated 922028224 bytes of pixel memory"
        )
        soft = (
            why
            + " (soft limit 711266304 bytes, hard limit 936102912 bytes); explicit approval required"
        )
        hard = (
            why
            + "; limit is 472010752 bytes. About 706 MiB of memory is free. Close other apps and try again"
        )
        self.addCleanup(i18n.set_language, i18n.current())
        for language, key in (("en", "Ctrl+C"), ("de", "Strg+C")):
            i18n.set_language(language)
            for error, limit in ((soft, "678 MiB"), (hard, "450 MiB")):
                message = error_text(prefix + error + "\n2/3")
                self.assertIn("880 MiB", message)
                self.assertIn(limit, message)
                self.assertIn(key, message)
                self.assertTrue(message.startswith(prefix))
                self.assertTrue(message.endswith("\n2/3"))
            self.assertEqual(
                error_text("doc.open / Missing file"), "doc.open / Missing file"
            )

    def test_workspace_icons_are_drawings_with_transparency(self):
        masks = _masks()
        self.assertEqual(set(PATHS), set(masks))
        for name, mask in masks.items():
            with self.subTest(name=name):
                self.assertEqual(mask.mode, "L")
                self.assertEqual(mask.getextrema(), (0, 255))
                self.assertGreater(mask.getbbox()[2], mask.width // 2)

    def test_only_card_fonts_in_builtin_test_prints(self):
        for doc in (sample_pdf(2, "Type"), target()):
            for page in PdfReader(io.BytesIO(doc)).pages:
                fonts = page["/Resources"]["/Font"].values()
                self.assertTrue(fonts)
                for obj in fonts:
                    font = obj.get_object()
                    name = str(font["/BaseFont"])
                    self.assertTrue(
                        "BelerenProxy" in name or "PlantinMTPro" in name, name
                    )
                    self.assertIn("/FontFile2", font["/FontDescriptor"])
                self.assertIn("63 × 88 mm", page.extract_text())

    def test_offline_sample_falls_back_to_beleren_only(self):
        typefaces.test_print_faces.cache_clear()
        self.addCleanup(typefaces.test_print_faces.cache_clear)
        with patch.object(typefaces, "BODY_FILE", "no-such-body-face.ttf"):
            title, text = typefaces.test_print_faces()
            self.assertEqual(title, text)
            pdf = PdfReader(io.BytesIO(sample_pdf(0, "Maßstab")))
            page = pdf.pages[0]
            self.assertIn("Maßstab", page.extract_text())
            self.assertIn("50 mm", page.extract_text())
            faces = page["/Resources"]["/Font"].values()
            self.assertEqual(len(faces), 1)
            self.assertIn(
                "BelerenProxy", str(next(iter(faces)).get_object()["/BaseFont"])
            )

    def test_stage_scale_fits_sheet_and_pan_cannot_lose_it(self):
        from proxycraft.stage import axis, fit_scale

        for w, h in ((435, 430), (980, 800), (1100, 1700), (1500, 650)):
            with self.subTest(w=w, h=h):
                scale = fit_scale(w, h)
                self.assertLessEqual(210 * scale, w - 36 + 1e-6)
                self.assertLessEqual(297 * scale, h - 28 + 1e-6)
                self.assertEqual(axis(999, 210 * scale, w), 0)
                zoom = 297 * scale * 3
                other = axis(1e6, zoom, h)
                self.assertEqual(axis(-1e6, zoom, h), -other)
                self.assertGreaterEqual((h + zoom) / 2 - other, min(h - 12, zoom))

    def test_queue_access_is_offline_and_skips_corrupt_images(self):
        from proxycraft.queue_ui import cached_thumbnails

        with (
            TemporaryDirectory() as work,
            patch.object(catalog, "HOME", Path(work)),
            patch.object(catalog, "urlopen") as network,
        ):
            entries = []
            for key in range(3):
                url = f"https://cards.scryfall.io/normal/test{key}.jpg"
                card = {"image_uris": {"normal": url}}
                entries.append((key, Entry(Path(work) / f"{key}.json", card), 0))
                saved = catalog.cache_file(url, "jpg")
                saved.parent.mkdir(exist_ok=True)
                if key == 0:
                    Image.new("RGB", (64, 88), "teal").save(saved)
                if key == 1:
                    saved.write_bytes(b"partial")
            thumbnails = dict(cached_thumbnails(entries))
            self.assertEqual(list(thumbnails), [0])
            self.assertEqual(thumbnails[0].size, (20, 28))
            network.assert_not_called()

    def test_queue_ellipsizes_names_but_keeps_set_and_collector_number(self):
        from proxycraft.queue_ui import compact_set, fit

        self.assertEqual(compact_set("DF TST  25a  ·  DE"), "TST 25a")
        self.assertEqual(fit("Sample", 6, len), "Sample")
        self.assertEqual(fit("Sample", 4, len), "Sam…")
        self.assertEqual(compact_set("Bogen 3 · Platz 5"), "3 · 5")
        self.assertEqual(compact_set("MDFC 2 · Slot 9 / 7"), "DF 2 · 9")


if __name__ == "__main__":
    unittest.main()
