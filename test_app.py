"""无需模型、网络或漫画素材的回归测试。"""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageChops, ImageDraw

import app


class TranslationTests(unittest.TestCase):
    def test_cloud_ids_and_punctuation(self):
        items = [{"id": 1, "text": "一"}, {"id": 2, "text": "二"}]
        response = '完成\n```json\n[{"id":"2","zh":"他说“你好”"},{"id":1,"zh":"一"}]\n```'
        with patch.object(app, "call_chat", return_value=(response, {"total_tokens": 10})):
            result, usage, failures = app.chunked_translate("https://example.org/v1", "", "", items, 1, 50)
        self.assertEqual(result, {1: "一", 2: "他说“你好”"})
        self.assertEqual(usage["total_tokens"], 10)
        self.assertFalse(failures)

    def test_missing_part_and_invalid_translation_are_not_drawn(self):
        items = [{"id": 1, "type": "body_para", "text": "a"*900+"。\n"+"b"*500}, {"id": 2, "text": "二"}]
        response = '[{"id":"1_1","zh":"第一段"},{"id":2,"zh":null}]'
        with patch.object(app, "call_chat", return_value=(response, {})):
            result, _, failures = app.chunked_translate("https://example.org", "", "", items, 1, 50)
        self.assertEqual(result, {})
        self.assertEqual(failures[0]["ids"], ["1_2", 2])

    def test_skip_blank_and_failed_ocr(self):
        items = [{"id": 1, "text": " "}, {"id": 2, "text": "[OCR失败: error]"}]
        with patch.object(app, "call_chat") as chat:
            result, _, failures = app.chunked_translate("http://localhost:11434/api/chat", "", "", items, 1, 20)
        chat.assert_not_called()
        self.assertEqual(result, {})
        self.assertEqual(failures[0]["kind"], "ocr_error")

    def test_truncated_ollama_output(self):
        response = Mock(status_code=200)
        response.json.return_value = {"message": {"content": "不完整"}, "done_reason": "length"}
        with patch.object(app.requests, "post", return_value=response):
            with self.assertRaisesRegex(ValueError, "截断"):
                app.call_chat("http://localhost:11434/api/chat", "", "", "日本語", 5, 30)


