"""Local-only desktop preferences and Ollama discovery."""
import json
import os
import re
import tempfile
from urllib.parse import urlsplit

import requests


def ollama_base():
    """Respect a custom local port without following remote OLLAMA_HOST targets."""
    host = os.getenv("OLLAMA_HOST", "").strip()
    default = "http://127.0.0.1:11434"
    try:
        uri = urlsplit(host if "://" in host else "http://" + host)
        if uri.scheme != "http" or uri.hostname not in {"localhost", "127.0.0.1", "0.0.0.0", "::1", "::"}:
            return default
        address = "[::1]" if ":" in uri.hostname else "127.0.0.1"
        return f"http://{address}:{uri.port or 11434}"
    except ValueError:
        return default


def is_hy_7b(name):
    return bool(re.search(r'hy[-_. ]?mt[-_. ]?2[-_. :/]+7b(?:\b|_)', name, re.I))


def discover_ollama():
    base = ollama_base()
    with requests.Session() as http:
        http.trust_env = False
        response = http.get(base + "/api/tags", timeout=(2, 5), allow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError(f"Ollama HTTP {response.status_code}")
        rows = response.json()["models"]
    models = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("name") or row.get("model")
        if not isinstance(name, str) or not name.strip():
            continue
        if row.get("remote_host") or row.get("remote_model") or re.search(
                r'(?:^|[-_:/.])(?:cloud|embed(?:ding)?s?|reranker)(?:$|[-_:/.])', name, re.I):
            continue
        if name not in models:
            models.append(name)
    preferred = next((m for m in models if m.lower() in ("hy-mt2-7b", "hy-mt2-7b:latest")), None)
    preferred = preferred or next((m for m in models if is_hy_7b(m)), None)
    return dict(models=models, preferred=preferred, has_hymt2=bool(preferred),
                endpoint=base + "/api/chat", excluded=len(rows)-len(models))


def parse_terms(raw):
    if not isinstance(raw, str) or len(raw) > 30000:
        raise ValueError("术语表最多 30000 个字符。")
    terms = {}
    for i, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        source, sep, target = (part.strip() for part in line.replace("＝", "=", 1).partition("="))
        if not sep or not source or not target or max(len(source), len(target)) > 100:
            raise ValueError(f"第 {i} 行请填写 日文=中文，每侧最多 100 字。")
        if source in terms and terms[source] != target:
            raise ValueError(f"第 {i} 行的词条已指定其他译法。")
        terms[source] = target
    return terms


def load_preferences(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        parse_terms(data["terms"])
        if isinstance(data["model"], str):
            return {"model": data["model"], "terms": data["terms"]}
    except (KeyError, TypeError, OSError, ValueError):
        pass
    return {"model": "", "terms": ""}


def save_preferences(path, data):
    parse_terms(data["terms"])
    if not isinstance(data["model"], str) or len(data["model"]) > 512:
        raise ValueError("模型名称无效。")
    settings = {"model": data["model"], "terms": data["terms"]}
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        stage = os.path.join(temp, "preferences.json")
        with open(stage, "w", encoding="utf-8") as stream:
            json.dump(settings, stream, ensure_ascii=False, indent=2)
        os.replace(stage, path)
