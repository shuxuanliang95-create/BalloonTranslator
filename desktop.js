let downloading = false, checking = false, busy = false;
let ocrOK = false, translatorOK = false, savedTerms = "";
$("progressCard").hidden = true;

function updateControls() {
  const locked = busy || checking || downloading;
  const selectedFile = $("ocrfile").files.length === 1;
  $("quick").disabled = locked || !selectedFile || !ocrOK || !translatorOK;
  $("ocrbtn").disabled = locked || !selectedFile || !ocrOK;
  $("translatebtn").disabled = locked;
  $("probe").disabled = $("retryMissing").disabled = locked || !translatorOK;
  for (const id of ["ocrfile","refresh","model","installModel","termsButton","editResult"]) $(id).disabled = locked;
  $("editorWrap").inert = locked;
  $("issues").inert = locked;
}

async function readLocal(path, options = {}) {
  const response = await fetch(path, {cache:"no-store", ...options});
  const data = await response.json();
  if (!response.ok || data.ok === false) throw Error(data.error || "无法读取本机服务。");
  return data;
}

function showTerms(terms) {
  savedTerms = terms;
  const count = terms.split(/\r?\n/).filter(line => line.trim()).length;
  $("termsButton").textContent = count ? "术语表 · " + count : "术语表";
}

async function checkServices() {
  checking = true;
  ocrOK = false;
  translatorOK = false;
  updateControls();
  $("ocrCheck").textContent = "正在检测本地服务…";
  $("setup").hidden = $("probeResult").hidden = true;
  try {
    const checks = await Promise.allSettled(["/api/ocr_status","/api/ollama_status","/desktop/engine","/desktop/preferences"]
      .map(path => readLocal(path)));
    ocrOK = checks[0].status === "fulfilled";
    $("ocrCheck").textContent = ocrOK ? "●  文字识别已就绪" : "文字识别不可用";
    const ollama = checks[1].value;
    const models = ollama?.models || [];
    const local = checks[2].value;
    const prefs = checks[3].value;
    const bundled = local?.supported && local?.ready;
    showTerms(prefs?.terms || "");
    $("model").replaceChildren(...models.map(m => new Option(m + " · Ollama", m)));
    if (bundled) $("model").add(new Option("Hy-MT2 1.8B · 内置离线", "bundled"), 0);
    const available = Array.from($("model").options).map(o => o.value);
    const best = ollama?.preferred || models.find(m => /hy[-_. ]?mt[-_. ]?2/i.test(m) && /7b/i.test(m));
    $("model").value = [prefs?.model, best, bundled && "bundled", available[0]].find(m => available.includes(m)) || "";
    translatorOK = !!$("model").value;
    $("installModel").hidden = !local?.supported || !!bundled;
    const messages = [];
    if (!ocrOK) messages.push("OCR 加载失败，请重新解压桌面版并重试。");
    if (prefs?.model && prefs.model !== $("model").value) messages.push("上次的模型不可用，请核对当前选择。");
    if (!translatorOK) {
      messages.push(ollama ? "Ollama 已启动，未找到可用的本地对话模型。" :
                    (checks[1].reason?.message || "无法连接 Ollama，请启动后重新检测。"));
      messages.push("仍可校对原文，或导入已有中文的校对稿后排版。");
    }
    if (local?.error && !bundled) messages.push(local.error);
    if (!prefs) messages.push("无法读取本机设置。");
    $("setup").textContent = messages.join(" ");
    $("setup").hidden = !messages.length;
  } finally {
    checking = false;
    updateControls();
  }
}

async function setPreference(fields) {
  return readLocal("/desktop/preferences", {method:"POST", headers:{"Content-Type":"application/json"},
                                            body:JSON.stringify(fields)});
}

$("model").onchange = async () => {
  checking = true;
  updateControls();
  $("probeResult").hidden = true;
  try {
    await setPreference({model:$("model").value});
    $("setup").hidden = true;
  } catch (error) {
    $("setup").hidden = false;
    $("setup").textContent = error.message;
  } finally {
    checking = false;
    updateControls();
  }
};

$("termsButton").onclick = () => {
  $("termsText").value = savedTerms;
  $("termError").textContent = "";
  $("termDialog").showModal();
};
$("cancelTerms").onclick = () => $("termDialog").close();
$("saveTerms").onclick = async () => {
  $("saveTerms").disabled = true;
  try {
    const data = await setPreference({terms:$("termsText").value});
    showTerms(data.terms);
    $("termDialog").close();
  } catch (e) {
    $("termError").textContent = e.message;
  } finally {
    $("saveTerms").disabled = false;
  }
};

$("probe").onclick = async () => {
  busy = true;
  updateControls();
  const panel = $("probeResult");
  panel.classList.remove("error");
  panel.hidden = false;
  panel.textContent = "正在用固定日文试译，首次加载模型可能需要一些时间…";
  const start = performance.now();
  try {
    const result = await readLocal("/desktop/probe", {method:"POST", body:new URLSearchParams({model:$("model").value})});
    const seconds = ((performance.now()-start)/1000).toFixed(1);
    panel.textContent = `试译完成 · ${seconds} 秒　${result.source} → ${result.translation}`;
  } catch (e) {
    panel.textContent = e.message;
    panel.classList.add("error");
  } finally {
    busy = false;
    updateControls();
  }
};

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