class RenderingTests(unittest.TestCase):
    def test_horizontal_vertical_paragraph_and_dark_background(self):
        for box, kind, bg, text in [
            ((10, 20, 160, 80), "bubble", "white", "你好！"),
            ((20, 20, 75, 180), "bubble_group", "black", "这是一个测试。"),
            ((10, 10, 260, 190), "body_para", "white", "这是一段较长的正文。"*4+"\n\n下一段。"),
        ]:
            with self.subTest(box=box):
                im = Image.new("RGB", (300, 220), bg)
                before = im.copy()
                with patch.object(app, "ai_inpaint", side_effect=RuntimeError):
                    self.assertTrue(app.draw_chinese(im, box, text, kind))
                x1, y1, x2, y2 = ImageChops.difference(before, im).getbbox()
                self.assertTrue(box[0] <= x1 < x2 <= box[2])
                self.assertTrue(box[1] <= y1 < y2 <= box[3])

    def test_no_clipping_or_erasing_when_text_wont_fit(self):
        for box, kind in [((60,70,160,130), "bubble_group"), ((80,50,130,160), "bubble_group"),
                          ((20,30,100,80), "body_para")]:
            im = Image.new("RGB", (240, 240), "white")
            ImageDraw.Draw(im).rectangle(box, outline="black")
            before = im.tobytes()
            with patch.object(app, "_erase_text_boxes") as erase:
                self.assertFalse(app.draw_chinese(im, box, "这是中文翻译排版测试示例"*6, kind))
                erase.assert_not_called()
            self.assertEqual(before, im.tobytes())

    def test_horizontal_numbers_stay_together(self):
        font = app.font_for(26)
        draw = ImageDraw.Draw(Image.new("RGB", (280, 100)))
        width = font.getbbox("距离还剩2")[2]
        for number in ("20", "２０", "20.5"):
            text = f"距离还剩{number}米"
            lines = app._wrap_horizontal_cn(draw, text, font, width)
            self.assertEqual("".join(lines), text)
            self.assertTrue(any(number in line for line in lines))
        digits = "0123456789" * 2
        lines = app._wrap_horizontal_cn(draw, digits, font, width)
        self.assertGreater(len(lines), 1)
        self.assertEqual("".join(lines), digits)

    def test_punctuation_stays_with_dialogue(self):
        font = app.font_for(24)
        draw = ImageDraw.Draw(Image.new("RGB", (200, 200)))
        lines = app._wrap_horizontal_cn(draw, "真的就这些吗！？", font, 78)
        self.assertEqual("".join(lines), "真的就这些吗！？")
        self.assertTrue(lines[-1].endswith("吗！？"))
        lines = app._wrap_horizontal_cn(draw, "请看「这里」。", font, 78)
        self.assertTrue(all(not line.endswith("「") for line in lines))
        self.assertTrue(all(not line.startswith(("」","。")) for line in lines))

    def test_short_number_in_vertical_column(self):
        font = app.font_for(22)
        draw = ImageDraw.Draw(Image.new("RGB", (200, 200)))
        layout = app._layout_lines(draw, "今日20度", font, 44, 140, True, False)
        self.assertEqual([part for _, _, part in layout], ["今", "日", "20", "度"])

    def test_file_formats(self):
        for ext, expected in [("bmp", "BMP"), ("tif", "TIFF"), ("png", "PNG"), ("jpg", "JPEG")]:
            encoded = app._encode_output_image(Image.new("RGB", (10,10)), "1."+ext)
            with Image.open(io.BytesIO(encoded)) as im:
                self.assertEqual(im.format, expected)


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.APP.test_client()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(app, "WORK", Path(tmp.name)))
        self.enterContext(patch.dict(app.TASKS, {}, clear=True))
        self.enterContext(patch.dict(app.REVIEWS, {}, clear=True))

    def test_assets(self):
        for path in ("/", "/static/app.css", "/static/app.js"):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.data)
        self.assertEqual(self.client.get("/static/app.py").status_code, 404)

    def test_review_to_download(self):
        # 同步运行后台入口，模拟两页及同一页的两处异常。
        archive = io.BytesIO()
        raw = app._encode_output_image(Image.new("RGB", (260, 260), "#eeeeee"), "test.png")
        with zipfile.ZipFile(archive, "w") as book:
            for name in ("10.png", "2.png"):
                book.writestr(name, raw)
        archive.seek(0)
        with patch.object(app.threading, "Thread"):
            sid = self.client.post("/api/review_start", data={"file": (archive,"book.zip")}).json["session_id"]
        self.assertEqual(self.client.post("/api/review_translate/"+sid).status_code, 400)
        boxes = [{"id":1, "box":[60,70,160,130], "text":"一"},
                 {"id":2, "box":[5,5,15,25], "text":"二"}]
        with patch.object(app, "run_ocr", side_effect=[boxes, boxes[:1]]):
            app.run_review_ocr(sid)
        page = self.client.get(f"/api/review_page/{sid}/0").json
        self.assertEqual(page["name"], "2.png")
        page["boxes"][0]["text"] = "校正"
        self.assertTrue(self.client.post(f"/api/review_save/{sid}/0", json=page).json["ok"])
        with patch.object(app.threading, "Thread") as thread:
            response = self.client.post("/api/review_translate/"+sid,
                                        data={"endpoint":"http://localhost:11434/api/chat","key":"private-key"})
            task = response.json["task_id"]
            args = thread.call_args.kwargs["args"]
        with patch.object(app, "call_chat", side_effect=[("太长"*60,{}), RuntimeError("private-key"), ("你好",{})]):
            app.run_batch_task(*args)
        status = self.client.get("/api/batch_status/"+task).json
        self.assertEqual(status["status"], "done")
        self.assertEqual(status["failed"], 1)
        with self.client.get(status["report"]) as response:
            self.assertNotIn(b"private-key", response.data)
            report = json.loads(response.data)
        self.assertEqual(len(report["failures"]), 2)
        self.assertEqual(report["pages"][0]["regions"][0]["source"], "校正")
        self.assertFalse(report["pages"][0]["regions"][0]["drawn"])
        self.assertTrue(report["pages"][1]["regions"][0]["drawn"])
        with self.client.get(status["download"]) as response, zipfile.ZipFile(io.BytesIO(response.data)) as book:
            self.assertEqual(book.namelist(), ["2.png","10.png"])
            self.assertEqual(book.read("2.png"), raw)
            self.assertNotEqual(book.read("10.png"), raw)


class ProofreadingTests(unittest.TestCase):
    def test_columns_and_boundaries(self):
        im = Image.new("RGB", (600, 800), "white")
        cols = [{"box":[x, 80 + i, x+19, 137+i], "text":str(i)}
                for i,x in enumerate((20,42,64,86))]
        merged = app.merge_sentence_items(im, cols)
        self.assertEqual([q["text"] for q in merged], ["3210"])
        self.assertEqual(len(merged[0]["member_boxes"]), 4)
        ImageDraw.Draw(im).line((62,70,62,150), fill="black")
        self.assertEqual(len(app.merge_sentence_items(im, cols[::-1])), 2)
        self.assertEqual(len(app.merge_sentence_items(im, [cols[0], {"box":[41,103,62,160]}])), 2)

    def test_narrow_text_and_overlap(self):
        im = Image.new("RGB", (720, 640), "white")
        items = [{"id":1,"box":[18,100,230,174]}, {"id":2,"box":[70,10,116,140]}]
        failures = []
        before = im.copy()
        drawn = app._render_translations(im, items, {1:"大框",2:"这是一个用于检查中文竖排的窄框示例。"}, failures)
        self.assertEqual(drawn, {2})
        self.assertEqual(failures[0]["kind"], "region_overlap")
        self.assertEqual(failures[0]["conflict_with"], 2)
        self.assertEqual(im.crop((0,140,240,200)).tobytes(), before.crop((0,140,240,200)).tobytes())

    def test_effect_guard(self):
        im = Image.new("RGB", (600,400), "white")
        ImageDraw.Draw(im).rectangle((50,40,190,130), fill="black")
        before = im.tobytes()
        failures = []
        app._render_translations(im, [{"id":1,"box":[50,40,330,120]}], {1:"图"}, failures)
        self.assertEqual(failures[0]["kind"], "possible_effect")
        self.assertEqual(im.tobytes(), before)

    def test_override_avoids_model(self):
        rows = [{"id":1,"zh":" 手动译文 ","text":"一"},{"id":2,"text":"二","zh":" "}]
        with patch.object(app, "call_chat", return_value=("自动译文",{})) as chat:
            got,_,errors = app.chunked_translate("http://localhost:11434/api/chat","","",rows,1,80)
        self.assertEqual(chat.call_count, 1)
        self.assertEqual(got, {1:"手动译文",2:"自动译文"})
        self.assertFalse(errors)


