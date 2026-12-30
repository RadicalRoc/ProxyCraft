from dataclasses import replace
import hashlib
from io import BytesIO, StringIO
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from PIL import Image

from proxycraft import updates as up
from proxycraft.batch import Entry, Options, restore_choices, run, write_records
from proxycraft.english import read_record
from proxycraft.i18n import current, set_language, tr
from proxycraft.setup_ui import save_settings


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.version = "10.1.0"
        self.path = self.bundle()
        self.info = self.describe()
        self.payload = dict(
            tag_name=up.TAG_PREFIX + self.version,
            assets=[
                {
                    "name": up.asset_name(self.version),
                    "size": self.info.size,
                    "digest": "sha256:" + self.info.digest,
                    "browser_download_url": self.info.url,
                }
            ],
        )

    def bundle(self, extra=()):
        path = self.root / "test.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("ProxyCraft/ProxyCraft.exe", b"MZ")
            archive.writestr("ProxyCraft/ProxyCraft.ico", b"icon")
            archive.writestr("ProxyCraft/VERSION.txt", self.version.encode("ascii"))
            for entry in extra:
                # Windows normalizes backslashes when creating ZipInfo.
                info = ZipInfo(entry)
                info.filename = entry
                archive.writestr(info, b"unexpected")
        return path

    def describe(self):
        data = self.path.read_bytes()
        url = f"{up.RELEASES}/download/{up.TAG_PREFIX}{self.version}/{up.asset_name(self.version)}"
        return up.Release(
            self.version, url, hashlib.sha256(data).hexdigest(), len(data)
        )

    def test_renderer_search_finds_current_and_legacy_installations(self):
        from proxycraft import engine

        with (
            patch.dict(
                "os.environ",
                {
                    "LOCALAPPDATA": str(self.root),
                    "ProgramFiles": str(self.root),
                    "PHOTOCRAFT_CLI": "",
                },
            ),
            patch.object(engine, "SETTINGS", {}),
        ):
            legacy = self.root / "PhotoCraft/photocraft-cli.exe"
            legacy.parent.mkdir()
            legacy.touch()
            self.assertEqual(Path(engine.find_cli()), legacy)
            latest = self.root / "Programs/ArtCraft/PhotoCraft/photocraft-cli.exe"
            latest.parent.mkdir(parents=True)
            latest.touch()
            self.assertEqual(Path(engine.find_cli()), latest)
            engine.SETTINGS["cli"] = "configured"
            self.assertEqual(engine.find_cli(), "configured")

    def test_release_scope(self):
        self.assertEqual(up.release(self.payload), self.info)
        for key, value in (
            ("tag_name", "v10.1.0"),
            ("tag_name", "proxycraft-v1.2.3-beta"),
            ("draft", True),
            ("prerelease", True),
            ("assets", []),
        ):
            with self.assertRaises(ValueError):
                up.release(dict(self.payload, **{key: value}))
        for key, value in (
            ("browser_download_url", "https://example.org/package"),
            ("digest", ""),
            ("size", -1),
            ("size", True),
            ("size", up.MAX_DOWNLOAD + 1),
        ):
            with self.assertRaises(ValueError):
                up.release(
                    dict(
                        self.payload,
                        assets=[dict(self.payload["assets"][0], **{key: value})],
                    )
                )

    def test_release_query_and_install(self):
        with patch.object(
            up, "request", return_value=BytesIO(json.dumps(self.payload).encode())
        ):
            answer = up.latest()
        self.assertEqual(answer, self.info)
        self.assertTrue(answer.newer)
        events = []
        with patch.object(up, "request", return_value=BytesIO(self.path.read_bytes())):
            exe = up.install(answer, self.root, events.append)
        self.assertEqual(exe.read_bytes(), b"MZ")
        self.assertEqual(events[-1], 1)
        other = up.stage(self.path, answer, self.root)
        self.assertNotEqual(exe, other)
        self.assertTrue(exe.exists())

    def test_invalid_packages_cannot_overwrite_existing_files(self):
        marker = self.root / "before"
        marker.write_text("unchanged", encoding="utf8")
        for extra in (
            "../before",
            "ProxyCraft/../../before",
            "ProxyCraft/C:/bad",
            "ProxyCraft/x:stream",
            "ProxyCraft/x. ",
            "ProxyCraft/NUL.txt",
            "ProxyCraft/PROXYCRAFT.exe",
            "ProxyCraft/dir\\before",
            "ProxyCraft//bad",
        ):
            self.bundle([extra])
            with self.assertRaises(ValueError, msg=extra):
                up.stage(self.path, self.describe(), self.root)
        self.assertEqual(marker.read_text("utf8"), "unchanged")
        self.assertFalse((self.root / self.version).exists())

    def test_bad_digest_or_version_rejected_before_use(self):
        with self.assertRaises(ValueError):
            up.stage(self.path, replace(self.info, digest="0" * 64), self.root)
        with self.assertRaises(ValueError):
            up.stage(self.path, replace(self.info, version="11.1.0"), self.root)
        for name in (
            "beta",
            "1",
            "1.0",
            "0.1.0a",
            "01.0.0",
            "../1.0.0",
            "0.0.0/",
            "１.０.0",
        ):
            with self.assertRaises(ValueError):
                up.numbers(name)

    def test_redirect_destinations_are_restricted(self):
        redirect = up.GitHubOnly()
        for addr in (
            "https://example.org/",
            "http://github.com/download",
            "https://github.com:9090/x",
        ):
            with self.assertRaises(OSError):
                redirect.redirect_request(None, None, None, None, None, addr)

    def test_local_configuration_preserves_other_sources(self):
        config = self.root / "settings.json"
        config.write_text('{"symbols":"old","templates":["archive"]}', "utf8")
        (self.root / "normal.psd").touch()
        data = save_settings("", str(self.root), "", "", config)
        self.assertEqual(data["symbols"], "old")
        self.assertEqual(data["templates"][-1], "archive")
        self.assertEqual(data["templates"][0], str(self.root.resolve()))
        with self.assertRaises(ValueError):
            save_settings("other.exe", "", "", "", config)


