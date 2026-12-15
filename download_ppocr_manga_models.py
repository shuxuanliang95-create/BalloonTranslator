"""Fetch a verified PP-OCR snapshot and retain the v12.6 local filenames."""
import hashlib
import os
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent / "models" / "PP-OCRv6_manga"
REPO = "Kellenok/PP-OCRv6_manga"
REV = "d65838996a00ef6b1c73ca3a700d7a8c5fbbef8a"
FILES = {
    "det/manga_det.onnx": "97c434ae8deaad83513fb132b605d5085a3af8ffac2cb15e2aa096815c206172",
    "rec/manga_rec.onnx": "5288bd221a9a047c6b7d1ff56bb98de8c875fb613df98ebe8754946448bda540",
    "ppocrv6_dict.txt": "4f0f8971ecb95e3a4d278985d6eaac154413e81fda0b4c941db17389580e9e9b",
}


def fetch(root=ROOT):
    for name, expected in FILES.items():
        dest = root / name.replace(".onnx", "_v0.2.onnx")
        if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == expected:
            print("[OK]", name)
            continue
        if dest.exists():
            raise RuntimeError(f"本地已有其他版本，请先备份并移走 {dest}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        temp = dest.with_suffix(dest.suffix + ".part")
        for host in ("huggingface.co", "hf-mirror.com"):
            try:
                print("Downloading", name, host, flush=True)
                digest = hashlib.sha256()
                with requests.get(f"https://{host}/{REPO}/resolve/{REV}/{name}",
                                  stream=True, timeout=(15, 90)) as response:
                    response.raise_for_status()
                    with temp.open("wb") as out:
                        for chunk in response.iter_content(1024 * 256):
                            digest.update(chunk)
                            out.write(chunk)
                if digest.hexdigest() != expected:
                    raise ValueError("模型校验失败")
                os.replace(temp, dest)
                break
            except (requests.RequestException, ValueError) as error:
                print(host, type(error).__name__)
            finally:
                temp.unlink(missing_ok=True)
        else:
            raise RuntimeError(f"无法下载并验证 {name}，请检查网络后重试。")


if __name__ == "__main__":
    fetch()
    print("PP-OCRv6_manga OK")