class LongPanelTests(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (1000,1450), (201,195,193))
        self.columns = [dict(id=i+1,box=[900-26*i,800+i%4,918-26*i,940+((i*71)%460)],
                             text=f"第{i}列的测试句子。") for i in range(32)]

    def test_one_unit_in_reading_order(self):
        other = dict(id=33,box=[100,70,145,165],text="上方")
        grouped = app._merge_body_clusters(self.image, [other]+self.columns[::-1])
        self.assertEqual(len(grouped), 2)
        block = next(x for x in grouped if x.get("kind") == "long")
        self.assertEqual(block["text"].splitlines(), [r["text"] for r in self.columns])
        self.assertEqual(len(block["member_boxes"]), 32)
        confirmed = app.layout_from_manual(self.image, [block])
        self.assertEqual(len(app.build_translation_units(confirmed)), 1)
        with patch.object(app, "call_chat", return_value=("译文",{})) as chat:
            result,_,errors = app.chunked_translate("http://localhost:11434/api/chat","","",confirmed,2,1000)
        chat.assert_called_once()
        self.assertFalse(errors)
        self.assertEqual(result[block["id"]],"译文")

    def test_figure_divider_and_locked_columns(self):
        draw = ImageDraw.Draw(self.image)
        draw.line((896,790,896,1400),fill="black",width=2)
        groups = app._find_body_clusters(self.image, self.columns)
        self.assertEqual(len(groups),1)
        self.assertEqual(len(groups[0]),31)
        self.assertFalse(app._find_body_clusters(self.image, self.columns[:4]))
        self.assertFalse(app._find_body_clusters(self.image, [dict(r,locked=True) for r in self.columns]))
        self.assertFalse(app._find_body_clusters(Image.new("RGB",self.image.size,"#202020"),self.columns))

    def test_split_column_is_read_from_top(self):
        parts = [{"box":[37,110,54,150],"text":"下。"},{"box":[35,20,53,108],"text":"上"},
                 {"box":[62,20,80,150],"text":"右。"}]
        self.assertEqual(app._column_text(app._vertical_order(parts)), "右。\n上下。")

    def test_reflow_and_weight(self):
        text = "第一行。\n第二行。\n\n第三行。\n" * 40
        with patch.object(app, "_draw_styled_text", wraps=app._draw_styled_text) as draw:
            self.assertTrue(app.draw_chinese(self.image,[90,800,925,1420],text,"body_para"))
        positions = [(90+call.args[1][0],800+call.args[1][1]) for call in draw.call_args_list]
        self.assertGreaterEqual(draw.call_args_list[0].args[3].size,20)
        self.assertGreater(max(x for x,y in positions),850)
        self.assertLess(len(set(y for x,y in positions)),24)
        self.assertTrue(all(90<=x<925 and 800<=y<1420 for x,y in positions))
        self.assertEqual("".join(call.args[2] for call in draw.call_args_list),text.replace("\n",""))

    def test_paper_removes_edges_without_changing_surroundings(self):
        draw = ImageDraw.Draw(self.image)
        boxes = [c["box"] for c in self.columns]
        draw.rectangle((2,120,60,135),fill="black")
        reference = self.image.copy()
        for x,y,r,b in boxes:
            draw.rectangle((x-2,y-2,r+1,b+1),fill="black")
        app._erase_text_boxes(self.image,boxes,mode="panel")
        self.assertIsNone(ImageChops.difference(self.image,reference).getbbox())

    def test_probabilities_not_normalized_twice(self):
        engine = app.PPOMangaOCR.__new__(app.PPOMangaOCR)
        engine.vocab = ["","字","文"]
        values = app.np.array([[.01,.98,.01],[.01,.98,.01],[.01,.01,.98]])
        text,confidence=engine._decode(values)
        self.assertEqual(text, "字文")
        self.assertAlmostEqual(confidence,.98)
