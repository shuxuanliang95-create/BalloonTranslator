let offlineEndpoint = "", downloading = false, checking = false;
let busy = false, ocrOK = false, translatorOK = false;
$("progressCard").hidden = true;

function updateControls() {
  const locked = busy || checking || downloading;
  const selectedFile = $("ocrfile").files.length === 1;
  $("quick").disabled = locked || !selectedFile || !ocrOK || !translatorOK;
  $("ocrbtn").disabled = locked || !selectedFile || !ocrOK;
  $("translatebtn").disabled = locked || !translatorOK;
  for (const id of ["ocrfile","refresh","model","installModel"]) $(id).disabled = locked;
  $("editorWrap").inert = busy;
}

async function checkServices() {
  checking = true;
  const previous = $("model").value;
  ocrOK = false;
  translatorOK = false;
  updateControls();
  $("ocrCheck").textContent = "正在检测本地服务…";
  $("refresh").disabled = true;
  $("setup").hidden = true;
  const checks = await Promise.allSettled(["/api/ocr_status","/api/ollama_status","/desktop/engine"].map(async path => {
    const r = await fetch(path, {cache:"no-store"});
    const data = await r.json();
    if (!r.ok || data.ok === false) throw Error(data.error);
    return data;
  }));
  ocrOK = checks[0].status === "fulfilled";
  $("ocrCheck").textContent = ocrOK ? "●  文字识别已就绪" : "文字识别不可用";
  const models = checks[1].value?.models || [];
  const local = checks[2].value;
  offlineEndpoint = local?.endpoint || "";
  const bundled = local?.supported && local?.ready;
  const preferred = models.find(m => m === "hy-mt2-7b" || m === "hy-mt2-7b:latest")
    || models.find(m => m.startsWith("hy-mt2-7b:"));
  $("model").replaceChildren(...models.map(m => new Option(m + " · Ollama", m)));
  if (bundled) $("model").add(new Option("Hy-MT2 1.8B · 内置离线", "bundled"), 0);
  translatorOK = $("model").options.length > 0;
  if (previous === "bundled" && bundled) $("model").value = previous;
  else if (preferred) $("model").value = preferred;
  else if (bundled) $("model").value = "bundled";
  $("installModel").hidden = !local?.supported || !!bundled;
  const messages = [];
  if (!ocrOK) messages.push("OCR 加载失败，请重新解压桌面版并重试。");
  if (!translatorOK) messages.push(local?.supported
    ? "请完整解压包含 AI 文件夹的离线包，或点击「下载内置模型」。也可打开 Ollama 后重新检测。"
    : "找不到翻译引擎，请完整解压，或启动 Ollama 后重新检测。");
  if (local?.error && !bundled) messages.push(local.error);
  checking = false;
  $("setup").textContent = messages.join(" ");
  $("setup").hidden = !messages.length;
  updateControls();
}

async function installModel() {
  if (downloading || busy) return;
  downloading = true;
  updateControls();
  $("setup").hidden = false;
  $("setup").textContent = "正在连接模型下载源…";
  try {
    let response = await fetch("/desktop/download", {method:"POST"});
    while (true) {
      if (!response.ok) throw Error("模型下载服务不可用");
      const state = await response.json();
      if (!state.busy) break;
      $("setup").textContent = state.percent === 100 ? "正在校验模型…" :
        "下载内置模型 " + state.percent + "%，请保持窗口打开。";
      await new Promise(resolve => setTimeout(resolve, 800));
      response = await fetch("/desktop/engine", {cache:"no-store"});
    }
    await checkServices();
  } catch(e) {
    $("setup").textContent = e.message;
  } finally {
    downloading = false;
    updateControls();
  }
}

async function runDesktop(mode) {
  if (busy) return;
  busy = true;
  updateControls();
  $("openTask").hidden = true;
  $("translatebtn").hidden = false;
  $("status").textContent = "请确认文字框后开始翻译";
  $("barfill").style.width = "0%";
  for (const id of ["statTotal","statDone","statFail"]) $(id).textContent = "0";
  $("currentName").textContent = "";
  $("currentStatus").textContent = "";
  $("batchPreview").style.display = "none";
  $("queue").replaceChildren();
  $("progressCard").hidden = mode !== "translate";
  try {
    const useBundled = $("model").value === "bundled";
    $("endpoint").value = useBundled ? offlineEndpoint : "http://127.0.0.1:11434/api/chat";
    if (useBundled && mode !== "review") {
      const message = mode === "quick" ? $("ocrstatus") : $("status");
      message.textContent = "正在加载本地翻译模型，首次启动请稍候…";
      const r = await fetch("/desktop/prepare", {method:"POST"});
      const result = await r.json();
      if (!r.ok || !result.ok) {
        message.textContent = result.error || "模型加载失败";
        await checkServices();
        return;
      }
    }
    if (mode === "translate") {
      await translateLocked();
    } else {
      await startReview(mode === "quick");
      if (mode === "review" && $("editorWrap").style.display === "block") {
        $("progressCard").hidden = false;
        $("editorWrap").scrollIntoView({block:"start"});
      }
    }
  } catch (e) {
    $("setup").hidden = false;
    $("setup").textContent = e.message;
  } finally {
    busy = false;
    updateControls();
  }
}

async function openResults(task = "") {
  try {
    const r = await fetch("/desktop/results", {method:"POST", body:new URLSearchParams({task_id:task})});
    const data = await r.json();
    if (!data.ok) throw Error(data.error);
  } catch (e) { alert(e.message); }
}

$("ocrfile").onchange = () => {
  const file = $("ocrfile").files[0];
  $("chosen").textContent = file ? file.name : "拖入漫画，或点击选择文件";
  $("ocrstatus").textContent = file ? "一键翻译会自动处理全部页面，也可以先校对文字框。" : "请选择漫画文件";
  $("editorWrap").style.display = "none";
  $("progressCard").hidden = true;
  sessionId = null;
  updateControls();
};
document.addEventListener("dragover", e => e.preventDefault());
document.addEventListener("drop", e => {
  e.preventDefault();
  if (busy) return;
  if (e.dataTransfer.files.length !== 1) return alert("一次请选择一张图片或一个压缩包。");
  $("ocrfile").files = e.dataTransfer.files;
  $("ocrfile").onchange();
});
$("installModel").onclick = installModel;
$("refresh").onclick = checkServices;
$("quick").onclick = () => runDesktop("quick");
$("ocrbtn").onclick = () => runDesktop("review");
$("translatebtn").onclick = () => runDesktop("translate");
$("openAll").onclick = () => openResults();
$("openTask").onclick = () => openResults($("openTask").dataset.task);
checkServices();
