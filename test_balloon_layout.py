"""Regression tests for spoken dialogue, decorative lettering and reading order."""

import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

import app
from bubble_layout import dialogue_candidates, prepare_balloons


def row(n, box, text):
    return {"id": n, "box": box, "text": text, "kind": "bubble", "member_boxes": [box]}


class BalloonTests(unittest.TestCase):
    def test_two_joined_lobes_and_one_paragraph(self):
        page = Image.new("RGB", (800, 1100), "#343241")
        draw = ImageDraw.Draw(page)
        for box in [(400, 32, 570, 311), (299, 205, 458, 444)]:
            draw.ellipse(box, fill="#eeebeb")
        cols = [
            row(1, [505, 97, 525, 163], "今"),
            row(2, [475, 95, 495, 236], "日"),
            row(3, [445, 93, 465, 252], "は"),
            row(4, [382, 266, 401, 401], "晴"),
            row(5, [352, 267, 371, 380], "れ"),
        ]
        block = dict(row(6, [38, 660, 750, 1040], "本文"), kind="long")
        out = prepare_balloons(page, cols[::-1] + [block])
        self.assertEqual([i["text"] for i in out], ["今日は", "晴れ", "本文"])
        self.assertEqual(out[-1], block)
        self.assertEqual(out[0]["member_boxes"], [q["box"] for q in cols[:3]])
        self.assertEqual(len(app.build_translation_units(app.layout_from_manual(page, out))), 3)
        self.assertEqual(len(app.build_translation_layout(page, cols)), 2)
        before = page.copy()
        lettered = app.layout_from_manual(page, out[:2])
        failures = []
        self.assertEqual(
            app._render_translations(
                page, lettered, {1: "今天的天气真好啊", 4: "一起去散步吧"}, failures
            ),
            {1, 4},
        )
        self.assertFalse(failures)
        for item in lettered:
            self.assertGreater(item["font_size"], 21)
            self.assertGreaterEqual(before.crop(item["box"]).convert("L").getextrema()[0], 168)
        self.assertEqual(page.crop((0, 0, 298, 500)).tobytes(), before.crop((0, 0, 298, 500)).tobytes())

    def test_gutter_locks_and_independent_growth(self):
        im = Image.new("RGB", (700, 900), "white")
        ImageDraw.Draw(im).line((247, 0, 247, 340), fill="black", width=2)
        first = row(1, [252, 60, 270, 195], "右")
        second = row(2, [223, 60, 242, 195], "左")
        locked = dict(row(3, [194, 60, 212, 195], "固定"), locked=True)
        out = prepare_balloons(im, [second, first, locked])
        self.assertEqual(len(out), 3)
        self.assertGreater(out[0]["box"][0], 247)
        self.assertLess(out[1]["box"][2], 247)
        self.assertGreaterEqual(out[1]["box"][0], 212)
        self.assertEqual(out[2], locked)

    def test_outside_sound_stays_on_art_and_not_in_prompt(self):
        im = Image.new("RGB", (800, 1100), "#4d5469")
        draw = ImageDraw.Draw(im)
        draw.ellipse([380, 70, 514, 305], fill="white", outline="black", width=2)
        spoken = row(1, [435, 131, 457, 247], "ドキッ")
        outside = row(2, [535, 120, 593, 265], "ドキッ")
        draw.line([546, 129, 574, 250], fill="white", width=5)
        raw = im.crop(outside["box"]).tobytes()
        with patch.object(app, "get_pp_ocr") as ocr:
            ocr.return_value.ocr_page.return_value = [spoken, outside]
            kept = app.run_ocr(im)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["box"], spoken["box"])
        items = app.layout_from_manual(im, prepare_balloons(im, kept))
        with patch.object(app, "call_chat", return_value=("心跳", {})) as chat:
            trans, _, errors = app.chunked_translate(
                "http://localhost:11434/api/chat", "", "", items, 1, 80
            )
            chat.assert_called_once()
        self.assertEqual(app._render_translations(im, items, trans, errors), {1})
        self.assertEqual(im.crop(outside["box"]).tobytes(), raw)
        self.assertFalse(errors)

    def test_sounds_on_paper_and_short_replies(self):
        im = Image.new("RGB", (800, 1100), "white")
        box = [150, 206, 230, 270]
        for text in ["ガッ", "ドーン！", "ゴゴゴ", "ざわざわ", "ﾊﾞﾀﾝ", "ぎゅっ"]:
            fx = row(1, box, text)
            self.assertFalse(dialogue_candidates(im, [fx]), text)
            self.assertTrue(dialogue_candidates(im, [dict(fx, locked=True)]))
            self.assertTrue(dialogue_candidates(im, [dict(fx, kind="long")]))
        for text in ["えっ！？", "うん", "ハイ", "！", "今日はいい天気だ。"]:
            self.assertTrue(dialogue_candidates(im, [row(1, box, text)]), text)
        ImageDraw.Draw(im).ellipse([104, 155, 270, 320], outline="black", width=3)
        self.assertTrue(dialogue_candidates(im, [row(1, box, "ガッ")]))
