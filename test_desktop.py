"""Portable GUI and output regression checks. No native window required."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

import app
import desktop


class DesktopTests(unittest.TestCase):
    def test_review_box_recovers_cropped_ink_only(self):
        page = Image.new("RGB", (240, 100), "white")
        draw = ImageDraw.Draw(page)
        draw.rectangle((50, 22, 65, 70), fill="black")
        draw.rectangle((86, 33, 107, 74), fill="black")
        draw.line((116, 0, 116, 99), fill="black", width=2)
        box = app._review_bounds(page, [55, 30, 110, 70])
        self.assertEqual(box, [48, 20, 110, 77])
        self.assertEqual(app.layout_from_manual(page, [{"id": 1, "box": [55, 30, 110, 70]}])[0]["box"],
                         [55, 30, 110, 70])

    def test_desktop_template(self):
        with app.APP.app_context():
            html = app.render_template("index.html", desktop=True)
        for element in ("model", "quick", "ocrfile", "ocrbtn", "editorWrap", "translatebtn", "openTask"):
            self.assertEqual(html.count(f'id="{element}"'), 1)
        self.assertIn("/desktop.js", html)
        self.assertNotIn("API Key", html)

    def test_output_format_and_task_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = root / "report.json"
            report.write_bytes(b"{}")
            archive = root / "book.zip"
            for count in (1, 2):
                with zipfile.ZipFile(archive, "w") as book:
                    for i in range(count):
                        book.writestr(f"book/{i}.png", b"page")
                name = desktop.save_result(root / "Results", str(count), archive, report)
                out = root / "Results" / name
                self.assertEqual((out / "校对报告.json").read_bytes(), b"{}")
                if count == 1:
                    self.assertEqual((out / "翻译结果.png").read_bytes(), b"page")
                else:
                    self.assertEqual((out / "翻译结果.zip").read_bytes(), archive.read_bytes())
            self.assertEqual(len(list((root / "Results").iterdir())), 2)
