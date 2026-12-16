import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import app
import local_engine as le


class LocalEngineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.engine = le.LocalEngine(self.root, self.root / "llama-server.exe", self.root / le.MODEL)
        self.addCleanup(self.engine.close)
        self.enterContext(patch.object(le, "MODEL_BYTES", 4))
        self.enterContext(patch.object(le, "SHA256", hashlib.sha256(b"test").hexdigest()))

    def test_verify_before_running(self):
        self.engine.bundled.write_bytes(b"oops")
        with patch.object(le.subprocess, "Popen") as start:
            with self.assertRaises(ValueError):
                self.engine.prepare()
            start.assert_not_called()
        self.assertFalse(self.engine.status()["ready"])

    def test_verified_download_with_mirror(self):
        first, second = MagicMock(), MagicMock()
        first.__enter__.return_value.iter_content.return_value = [b"oops"]
        second.__enter__.return_value.iter_content.return_value = [b"te", b"st"]
        with patch.object(le.requests, "get", side_effect=[first, second]):
            dest = le.download_model(self.engine.cache.parent, lambda size: None)
        self.assertEqual(dest.read_bytes(), b"test")
        self.assertEqual(self.engine.weights(), dest)

    def test_interrupted_download_never_installed(self):
        with patch.object(le.requests, "get", side_effect=le.requests.Timeout):
            with self.assertRaises(RuntimeError):
                le.download_model(self.engine.cache.parent, lambda size: None)
        self.assertFalse(self.engine.cache.exists())

    def test_local_prompt_and_stop(self):
        self.engine.bundled.write_bytes(b"test")
        engine = self.engine
        with patch.object(le.subprocess, "Popen") as start, patch.dict(app.APP.config, LOCAL_ENGINE=engine):
            proc = start.return_value
            proc.poll.return_value = None
            engine.http = MagicMock()
            engine.http.get.return_value.status_code = 200
            engine.http.post.return_value.json.return_value = {
                "choices": [{"finish_reason": "stop", "message": {"content": "你好"}}]}
            engine.prepare()
            out, _, errors = app.chunked_translate(le.ENDPOINT, "", le.MODEL, [{"id":1,"text":"こんにちは"}], 10, 128)
            self.assertFalse(errors)
            self.assertEqual(out, {1:"你好"})
            self.assertEqual(start.call_count, 1)
            self.assertIn("--offline", start.call_args.args[0])
            self.assertTrue(engine.http.post.call_args.args[0].startswith("http://127.0.0.1:"))
            engine.close()
            proc.terminate.assert_called_once()
