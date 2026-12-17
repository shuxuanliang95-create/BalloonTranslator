"""Windows WebView2 shell. The local HTTP server lives only as long as the window."""
import ctypes
import logging
import multiprocessing
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import threading
import time
import zipfile


def save_result(root, task_id, archive, report):
    """Publish only complete results, with a directly viewable image for single pages."""
    root.mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y-%m-%d_%H-%M-%S_") + task_id
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / name
        stage.mkdir()
        with zipfile.ZipFile(archive) as book:
            if len(book.namelist()) == 1:
                page = book.namelist()[0]
                ext = Path(page).suffix.lower()
                with book.open(page) as src, (stage / ("翻译结果" + ext)).open("wb") as dst:
                    shutil.copyfileobj(src, dst)
            else:
                shutil.copyfile(archive, stage / "翻译结果.zip")
        shutil.copyfile(report, stage / "校对报告.json")
        stage.rename(root / name)
    return name


def desktop_app(work, results, ticket):
    import app
    from flask import abort, jsonify, redirect, request, send_file

    from desktop_local import discover_ollama, load_preferences, parse_terms, save_preferences
    from local_engine import LocalEngine, ENDPOINT
    engine = LocalEngine(results.parent)
    app.WORK = work
    server = app.APP
    server.config["DESKTOP"] = True
    server.config["LOCAL_ENGINE"] = engine

    preferences = results.parent / "preferences.json"
    settings_lock = threading.Lock()

    @server.route("/desktop/preferences", methods=["GET", "POST"])
    def preferences_api():
        with settings_lock:
            data = load_preferences(preferences)
            if request.method == "POST":
                change = request.get_json(silent=True)
                if not isinstance(change, dict):
                    return jsonify(ok=False, error="设置格式错误"), 400
                try:
                    data.update({k:change[k] for k in data if k in change})
                    save_preferences(preferences, data)
                except ValueError as exc:
                    return jsonify(ok=False, error=str(exc)), 400
                except OSError:
                    return jsonify(ok=False, error="无法写入本机设置，请检查磁盘空间和权限。"), 500
            return jsonify(ok=True, **data)

    def translation_settings(model):
        if model == "bundled":
            endpoint = ENDPOINT
        else:
            try:
                available = discover_ollama()
            except Exception as exc:
                raise ValueError("连不上本机 Ollama，请启动后点「重新检测」。") from exc
            if model not in available["models"]:
                raise ValueError("本机找不到所选模型，请重新检测并选择。")
            endpoint = available["endpoint"]
        return endpoint, parse_terms(load_preferences(preferences)["terms"])

    server.config["TRANSLATION_SETTINGS"] = translation_settings

    @server.post("/desktop/probe")
    def test_translation():
        import requests
        model = request.form.get("model", "")
        source = "こんにちは、今日はいい天気ですね。"
        try:
            endpoint, _ = translation_settings(model)
            result, _ = app._translate_unit_batch(endpoint, "", model, [{"id":1, "text":source}], 120, 192)
            translated = result.get(1, "")
            if not translated or not any("一" <= c <= "鿿" for c in translated) or "こんにちは" in translated:
                return jsonify(ok=False, error="模型未返回有效中文，请切换翻译模型。"), 422
            return jsonify(ok=True, source=source, translation=translated)
        except requests.Timeout:
            message = "模型响应超时，请检查内存占用或换用较小模型。"
        except requests.RequestException:
            message = "本地服务连接失败，请重新检测。"
        except (ValueError, RuntimeError) as exc:
            message = str(exc)[:200]
        return jsonify(ok=False, error=message), 503

    @server.get("/desktop/engine")
    def engine_status():
        return jsonify(**engine.status(), endpoint=ENDPOINT)

    @server.post("/desktop/download")
    def install_model():
        engine.start_download()
        return jsonify(**engine.status())

    @server.post("/desktop/prepare")
    def prepare_model():
        try:
            engine.prepare()
            return jsonify(ok=True)
        except (RuntimeError, ValueError, OSError) as error:
            return jsonify(ok=False, error=str(error)), 503

    server.config["SAVE_RESULT"] = lambda *args: save_result(results, *args)

    @server.before_request
    def local_only():
        if request.path == "/launch" and secrets.compare_digest(request.args.get("key", ""), ticket):
            response = redirect("/")
            response.set_cookie("bt_window", ticket, httponly=True, samesite="Strict")
            response.headers["Referrer-Policy"] = "no-referrer"
            return response
        if not secrets.compare_digest(request.cookies.get("bt_window", ""), ticket):
            abort(403)
        if request.method == "POST" and request.headers.get("Origin") != request.host_url.rstrip("/"):
            abort(403)

    @server.get("/desktop.css")
    def desktop_style():
        return send_file("desktop.css")

    @server.get("/desktop.js")
    def desktop_script():
        return send_file("desktop.js")

    @server.post("/desktop/results")
    def open_results():
        task_id = request.form.get("task_id")
        folder = results
        if task_id:
            with app.TASK_LOCK:
                name = app.TASKS.get(task_id, {}).get("result_folder")
            if not name:
                return jsonify(ok=False, error="结果尚未保存"), 404
            folder = results / name
        results.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(folder)
        except OSError:
            return jsonify(ok=False, error=f"请手动打开 {folder}"), 500
        return jsonify(ok=True)

    return server