const issueNames = {
  region_overlap:"文字框重叠，请缩小或拆分", layout_overflow:"译文过长，请精简或放大框",
  possible_effect:"疑似特效，已保留原画", ocr_error:"原文识别失败，请修正原文",
  missing_translation:"模型未给出译文", batch_error:"模型调用失败，可先试译一句",
  page_error:"页面处理失败，已保留原图", content_rejected:"模型未完成翻译"
};

function showCompleted(task) {
  $("editorWrap").style.display = "none";
  $("translatebtn").hidden = true;
  $("resultActions").hidden = false;
  $("ocrstatus").textContent = "可在下方校对译文，已完成的内容会保留。";
  const issues = task.issues || [];
  $("issuePanel").hidden = !issues.length && !task.retry_count;
  $("issueTitle").textContent = `${task.failed} 页待检查`;
  if (task.cache_hits) $("status").textContent += `\n同一任务内复用了 ${task.cache_hits} 条重复译文。`;
  $("retryMissing").hidden = !task.retry_count;
  $("retryMissing").textContent = `重试未译框（${task.retry_count || 0}）`;
  $("issues").replaceChildren();
  for (const issue of issues) {
    const id = parseInt(issue.ids?.[0], 10);
    const button = document.createElement("button");
    button.textContent = `第 ${issue.page} 页${id ? " · #" + id : ""}　${issueNames[issue.kind] || "需要检查"}`;
    button.onclick = () => editResult(issue.page-1, id);
    $("issues").appendChild(button);
  }
  $("resultActions").scrollIntoView({block:"nearest"});
}

async function editResult(index, id) {
  if (busy) return;
  busy = true;
  updateControls();
  try {
    const editing = $("editorWrap").style.display === "block";
    if (editing && pageIndex !== index) await savePage(true);
    $("editorWrap").style.display = "block";
    if (!editing || pageIndex !== index) await loadPage(index);
    selected = id && pageState.boxes.some(b => b.id === id) ? [id] : pageState.boxes.slice(0,1).map(b => b.id);
    tool = "select";
    drawBoxes(); syncSide();
    $("proofStatus").textContent = "可直接改中文。清空译文则重译该框，其他已有译文会保留。";
    $("translatebtn").hidden = false;
    $("translatebtn").textContent = "保存修改并重新排版";
    $("retryMissing").hidden = $("editResult").hidden = true;
    $("editorWrap").scrollIntoView({block:"start"});
  } catch (e) {
    $("status").textContent = e.message;
  } finally {
    busy = false;
    updateControls();
  }
}

async function runDesktop(mode) {
  if (busy) return;
  busy = true;
  updateControls();
  const newBook = mode === "review" || mode === "quick";
  const oldResult = !$("resultActions").hidden;
  if (newBook) $("openTask").hidden = true;
  $("resultActions").hidden = true;
  $("editResult").hidden = false;
  $("translatebtn").textContent = "确认并翻译全部页面";
  $("translatebtn").hidden = mode !== "review";
  $("status").textContent = "请确认文字框后开始翻译";
  $("barfill").style.width = "0%";
  for (const id of ["statTotal","statDone","statFail"]) $(id).textContent = "0";
  $("currentName").textContent = "";
  $("currentStatus").textContent = "";
  $("batchPreview").style.display = "none";
  $("queue").replaceChildren();
  $("progressCard").hidden = newBook;
  try {
    const task = newBook ? await startReview(mode === "quick") : await translateLocked(mode === "retry");
    if (task?.status === "done") {
      showCompleted(task);
    } else if (mode === "review" && $("editorWrap").style.display === "block") {
      $("progressCard").hidden = false;
      $("editorWrap").scrollIntoView({block:"start"});
    } else if (sessionId && !$("progressCard").hidden) {
      if (oldResult && !newBook) $("resultActions").hidden = false;
      if (mode === "quick") {
        $("resultActions").hidden = false;
        $("openTask").hidden = $("issuePanel").hidden = true;
      }
      $("translatebtn").hidden = $("editorWrap").style.display !== "block";
    }
  } catch (e) {
    $("setup").hidden = false;
    $("setup").textContent = e.message;
  } finally {
    busy = false;
    updateControls();
  }
}

$("clearMachine").onclick = () => {
  const cached = pageState.boxes.filter(b => b.machine_model && b.zh);
  if (!cached.length) {
    $("proofStatus").textContent = "本页没有可以清空的机翻译文。";
    return;
  }
  pushUndo("clearMachine");
  for (const box of cached) {
    box.zh = "";
    box.machine_model = null;
  }
  drawBoxes(); syncSide();
  $("proofStatus").textContent = `已清空 ${cached.length} 条机翻。手动译文已保留，可撤回。确认后会用当前模型重译。`;
};
$("editResult").onclick = () => editResult(0);
$("retryMissing").onclick = () => runDesktop("retry");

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
  $("resultActions").hidden = true;
  sessionId = null;
  updateControls();
};
document.addEventListener("dragover", e => e.preventDefault());
document.addEventListener("drop", e => {
  e.preventDefault();
  if (busy || checking || downloading || $("termDialog").open) return;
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
