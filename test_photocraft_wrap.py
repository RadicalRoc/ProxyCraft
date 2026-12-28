"""Offline checks for edition-dependent wrapping, without card artwork."""

import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from photocraft_engine import styled
from photocraft_wrap import Row, ink_rows, match_lines, printing_plan, flavor_plan, recover


class WrapTests(unittest.TestCase):
    def test_sol_ring_frc_21(self):
        # Measured row widths from this printing. In particular the last
        # line begins with "way," even though that word fits on line two.
        text, runs = styled("{T}: Add {C}{C}.")
        flavor = (
            "Jace could see the sunlight in his "
            "Multiverse, but somewhere along the way, he lost the feel of its warmth."
        )
        start = len(text) + 1
        runs.append(dict(start=start, end=start + len(flavor), italic=True))
        combined = text + "\n" + flavor
        rows = [Row(745, 202), Row(813, 489), Row(849, 549), Row(886, 511)]
        plan = match_lines(combined, runs, rows)
        self.assertEqual(
            plan.text.splitlines(),
            [
                text,
                "Jace could see the sunlight in his",
                "Multiverse, but somewhere along the",
                "way, he lost the feel of its warmth.",
            ],
        )
        self.assertEqual(plan.text[:start], combined[:start])
        for r in runs[:-1]:
            section = slice(r["start"], r["end"])
            self.assertEqual(plan.text[section], combined[section])

    def test_measurement_skips_stamp_divider_and_pt(self):
        im = Image.new("L", (744, 1040), 240)
        draw = ImageDraw.Draw(im)
        draw.rectangle((66, 700, 400, 723), fill=15)
        draw.line((70, 748, 675, 748), fill=90, width=2)
        draw.rectangle((66, 781, 366, 803), fill=15)
        draw.rectangle((600, 920, 677, 943), fill=15)
        draw.rectangle((320, 940, 404, 957), fill=15)
        self.assertEqual(ink_rows(im, True), (Row(724, 338), Row(804, 304)))
        self.assertEqual(ink_rows(Image.new("L", (744, 1040), 0), False), ())

    def test_preserve_manual_paragraphs_and_reject_bad_widths(self):
        self.assertIsNone(match_lines("First\nSecond", [], [Row(710, 170)]))
        self.assertIsNone(match_lines("Too short", [], [Row(710, 620)]))
        self.assertIsNone(match_lines("No reference", [], []))
        self.assertIsNone(match_lines("Text  with spacing", [], [Row(710, 320)]))

    def test_short_name_does_not_replace_rules(self):
        text = "Rielle gets +1/+0 for each instant and sorcery card in your graveyard."
        rows = (Row(701, 544), Row(732, 586))
        plan = recover(text, [], rows, {"name": "Rielle, the Everwise", "lang": "en"})
        self.assertEqual(plan.text, text.replace("each instant", "each\ninstant"))

    def test_independent_flavor_and_attribution(self):
        flavor = "No one really knows how deep the waters go beneath Undercity, or what amorphous horrors lurk within."
        rows = (Row(807, 239), Row(872, 599), Row(906, 562), Row(939, 264))
        plan = flavor_plan({"flavor_text": flavor}, "Custom rules.\n" + flavor, rows)
        self.assertTrue(plan.flavor_only)
        self.assertEqual(plan.text.splitlines()[0], "Custom rules.")
        self.assertEqual(plan.text.splitlines()[-1], "horrors lurk within.")
        self.assertIsNone(flavor_plan({"flavor_text": flavor}, plan.text, rows[1:]))

    @patch("photocraft_wrap.fetch", side_effect=OSError("offline"))
    def test_edited_or_missing_reference(self, fetch):
        card = dict(frame="2015", image_uris={"png": "sample"})
        self.assertIsNone(printing_plan(dict(card, _custom_text=True), "Custom text", []))
        fetch.assert_not_called()
        self.assertIsNone(printing_plan(card, "Rules", []))
        fetch.assert_called_once()