def smoke_test(server):
    from PIL import Image, ImageDraw
    import app

    image = Image.new("RGB", (600, 300), "white")
    ImageDraw.Draw(image).text((50, 40), "こんにちは世界", font=app.font_for(60), fill="black")
    detected = app.run_ocr(image)
    if not any(item.get("text") for item in detected):
        raise RuntimeError("OCR returned no text")
    text = "你好，世界！"
    if "--offline-test" in sys.argv:
        from local_engine import ENDPOINT, MODEL
        translations, _, errors = app.chunked_translate(ENDPOINT, "", MODEL, detected, 120, 128)
        if errors or not translations:
            raise RuntimeError(f"Offline translation failed: {errors}")
        text = next(iter(translations.values()))
        if not any("一" <= c <= "鿿" for c in text) or "こんにちは" in text:
            raise RuntimeError(f"Unexpected offline output: {text}")
        logging.warning("Offline OCR and translation test passed: %s", text)
    if not app.draw_chinese(image, [45, 40, 500, 130], text):
        raise RuntimeError("Could not typeset test page")
    import requests
    with requests.Session() as session:
        session.trust_env = False
        session.get(server, timeout=10).raise_for_status()
        for asset in ("desktop.js", "desktop.css", "static/app.js", "static/app.css"):
            session.get(server.split("/launch")[0] + "/" + asset, timeout=10).raise_for_status()


def main(base, smoke):
    import webview
    from werkzeug.serving import make_server

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    ticket = secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory(dir=base, ignore_cleanup_errors=True) as work:
        app = desktop_app(Path(work), base / "Results", ticket)
        server = make_server("127.0.0.1", 0, app, threaded=True)
        url = f"http://127.0.0.1:{server.server_port}/launch?key={ticket}"
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            if smoke:
                smoke_test(url)
                if "--window-test" not in sys.argv:
                    return
            window = webview.create_window("BalloonTranslator  ·  漫画翻译", url,
                                           width=1160, height=820, min_size=(820, 600),
                                           confirm_close=not smoke, background_color="#F2F4F8")
            loaded = threading.Event()
            if smoke:
                def check_window():
                    try:
                        if window.evaluate_js('document.getElementById("probe") !== null && typeof showCompleted === "function" && typeof startReview === "function"'):
                            loaded.set()
                    finally:
                        window.destroy()
                window.events.loaded += check_window
            webview.start(gui="edgechromium", private_mode=True,
                          localization={"global.quitConfirmation": "要退出漫画翻译吗？未完成的任务将停止，已保存的结果会保留。"})
            if smoke and not loaded.is_set():
                raise RuntimeError("WebView2 did not load the desktop page")
        finally:
            app.config["LOCAL_ENGINE"].close()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BalloonTranslator"
    base.mkdir(parents=True, exist_ok=True)
    smoke = "--smoke-test" in sys.argv
    logging.basicConfig(filename=base / "desktop.log", encoding="utf-8", level=logging.WARNING)
    try:
        main(base, smoke)
    except Exception as exc:
        logging.exception("Desktop startup failed")
        if not smoke and os.name == "nt":
            ctypes.windll.user32.MessageBoxW(0, f"启动失败，请检查 Microsoft Edge WebView2 运行时。\n{exc}\n日志：{base / 'desktop.log'}", "BalloonTranslator", 16)
        sys.exit(1)
