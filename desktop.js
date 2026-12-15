let busy = false, ocrOK = false, ollamaOK = false;
$("progressCard").hidden = true;

function updateControls() {
  const selectedFile = $("ocrfile").files.length === 1;
  $("quick").disabled = busy || !selectedFile || !ocrOK || !ollamaOK;
  $("ocrbtn").disabled = busy || !selectedFile || !ocrOK;
  $("translatebtn").disabled = busy || !ollamaOK;
  for (const id of ["ocrfile","refresh","model"]) $(id).disabled = busy;
  $("editorWrap").inert = busy;
}

async function checkServices() {
  ocrOK = false;
  ollamaOK = false;
  updateControls();
  $("ocrCheck").textContent = "正在检测本地服务…";
  $("refresh").disabled = true;
  $("setup").hidden = true;
  const checks = await Promise.allSettled(["ocr","ollama"].map(async name => {
    const r = await fetch("/api/" + name + "_status");
    const data = await r.json();
    if (!r.ok || !data.ok) throw Error(data.error);
    return data;
  }));
  ocrOK = checks[0].status === "fulfilled";
  $("ocrCheck").textContent = ocrOK ? "●  文字识别已就绪" : "文字识别不可用";
  const models = checks[1].value?.models || [];
  ollamaOK = models.length > 0;
  const preferred = models.find(m => m === "hy-mt2-7b" || m === "hy-mt2-7b:latest")
    || models.find(m => m.startsWith("hy-mt2-7b:"));
  $("model").replaceChildren(...models.map(m => new Option(m, m)));
  if (preferred) $("model").value = preferred;
  const messages = [];
  if (!ocrOK) messages.push("OCR 加载失败，请重新解压桌面版并重试。");
  if (!ollamaOK) messages.push(checks[1].status === "rejected"
    ? "请从 Windows 开始菜单打开 Ollama，再点击「重新检测」。"
    : "Ollama 内没有模型。请先准备 hy-mt2-7b，再重新检测。");
  else if (!preferred) messages.push("未找到 hy-mt2-7b，请确认上方选中的模型支持翻译。");
  $("setup").textContent = messages.join(" ");
  $("setup").hidden = !messages.length;
  updateControls();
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
    if (mode === "translate") {
      await translateLocked();
    } else {
      await startReview(mode === "quick");
      if (mode === "review" && $("editorWrap").style.display === "block") {
        $("progressCard").hidden = false;
        $("editorWrap").scrollIntoView({block:"start"});
      }
    }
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
$("refresh").onclick = checkServices;
$("quick").onclick = () => runDesktop("quick");
$("ocrbtn").onclick = () => runDesktop("review");
$("translatebtn").onclick = () => runDesktop("translate");
$("openAll").onclick = () => openResults();
$("openTask").onclick = () => openResults($("openTask").dataset.task);
checkServices();
