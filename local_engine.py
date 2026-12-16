"""Managed CPU translator for the portable desktop build."""
import hashlib
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time

import requests

MODEL = "Hy-MT2-1.8B-Q4_K_M.gguf"
MODEL_BYTES = 1133080448
SHA256 = "dc5f44fcf1fa496ee7ad725982c0c8c553a4de00259b53af84c4b89fb0c06699"
REVISION = "6c541cd9ceb0f6ae60efb2c29fb597a498203db1"
ENDPOINT = "local://hy-mt2/api/chat"


def verify(path):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != SHA256:
            raise ValueError("模型校验未通过，请重新下载完整包。")


def download_model(directory, progress):
    """Publish a complete, verified file even when two windows download concurrently."""
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / MODEL
    for host in ("huggingface.co", "hf-mirror.com"):
        url = f"https://{host}/tencent/Hy-MT2-1.8B-GGUF/resolve/{REVISION}/{MODEL}?download=true"
        try:
            progress(0)
            with tempfile.TemporaryDirectory(dir=directory) as temp:
                stage = Path(temp) / MODEL
                with requests.get(url, stream=True, timeout=(15, 90)) as response:
                    response.raise_for_status()
                    with stage.open("wb") as output:
                        for block in response.iter_content(1024 * 1024):
                            if output.tell() + len(block) > MODEL_BYTES:
                                raise ValueError("模型大小异常")
                            output.write(block)
                            progress(output.tell())
                verify(stage)
                os.replace(stage, dest)
                return dest
        except (requests.RequestException, ValueError):
            continue
    raise RuntimeError("下载或校验失败，请检查网络后重试，或使用完整离线包。")


class LocalEngine:
    def __init__(self, base, binary=None, bundled=None):
        root = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
        self.binary = binary or Path(__file__).resolve().parent / "runtime" / "llama-server.exe"
        self.bundled = bundled or root / "AI" / MODEL
        self.cache = base / "AI" / MODEL
        self.lock = threading.Lock()
        self.proc = None
        self.closed = False
        self.invalid = set()
        self.download = {"busy": False, "percent": 0, "error": ""}
        self.http = requests.Session()
        self.http.trust_env = False

    def weights(self):
        for path in (self.bundled, self.cache):
            if path not in self.invalid and path.is_file() and path.stat().st_size == MODEL_BYTES:
                return path
        return None

    def status(self):
        return dict(self.download, supported=self.binary.is_file(), ready=self.weights() is not None)

    def start_download(self):
        with self.lock:
            if self.download["busy"] or self.weights() or self.closed:
                return
            self.download = {"busy": True, "percent": 0, "error": ""}
            threading.Thread(target=self._download, daemon=True).start()

    def _download(self):
        def update(size):
            self.download["percent"] = int(100 * size / MODEL_BYTES)
        try:
            download_model(self.cache.parent, update)
            self.invalid.discard(self.cache)
        except OSError:
            self.download["error"] = "无法保存模型，请检查磁盘空间和目录权限。"
        except RuntimeError as exc:
            self.download["error"] = str(exc)
        finally:
            self.download["busy"] = False

    def prepare(self):
        with self.lock:
            if self.closed:
                raise RuntimeError("软件正在退出")
            if self.proc and self.proc.poll() is None:
                return
            path = self.weights()
            if not path:
                raise RuntimeError("未找到模型，请完整解压或在窗口内下载模型。")
            try:
                verify(path)
            except ValueError:
                self.invalid.add(path)
                raise
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            self.url = f"http://127.0.0.1:{port}"
            token = secrets.token_hex(32)
            self.http.headers["Authorization"] = "Bearer " + token
            command = [str(self.binary), "--host", "127.0.0.1", "--port", str(port),
                       "--offline", "--no-webui", "--no-warmup", "--api-key", token,
                       "-c", "4096", "-np", "1", "-t", str(min(8, os.cpu_count() or 2)),
                       "-m", str(path)]
            self.proc = subprocess.Popen(command, cwd=self.binary.parent, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline and not self.closed:
                if self.proc.poll() is not None:
                    break
                try:
                    if self.http.get(self.url + "/health", timeout=1, allow_redirects=False).status_code == 200:
                        return
                except requests.RequestException:
                    pass
                time.sleep(0.2)
            self._stop()
            raise RuntimeError("内置翻译引擎启动失败，请检查可用内存和 Microsoft VC++ x64 运行库。")

    def chat(self, prompt, timeout, maxout):
        self.prepare()
        data = {"messages": [{"role": "user", "content": prompt}], "temperature": 0.7,
                "top_p": 0.6, "top_k": 20, "repeat_penalty": 1.05, "seed": 42,
                "max_tokens": int(maxout), "stream": False}
        r = self.http.post(self.url + "/v1/chat/completions", json=data, timeout=timeout,
                           allow_redirects=False)
        r.raise_for_status()
        result = r.json()
        choice = result["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise ValueError("内置模型未完整输出译文")
        return choice["message"]["content"], result.get("usage", {})

    def _stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc = None

    def close(self):
        self.closed = True
        with self.lock:
            self._stop()
            self.http.close()