class Localization(unittest.TestCase):
    def setUp(self):
        self.addCleanup(set_language, current())
        set_language("en")

    def test_english_reports_keep_paths_and_titles(self):
        record = {
            "Datei": "Ordner/Karte.png",
            "Ausgabe": "s 7 de Karte",
            "Verfahren": "Fertige Karte",
            "Platz": "Bogen 2 · Platz 5",
            "Direkt": "ja",
            "Schrift Rückseite": "Hybrid-PDF · 5 Textebenen",
        }
        file = StringIO()
        write_records(file, [record])
        text = file.getvalue()
        self.assertIn("Sheet 2 · Slot 5", text)
        self.assertIn("Type (back) = Hybrid PDF · 5 text layers", text)
        data = read_record(text.strip())
        for key in ("Datei", "Ausgabe", "Direkt", "Verfahren"):
            self.assertEqual(data[key], record[key])
        self.assertEqual(
            tr(
                "Ausgabe wählen · Kein passender Spielstein gefunden. Englischen Token-Namen prüfen."
            ),
            "Choose printing · No matching token. Check its English name.",
        )

    def test_english_report_reopens_in_german(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source = folder / "sample.png"
            Image.new("RGB", (252, 352), "white").save(source)
            job = run([Entry(source)], folder, Options(mode="ready", duplex=False))
            self.assertEqual(job.pdfs[0].name, "Print-sheets-A4.pdf")
            report = job.folder / "Print report.txt"
            self.assertTrue(report.is_file())
            set_language("de")
            items, failed = restore_choices(report, [source], threading.Event())
            self.assertEqual(items[0].path, source)
            self.assertFalse(failed)

    def test_language_does_not_change_card_data(self):
        set_language("de")
        self.assertEqual(tr("Ausgabe wählen"), "Ausgabe wählen")
        set_language("en")
        self.assertEqual(tr("Ausgabe wählen"), "Choose printing")
        self.assertEqual(
            tr("Zeile 2 – Kartennamen ergänzen."), "Line 2 – Enter a card name."
        )
