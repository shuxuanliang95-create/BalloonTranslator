"""Fetch and verify the pinned Windows CPU runtime or stage the offline weights."""
import hashlib
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

import requests

from local_engine import download_model

RUNTIME_URL = "https://github.com/ggml-org/llama.cpp/releases/download/b13335/llama-b13335-bin-win-cpu-x64.zip"
RUNTIME_SHA256 = "aca0b3e0b4869932c8ff912c44b581c607361711c81a82dac134d93301b63c49"


def extract_runtime(data, runtime, notices):
    if hashlib.sha256(data).hexdigest() != RUNTIME_SHA256:
        raise ValueError("Incorrect llama.cpp archive digest")
    runtime.mkdir(exist_ok=True)
    with ZipFile(BytesIO(data)) as src:
        names = ["llama-server.exe", "llama-server-impl.dll", "llama.dll", "llama-common.dll",
                 "mtmd.dll", "ggml-base.dll", "ggml.dll", "libomp.dll", "ggml-rpc.dll"]
        names.extend(name for name in src.namelist() if name.startswith("ggml-cpu-") and name.endswith(".dll"))
        for name in names:
            (runtime / name).write_bytes(src.read(name))
        (notices / "LICENSE-LLVM-OpenMP.txt").write_bytes(src.read("LICENSE-LLVM-OpenMP"))


if __name__ == "__main__":
    if "--weights" in sys.argv:
        download_model(Path("dist/AI"), lambda _: None)
    else:
        response = requests.get(RUNTIME_URL, timeout=(15, 120))
        response.raise_for_status()
        extract_runtime(response.content, Path("runtime"), Path("notices"))
