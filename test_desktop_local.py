"""Regression checks for desktop settings, glossary, and selective retry."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
import app
import desktop_local as local


class LocalSettingsTests(unittest.TestCase):
    def test_local_port(self):
        for setting, address in (("localhost:11440", "127.0.0.1:11440"),
                                 ("http://0.0.0.0:12345", "127.0.0.1:12345"),
                                 ("http://[::1]:8181", "[::1]:8181"),
                                 ("192.0.2.1:11499", "127.0.0.1:11434"),
                                 ("localhost:bad", "127.0.0.1:11434")):
            with self.subTest(host=setting), patch.dict(os.environ, OLLAMA_HOST=setting):
                self.assertEqual(local.ollama_base(), "http://" + address)

    def test_model_variants(self):
        for model in ("hy-mt2-7b:latest", "owner/Hy-MT2-7B-GGUF:q4", "hymt2:7b-q5"):
            self.assertTrue(local.is_hy_7b(model))
        self.assertFalse(local.is_hy_7b("hy-mt2:1.7b"))
        self.assertFalse(local.is_hy_7b("hy-mt2-7billion"))

    def test_local_models_only(self):
        with patch.object(local.requests, "Session") as session:
            http = session.return_value.__enter__.return_value
            http.get.return_value.status_code = 200
            http.get.return_value.json.return_value = {"models":[
                None, {"name":None}, {"name":"a:cloud"}, {"name":"a:10b-cloud"},
                {"name":"b:latest", "remote_host":"external"}, {"name":"tiny-embed:latest"},
                {"name":"other"}, {"model":"test/hy-mt2:7b"}, {"name":"other"}]}
            result = local.discover_ollama()
            self.assertEqual(result["models"], ["other","test/hy-mt2:7b"])
            self.assertEqual(result["preferred"], "test/hy-mt2:7b")
            self.assertFalse(http.trust_env)
            self.assertFalse(http.get.call_args.kwargs["allow_redirects"])

    def test_atomic_preferences(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"prefs.json"
            path.write_text("{", encoding="utf-8")
            self.assertEqual(local.load_preferences(path)["terms"], "")
            local.save_preferences(path, dict(model="custom", terms="白＝白色", secret="private"))
            self.assertNotIn("private", path.read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                local.save_preferences(path, dict(model="bad", terms="白=一\n白=二"))
            saved = local.load_preferences(path)
            self.assertEqual(saved["model"], "custom")
            self.assertEqual(local.parse_terms(saved["terms"]), {"白":"白色"})


class ReuseTests(unittest.TestCase):
    def translate(self, rows, **options):
        return app.chunked_translate("http://localhost:11434/api/chat", "", "example", rows, 2, 64, **options)

    def test_exact_term_and_manual_override(self):
        rows = [{"id":1,"text":"猫"}, {"id":2,"text":"猫", "zh":"手动"}]
        with patch.object(app, "call_chat") as chat:
            translations, usage, errors = self.translate(rows, terms={"猫":"小猫"})
        chat.assert_not_called()
        self.assertEqual(translations, {1:"小猫", 2:"手动"})
        self.assertFalse(errors)
        self.assertEqual(usage["total_tokens"], 0)

    def test_term_selection_and_per_job_cache(self):
        rows = [{"id":i,"text":"猫です"} for i in (1,2)]
        with patch.object(app, "call_chat", return_value=("是小猫", {"total_tokens":11})) as chat:
            translations, usage, _ = self.translate(rows, terms={"猫":"小猫","馬":"小马"}, cache={})
            self.assertEqual(chat.call_count, 1)
            prompt = chat.call_args.args[3]
            self.assertIn("猫 翻译为 小猫", prompt)
            self.assertNotIn("小马", prompt)
            self.assertEqual(translations, {1:"是小猫",2:"是小猫"})
            self.assertEqual(usage["total_tokens"], 11)
            self.translate(rows, cache={})
            self.assertEqual(chat.call_count, 2)

    def test_retry_only_missing_and_keep_manual(self):
        boxes = [{"id":i, "box":[0,0,100,40],"text":s} for i,s in enumerate(("甲","乙","丙"),1)]
        boxes[-1]["zh"] = "我的译文"
        review = {"pages":[{"name":"page","boxes":boxes}]}
        with patch.object(app, "call_chat", side_effect=[("成功",{}),RuntimeError("fail"),("重试成功",{})]) as chat:
            first,_,errors = self.translate(boxes, cache={})
            self.assertEqual(errors[0]["ids"], [2])
            regions = [dict(id=x["id"], box=x["box"], source=x["text"], machine_model="first",
                            translation=first.get(x["id"])) for x in boxes]
            app._restore_results(review, [dict(name="page",regions=regions)])
            self.assertEqual([x["id"] for x in boxes if app._can_translate(x)], [2])
            second,_,errors = self.translate(boxes, cache={})
            self.assertEqual(chat.call_count, 3)
            self.assertEqual(second, {1:"成功",2:"重试成功",3:"我的译文"})
            self.assertFalse(errors)

    def test_restored_effect_stays_protected(self):
        image = Image.new("RGB", (500,200), "white")
        ImageDraw.Draw(image).rectangle((0,0,160,60),fill="black")
        rows = [dict(id=1,box=[0,0,300,60], zh="示例", machine_model="test")]
        errors = []
        self.assertFalse(app._render_translations(image, rows, {1:"示例"}, errors))
        self.assertEqual(errors[0]["kind"], "possible_effect")
