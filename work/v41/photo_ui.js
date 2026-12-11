function Gi({onConfirm}) {
  Jn();
  if (document.querySelector(".yw-photo")) return Promise.resolve(false);

  const returnFocus = document.activeElement;
  const editorRoute = location.hash;
  const canRecognize = location.protocol === "http:" || location.protocol === "https:";
  const dialog = document.createElement("dialog");
  dialog.className = "yw-photo";
  dialog.setAttribute("aria-labelledby", "yw-photo-heading");
  dialog.innerHTML = `
    <div class="yw-photo-title"><h2 id="yw-photo-heading">拍照导入</h2>
      <button type="button" data-close aria-label="关闭照片导入">×</button>
    </div>
    <div class="yw-photo-body">
      <p>${canRecognize ? "选择书写照片，识别后核对英文，再插入作文。" : "选择书写照片，粘贴或录入英文后对照核对。"}</p>
      <div class="yw-photo-actions">
        <label class="yw-pick">拍照<input type="file" accept="image/*" capture="environment"></label>
        <label class="yw-pick">从相册选择<input type="file" accept="image/*"></label>
      </div>
      ${canRecognize ? `<div class="yw-photo-actions"><label for="yw-photo-mode">字迹类型</label>
        <select id="yw-photo-mode"><option value="handwriting">手写英文</option><option value="print">印刷体（较快）</option></select></div>` : ""}
      <section class="yw-photo-tools" hidden>
        <div class="yw-photo-paper"><canvas aria-label="编辑后的照片"></canvas></div>
        <div class="yw-photo-actions">
          <button type="button" data-rotate>向右旋转 90°</button>
          <label><input type="checkbox" data-contrast> 增强对比度</label>
        </div>
        <details><summary>裁剪照片边缘</summary><div class="yw-crop-grid">${Sa.map(([side, label]) =>
          `<label>${label}边 <output>0%</output><input aria-label="裁去${label}边" data-side="${side}" type="range" min="0" max="45" value="0"></label>`).join("")}</div></details>
        ${canRecognize ? '<div class="yw-photo-actions"><button type="button" data-recognize>识别图片文字</button></div>' : ""}
      </section>
      <p role="status" aria-live="polite" class="yw-photo-status"></p>
      <label class="yw-photo-text">校对后的英文<textarea spellcheck="false" autocapitalize="off" lang="en" placeholder="对照照片核对拼写、标点和段落，也可以粘贴或手动录入。" maxlength="50000"></textarea></label>
      ${canRecognize ? '<div class="yw-photo-actions" hidden><button type="button" data-use-recognized>用识别结果替换校对文字</button></div>' : ""}
      <details><summary>如何从 iPhone 照片复制文字？</summary><p>在「照片」中打开原图，轻点实况文本图标，选中英文并拷贝。回到这里粘贴后逐句核对。</p></details>
      <label class="yw-photo-check"><input type="checkbox" data-confirmed> 我已逐句核对，使用这份文字</label>
      <button class="yw-photo-confirm" type="button" disabled>插入作文</button>
    </div>`;
  document.body.append(dialog);

  const find = selector => dialog.querySelector(selector);
  const photoTools = find(".yw-photo-tools");
  const canvas = find("canvas");
  const text = find("textarea");
  const reviewed = find("[data-confirmed]");
  const insert = find(".yw-photo-confirm");
  const close = find("[data-close]");
  const status = find("[role=status]");
  const contrast = find("[data-contrast]");
  const rotate = find("[data-rotate]");
  const mode = find("#yw-photo-mode");
  const recognizeButton = find("[data-recognize]");
  const applyButton = find("[data-use-recognized]");
  const edges = [...dialog.querySelectorAll("[data-side]")];
  const pickers = [...dialog.querySelectorAll("input[type=file]")];

  let image = null;
  let rotation = 0;
  let crop = Pi();
  let photoVersion = 0;
  let editVersion = 0;
  let loading = false;
  let saving = false;
  let activeRequest = null;
  let recognizedText = null;
  let suggestedText = null;

  function syncControls() {
    insert.disabled = loading || saving || !reviewed.checked || !text.value.trim();
    for (const control of [text, reviewed, close, contrast, rotate, ...edges, ...pickers]) {
      control.disabled = saving;
    }
    if (recognizeButton) {
      mode.disabled = saving;
      recognizeButton.disabled = loading || saving || !image || !!activeRequest;
      applyButton.parentElement.hidden = suggestedText === null;
      applyButton.disabled = saving;
    }
  }

  function drawPhoto() {
    if (!image) return;
    const preview = qa(image, rotation, crop, contrast.checked);
    canvas.width = preview.width;
    canvas.height = preview.height;
    canvas.getContext("2d").drawImage(preview, 0, 0);
  }

  function resetCrop() {
    crop = Pi();
    for (const edge of edges) {
      edge.value = 0;
      edge.parentElement.querySelector("output").value = "0%";
    }
  }

  function clearRequest() {
    activeRequest?.abort();
    activeRequest = null;
    suggestedText = null;
  }

  function setRecognizedText(value) {
    text.value = value;
    recognizedText = value;
    suggestedText = null;
    reviewed.checked = false;
    status.textContent = "识别完成，请对照照片核对英文。";
    syncControls();
  }

  async function recognize(startingEdit = editVersion) {
    if (!canRecognize || !image || loading || saving || activeRequest) return;
    suggestedText = null;
    const request = new AbortController();
    activeRequest = request;
    const current = () => activeRequest === request && dialog.isConnected && location.hash === editorRoute;
    status.textContent = "正在识别图片中的英文…";
    syncControls();

    try {
      const jpeg = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.9));
      if (!current()) return;
      if (!jpeg) throw new Error("无法转换图片，请重新选图。");
      const response = await fetch("/api/ocr", {
        method: "POST", body: jpeg, headers: {"Content-Type": "image/jpeg", "X-OCR-Mode": mode.value},
        mode: "same-origin", redirect: "error", cache: "no-store", signal: request.signal
      });
      const result = await response.json().catch(() => null);
      if (!current()) return;
      if (!response.ok) {
        throw new Error(typeof result?.error === "string" && result.error.trim() || "图片识别暂不可用。");
      }
      const value = typeof result?.text === "string" ? result.text.trim() : "";
      if (!value) throw new Error("这张图片没有识别出文字。");
      if (value.length > text.maxLength) throw new Error("识别文字超过 50,000 字符，请分段裁剪后重试。");

      if (startingEdit === editVersion && (!text.value.trim() || text.value === recognizedText)) {
        setRecognizedText(value);
      } else {
        suggestedText = value;
        status.textContent = "已识别，已保留你编辑的文字。";
      }
    } catch (error) {
      if (current()) {
        const message = error instanceof TypeError ? "无法连接识别服务。" : error.message;
        status.textContent = `${message} 可重试，或粘贴、手动录入英文。`;
      }
    } finally {
      if (current()) {
        activeRequest = null;
        syncControls();
      }
    }
  }

  async function readPhoto(picker) {
    const file = picker.files[0];
    picker.value = "";
    if (!file || saving) return;
    const version = ++photoVersion;
    const startingEdit = editVersion;
    const current = () => photoVersion === version && dialog.isConnected && location.hash === editorRoute;
    clearRequest();
    image = null;
    loading = true;
    photoTools.hidden = true;
    if (text.value === recognizedText) text.value = "";
    recognizedText = null;
    reviewed.checked = false;
    status.textContent = "正在读取照片…";
    syncControls();

    try {
      if (file.size > 32 * 1024 * 1024) throw new Error("图片超过 32 MB。请先在相册中缩小图片或选择截图。");
      const decoded = await ja(file);
      if (!current()) return;
      image = decoded;
      rotation = 0;
      resetCrop();
      contrast.checked = false;
      drawPhoto();
      photoTools.hidden = false;
      status.textContent = "照片已载入，可旋转、裁剪并核对文字。";
    } catch (error) {
      if (current()) {
        image = null;
        status.textContent = error.message || "无法读取这张图片。请尝试 JPEG、PNG 或相册截图。";
      }
    } finally {
      if (current()) {
        loading = false;
        syncControls();
      }
    }
    if (current() && image) void recognize(startingEdit);
  }

  function editPhoto() {
    clearRequest();
    reviewed.checked = false;
    status.textContent = canRecognize ? "照片已调整，可重新识别。" : "照片已调整，请核对文字。";
    syncControls();
  }

  for (const picker of pickers) picker.onchange = () => readPhoto(picker);
  rotate.onclick = () => {
    rotation = (rotation + 1) % 4;
    resetCrop();
    drawPhoto();
    editPhoto();
  };
  contrast.onchange = () => {
    drawPhoto();
    editPhoto();
  };
  for (const edge of edges) {
    edge.oninput = () => {
      crop[edge.dataset.side] = Number(edge.value);
      edge.parentElement.querySelector("output").value = edge.value + "%";
      editPhoto();
    };
    edge.onchange = drawPhoto;
  }
  if (recognizeButton) {
    recognizeButton.onclick = () => void recognize();
    applyButton.onclick = () => setRecognizedText(suggestedText);
    mode.onchange = () => {
      clearRequest();
      void recognize();
    };
  }
  text.oninput = () => {
    editVersion++;
    recognizedText = null;
    reviewed.checked = false;
    syncControls();
  };
  reviewed.onchange = syncControls;

  return new Promise(resolve => {
    function finish(inserted) {
      if (!dialog.isConnected) return;
      clearRequest();
      window.removeEventListener("hashchange", leave);
      window.removeEventListener("pagehide", leave);
      dialog.remove();
      if (location.hash === editorRoute) returnFocus?.focus?.();
      resolve(inserted);
    }
    function leave() { finish(false); }

    close.onclick = () => finish(false);
    dialog.oncancel = event => {
      event.preventDefault();
      if (!saving) finish(false);
    };
    insert.onclick = async () => {
      if (insert.disabled || location.hash !== editorRoute) return;
      clearRequest();
      saving = true;
      status.textContent = "正在保存草稿…";
      syncControls();
      try {
        await onConfirm({text: text.value.trim(), image: image ? canvas.toDataURL("image/jpeg", 0.82) : null});
        finish(true);
      } catch (error) {
        status.textContent = error.message || "无法保存，请保留校对文字并重试。";
        saving = false;
        syncControls();
      }
    };
    window.addEventListener("hashchange", leave);
    window.addEventListener("pagehide", leave);
    if (dialog.showModal) dialog.showModal();
    else dialog.setAttribute("open", "");
    close.focus();
  });
}
