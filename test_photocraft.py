"""Run with python -m unittest test_photocraft."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from photocraft import lookup
from photocraft_engine import ROOT, child, get_frame_details, render, styled, validate


class PhotoCraftTests(unittest.TestCase):
    def setUp(self):
        self.card = json.loads((ROOT / "photocraft_demo.json").read_text("utf8"))

    def test_proxyshop_frames(self):
        self.assertEqual(get_frame_details(self.card)["background"], "U")
        self.card["mana_cost"] = "{W}{U}"
        self.assertEqual(get_frame_details(self.card)["pinlines"], "WU")
        self.assertEqual(get_frame_details(self.card)["twins"], "Gold")
        self.card.update(type_line="Artifact", mana_cost="{2}")
        self.assertEqual(get_frame_details(self.card)["background"], "Artifact")

    def test_mana(self):
        text, runs = styled("Äther {2}{U}{W}, {T}")
        self.assertEqual(text, "Äther o2ouow, ot")
        self.assertEqual("".join(text[r["start"]:r["end"]] for r in runs), "o2ouowot")
        self.assertEqual(len({r["color"] for r in runs[1::2]}), 4)

    def test_unknown_symbol(self):
        with self.assertRaises(ValueError):
            styled("{UNKNOWN}")

    def test_unsupported_layout(self):
        with self.assertRaises(ValueError):
            validate(dict(self.card, layout="transform"))

    def test_ambiguous_template(self):
        with self.assertRaises(ValueError):
            child([dict(name="Art"), dict(name="Art")], "Art")

    @patch("photocraft.urlopen")
    def test_wrong_edition(self, urlopen):
        card = dict(self.card, set="xxx", collector_number="42", lang="de")
        urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(card)
        with self.assertRaises(ValueError):
            lookup("abc", "42", "de")

    def test_no_overwrites(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "existing.png"
            original = target.with_suffix(".pcraft")
            original.write_bytes(b"untouched")
            with self.assertRaises(FileExistsError):
                render(self.card, original, original, target)
            self.assertEqual(original.read_bytes(), b"untouched")
            self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
