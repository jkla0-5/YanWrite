async function ywOcrDecode(blob) {
  const url = URL.createObjectURL(blob);
  try {
    const source = new Image();
    await new Promise((resolve, reject) => {
      source.onload = resolve;
      source.onerror = reject;
      source.src = url;
    });
    const width = source.naturalWidth, height = source.naturalHeight;
    if (!width || !height) throw new Error("Unable to read image dimensions");
    const scale = Math.min(1, 2048 / Math.max(width, height));
    const canvas = Tn(Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale)));
    canvas.getContext("2d").drawImage(source, 0, 0, canvas.width, canvas.height);
    return {canvas, width, height};
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function ywOcrUpload(original, image, transform, preview) {
  const cropped = Object.values(transform.crop).some(amount => amount !== 0);
  if (original && image && !transform.rotation && !transform.contrast && !cropped
    && original.size <= 16 * 1024 * 1024 && image.width * image.height <= 24000000) {
    const b = new Uint8Array(await original.slice(0, 12).arrayBuffer());
    const jpeg = b[0] === 255 && b[1] === 216 && b[2] === 255;
    const png = [137, 80, 78, 71, 13, 10, 26, 10].every((code, i) => b[i] === code);
    const webp = String.fromCharCode(...b.slice(0, 4)) === "RIFF"
      && String.fromCharCode(...b.slice(8, 12)) === "WEBP";
    const type = jpeg ? "image/jpeg" : png ? "image/png" : webp ? "image/webp" : null;
    if (type) return {blob: original, type, untouched: true};
  }
  const blob = await new Promise(resolve => preview.toBlob(resolve, "image/jpeg", .9));
  if (!blob) throw new Error("无法转换图片，请重新选图。");
  return {blob, type: "image/jpeg", untouched: false};
}

function ywOcrTimingLabel(page) {
  if (!Number.isFinite(page?.lastRequest?.ms)) return "";
  const {ms, bytes, untouched, jsHeapBytes} = page.lastRequest;
  const points = [`本机识别请求 ${ms} 毫秒`];
  if (Number.isFinite(page.lastDrawMs)) points.push(`预览绘制 ${page.lastDrawMs} 毫秒`);
  if (Number.isFinite(bytes)) points.push(`${untouched ? "原图" : "处理后照片"} ${Math.round(bytes / 1024)} KB`);
  if (Number.isFinite(jsHeapBytes) && jsHeapBytes > 0) {
    points.push(`浏览器仅报告 JS 堆 ${(jsHeapBytes / (1024 * 1024)).toFixed(1)} MB`);
  }
  return points.join(" · ");
}

function ywOcrOriginalBounds(box, rotation, crop, image) {
  if (!image || !Array.isArray(box) || box.length !== 4 ||
    !box.every(v => Number.isFinite(v) && v >= 0 && v <= 1) || box[2] <= 0 || box[3] <= 0
    || box[0] + box[2] > 1.000001 || box[1] + box[3] > 1.000001) return null;
  const w = rotation % 2 ? image.height : image.width;
  const h = rotation % 2 ? image.width : image.height;
  const left = Math.round(w * crop.left / 100);
  const top = Math.round(h * crop.top / 100);
  const width = Math.max(1, Math.round(w * (100 - crop.left - crop.right) / 100));
  const height = Math.max(1, Math.round(h * (100 - crop.top - crop.bottom) / 100));
  const [bx, by, bw, bh] = box;
  const points = [[bx, by], [bx + bw, by + bh]].map(([x, y]) => {
    const u = (left + x * width) / w, v = (top + y * height) / h;
    return [[u, v], [v, 1 - u], [1 - u, 1 - v], [1 - v, u]][rotation];
  });
  return [Math.min(points[0][0], points[1][0]), Math.min(points[0][1], points[1][1]),
    Math.abs(points[0][0] - points[1][0]), Math.abs(points[0][1] - points[1][1])];
}

function ywOcrRead(result, image, rotation, crop) {
  const reconstructed = result?.reconstructed_text ?? result?.text;
  if (typeof reconstructed !== "string" || !reconstructed.trim()) throw new Error("这张照片没有识别出文字。");
  if (reconstructed.length > 50000) throw new Error("识别文字超过 50,000 字符，请分段裁剪后重试。");
  const raw = typeof result.raw_text === "string" ? result.raw_text : result.text || reconstructed;
  const offsets = [0];
  for (const character of reconstructed) offsets.push(offsets[offsets.length - 1] + character.length);
  const tokens = [];
  const ids = new Set();
  const covered = new Uint8Array(offsets.length - 1);
  let incomplete = !Array.isArray(result.tokens) || !result.tokens.length ||
    result.fully_grounded === false || result.requires_full_review === true;
  for (const item of Array.isArray(result.tokens) ? result.tokens : []) {
    if (!item || typeof item.text !== "string" || item.text.length > 160) {
      incomplete = true;
      continue;
    }
    const {start, end, confidence, status} = item;
    const id = String(item.id ?? tokens.length);
    const validRange = Number.isInteger(start) && Number.isInteger(end) && start >= 0 && end >= start
      && end < offsets.length && reconstructed.slice(offsets[start], offsets[end]) === item.text;
    const box = ywOcrOriginalBounds(item.bbox, rotation, crop, image);
    const certain = ["clear", "high", "confirmed", "supported", "matched", "unchanged"].includes(status)
      || (item.needs_review === false && item.evidence === "two_readings_agree")
      || (Number.isFinite(confidence) && confidence >= .8);
    const flagged = item.needs_review === true || ["uncertain", "unresolved", "low", "ambiguous", "corrected",
      "missing", "inserted", "deleted", "review"].includes(status) || (Number.isFinite(confidence) && confidence < .8);
    if (!validRange || !box || ids.has(id)) incomplete = true;
    if (ids.has(id)) continue;
    ids.add(id);
    if (validRange) {
      if (covered.subarray(start, end).some(Boolean)) incomplete = true;
      covered.fill(1, start, end);
    }
    tokens.push({
      id, text: item.text, from: validRange ? offsets[start] : null, to: validRange ? offsets[end] : null,
      box, boxQuality: item.bbox_quality || "word",
      confidence: Number.isFinite(confidence) && confidence >= 0 && confidence <= 1 ? confidence : null,
      flagged: flagged || !certain, important: item.important !== false,
      alternatives: Array.isArray(item.alternatives) ? item.alternatives.map(value => typeof value === "string"
        ? value : value?.text).filter(value => typeof value === "string" && value.length <= 120).slice(0, 6) : [],
      editIds: Array.isArray(item.edit_ids) ? item.edit_ids.map(String) : [],
      evidence: typeof item.evidence === "string" ? item.evidence.slice(0, 240) : ""
    });
  }
  if (Array.from(reconstructed).some((character, i) => !covered[i] && /[\p{L}\p{N}]/u.test(character))) {
    incomplete = true;
  }
  const edits = (Array.isArray(result.edits) ? result.edits : []).filter(item => item && typeof item === "object")
    .map((item, i) => ({...item, id: String(item.id ?? "edit-" + i),
      originalBox: ywOcrOriginalBounds(item.bbox, rotation, crop, image),
      anchorBox: ywOcrOriginalBounds(item.anchor_box, rotation, crop, image)}));
  if (edits.some(item => item.needs_review !== false && !item.originalBox)) incomplete = true;
  return {raw, reconstructed, tokens, edits, fullReview: incomplete};
}

function ywOcrRemapTokens(tokens, before, value, activeToken = null) {
  if (before === value) return false;
  let start = 0, suffix = 0, needsFullReview = false;
  while (start < Math.min(value.length, before.length) && before[start] === value[start]) start++;
  while (suffix < Math.min(value.length, before.length) - start
    && before[before.length - 1 - suffix] === value[value.length - 1 - suffix]) suffix++;
  for (const token of tokens) {
    if (token.from === null || token.id === activeToken || token.to <= start) continue;
    if (token.from >= before.length - suffix) {
      token.from += value.length - before.length;
      token.to += value.length - before.length;
    } else if (token.from <= start && token.to >= before.length - suffix) {
      token.to += value.length - before.length;
      if (token.flagged) token.reviewed = false;
    } else {
      token.from = token.to = null;
      needsFullReview ||= token.flagged && token.important;
    }
  }
  return needsFullReview;
}

function Gi({draftId, committed = [], onConfirm}) {
  Jn();
  if (document.querySelector(".yw-photo")) return Promise.resolve(false);
  const returnFocus = document.activeElement;
  const route = location.hash;
  const online = location.protocol === "http:" || location.protocol === "https:";
  const dialog = document.createElement("dialog");
  dialog.className = "yw-photo yw-ocr46";
  dialog.setAttribute("aria-labelledby", "yw-ocr46-heading");
  dialog.innerHTML = `
    <header class="yw-photo-title"><h2 id="yw-ocr46-heading">照片导入与校对</h2>
      <button type="button" data-close aria-label="关闭照片导入">×</button></header>
    <div class="yw-photo-body">
      <div class="yw-photo-actions">
        <label class="yw-pick">拍照<input type="file" accept="image/*" capture="environment" aria-label="拍照"></label>
        <label class="yw-pick">从相册选择<input type="file" accept="image/*" aria-label="从相册选择"></label>
      </div>
      <section data-photo-tools hidden>
        <div class="yw-ocr-photo-grid">
          <figure><figcaption>原图</figcaption><div class="yw-ocr-frame" data-original>
            <canvas aria-label="原始照片"></canvas><span class="yw-ocr-box" data-box hidden></span>
          </div></figure>
          <details><summary>调整识别范围</summary>
            <figure><figcaption>识别用图</figcaption><canvas data-preview aria-label="裁剪和旋转后的识别用图"></canvas></figure>
            <div class="yw-photo-actions">
              <button type="button" data-rotate>向右旋转 90°</button>
              <label class="yw-ocr-touch"><input type="checkbox" data-contrast> 增强对比度</label>
            </div>
            <div class="yw-crop-grid">${Sa.map(([side, label]) => `<label>${label}边 <output>0%</output>
              <input aria-label="裁去${label}边" data-side="${side}" type="range" min="0" max="45" value="0">
            </label>`).join("")}</div>
          </details>
        </div>
        ${online ? `<div class="yw-photo-actions">
          <label class="yw-ocr-touch">字迹类型<select aria-label="字迹类型" data-mode>
            <option value="handwriting">手写英文</option><option value="print">印刷体</option>
          </select></label>
          <button type="button" data-recognize>识别图片文字</button></div>` : ""}
      </section>
      <p class="yw-photo-status" role="status" aria-live="polite"></p>
      <details data-timing hidden><summary>本次识别耗时</summary><p></p></details>
      <section data-review hidden>
        <h3>对照原图</h3><p data-count></p>
        <div class="yw-ocr-words" data-words aria-label="可定位的识别词"></div>
        <div class="yw-ocr-selection" data-selected hidden>
          <p data-description></p>
          <div class="yw-photo-actions" data-alternatives></div>
          <div class="yw-photo-actions">
            <button type="button" data-locate>查看原图位置</button>
            <button type="button" data-accept>这处已核对</button>
            <button type="button" data-select-edit>在正文中修改</button>
          </div>
        </div>
        <details data-edits hidden><summary>查看识别重建改动</summary><ul></ul></details>
        <details><summary>查看原始识别与重建稿</summary>
          <h4>原始 OCR</h4><pre data-raw></pre><h4>重建稿</h4><pre data-reconstructed></pre>
        </details>
      </section>
      <button type="button" data-use-recognized hidden>改用新识别结果</button>
      <label class="yw-photo-text">确认稿<textarea lang="en" spellcheck="false" autocorrect="off"
        autocapitalize="off" autocomplete="off" placeholder="可手工改字、标点和段落。" maxlength="50000"></textarea></label>
      <label class="yw-ocr-full-confirm" data-full-confirm hidden>
        <input type="checkbox" data-confirmed> 已逐句对照原图，无法定位的内容也已核对
      </label>
      <details><summary>不能自动识别时</summary><p>可在 iPhone「照片」里用实况文本拷贝英文，粘贴到确认稿后对照原图。</p></details>
    </div>
    <footer class="yw-ocr-footer">
      <button type="button" data-omit>此页暂不用于本次评分</button>
      <button type="button" class="yw-photo-confirm" disabled>插入作文</button>
    </footer>`;
  document.body.append(dialog);

  const find = selector => dialog.querySelector(selector);
  const pickers = [...dialog.querySelectorAll("input[type=file]")];
  const edges = [...dialog.querySelectorAll("[data-side]")];
  const text = find("textarea"), original = find("[data-original] canvas"), preview = find("[data-preview]");
  const status = find("[role=status]"), tools = find("[data-photo-tools]"), review = find("[data-review]");
  const insert = find(".yw-photo-confirm"), omit = find("[data-omit]"), close = find("[data-close]");
  const mode = find("[data-mode]"), recognizeButton = find("[data-recognize]"), contrast = find("[data-contrast]");
  const apply = find("[data-use-recognized]"), whole = find("[data-confirmed]"), selection = find("[data-selected]");

  function freshPage() {
    return {id: Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16)).join("-"),
      draftId, version: 1, order: Date.now(), filename: "", hasOriginal: false, rotation: 0, crop: Pi(),
      contrast: false, reading: null, lastReading: null, tokens: [], reviewedEdits: [], value: "",
      wholeConfirmed: false, manualNeedsFullReview: false, confirmed: null, omit: false};
  }
  let page = freshPage(), image = null, photoBlob = null, imageSize = null, suggested = null, selected = null;
  let busy = true, saving = false, storageReady = true, request = null, generation = 0;
  let queue = Promise.resolve();
  const live = () => dialog.isConnected && route === location.hash;
  const waiting = () => page.tokens.filter(token => token.flagged && token.important && !token.reviewed
    && token.box && token.from !== null);
  const independentEdits = () => (page.reading?.edits || []).filter(edit => edit.needs_review !== false
    && edit.originalBox && !page.tokens.some(token => token.important && token.from !== null && token.box
      && token.editIds?.includes(edit.id)));
  const pendingEdits = () => independentEdits().filter(edit => !(page.reviewedEdits || []).includes(edit.id));
  const full = () => !page.reading || page.reading.fullReview || page.manualNeedsFullReview;
  const hasContent = () => page.hasOriginal || Boolean(page.value.trim());

  function enqueue(blob) {
    if (!hasContent()) return queue;
    const snapshot = structuredClone(page);
    sessionStorageGuard(draftId, !snapshot.omit);
    queue = queue.catch(() => {}).then(async () => {
      try {
        await ywOcrSave(snapshot, blob);
        if (blob || !snapshot.hasOriginal || snapshot.id === page.id) storageReady = true;
      } catch (error) {
        storageReady = false;
        if (live()) status.textContent = ywOcrMessages.noStorage;
        throw error;
      } finally {
        if (live()) sync();
      }
    });
    queue.catch(() => {});
    return queue;
  }

  function sync() {
    const pending = waiting().length + pendingEdits().length;
    const unreadable = /\[\s*\?\s*\]/.test(text.value);
    whole.checked = page.wholeConfirmed;
    const confirmedPreview = page.reading?.provisional && page.wholeConfirmed;
    insert.disabled = busy || saving || !storageReady || (request && !confirmedPreview) || !text.value.trim()
      || unreadable || Boolean(pending) || (full() && !page.wholeConfirmed);
    omit.disabled = busy || saving || !storageReady || !hasContent();
    text.disabled = busy || saving;
    apply.hidden = suggested === null;
    if (recognizeButton) recognizeButton.disabled = busy || saving || !image || !!request;
    close.disabled = busy || saving;
    for (const control of [contrast, find("[data-rotate]"), ...pickers, ...edges]) control.disabled = saving;
    find("[data-full-confirm]").hidden = !full() || !hasContent();
    find("[data-count]").textContent = unreadable ? "稿中仍有 [?] 疑字。请对照原图补录，或保留此页稍后校对。" : pending ? `还有 ${pending} 处关键信息待核对。`
      : full() ? "部分内容无法逐词定位，请对照原图核对全文。" : "无待核的重要词。点按词语可查看原图。";
  }

  function draw() {
    if (!image) return;
    const started = performance.now();
    original.width = image.width;
    original.height = image.height;
    original.getContext("2d").drawImage(image, 0, 0);
    const view = qa(image, page.rotation, page.crop, page.contrast);
    preview.width = view.width;
    preview.height = view.height;
    preview.getContext("2d").drawImage(view, 0, 0);
    tools.hidden = false;
    page.lastDrawMs = Math.round(performance.now() - started);
  }

  function drawBox(token) {
    const box = find("[data-box]");
    box.hidden = !token?.box;
    if (!token?.box) return;
    for (const [index, property] of ["left", "top", "width", "height"].entries()) {
      box.style[property] = token.box[index] * 100 + "%";
    }
  }

  function showToken(token) {
    if (!token) {
      selected = null;
      selection.hidden = true;
      drawBox(null);
      return;
    }
    selected = token.id;
    selection.hidden = false;
    drawBox(token);
    const related = (page.reading?.edits || []).filter(edit => token.editIds?.includes(edit.id));
    const description = [token.text || "缺失处", token.boxQuality === "line" ? "只能定位到原图这一行" : "",
      token.reviewed ? "已核对" : token.flagged ? "待核对" : "",
      ...related.map(edit => ywOcrEditDescription(edit))].filter(Boolean).join(" · ");
    find("[data-description]").textContent = description;
    find("[data-locate]").hidden = !token.box;
    find("[data-select-edit]").hidden = token.from === null;
    find("[data-accept]").hidden = !token.flagged || !!token.reviewed || !token.box || token.from === null;
    const alternatives = find("[data-alternatives]");
    alternatives.replaceChildren();
    for (const edit of related.filter(item => item.originalBox)) {
      const target = document.createElement("button");
      target.type = "button";
      target.textContent = "定位原图改动";
      target.onclick = () => {
        drawBox({box: edit.originalBox});
        find("[data-original]").scrollIntoView({block: "nearest"});
      };
      alternatives.append(target);
    }
    for (const option of token.alternatives) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = option ? "用 " + option : "删除此处";
      button.disabled = token.from === null || !token.box;
      button.onclick = () => {
        const before = page.value;
        const from = token.from, to = token.to;
        text.setRangeText(option, from, to, "end");
        setText(before, token.id);
        token.from = from;
        token.to = from + option.length;
        token.reviewed = true;
        render();
        enqueue();
      };
      alternatives.append(button);
    }
  }

  function ywOcrEditDescription(edit) {
    const kind = edit.type || edit.kind;
    const label = edit.action === "review_only" ? "疑似行间补字，请核对正文是否漏录"
      : {"strike": "涂改划除", "insertion": "行间或旁侧补字", "occlusion": "遮盖"}[kind] || kind;
    return [label, edit.reading, edit.before ?? edit.raw, edit.after ?? edit.reconstructed]
      .filter(value => typeof value === "string" && value).join(" · ");
  }

  function render() {
    review.hidden = !page.reading;
    const words = find("[data-words]");
    words.replaceChildren();
    for (const token of page.tokens) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = token.from === null ? token.text || "缺失处" : (page.value.slice(token.from, token.to) || "缺失处");
      button.dataset.review = token.reviewed ? "checked" : token.flagged ? "pending" : "normal";
      button.setAttribute("aria-label", button.textContent + (token.flagged && !token.reviewed ? "，待核对" : ""));
      button.onclick = () => showToken(token);
      words.append(button);
    }
    find("[data-raw]").textContent = page.reading?.raw || "";
    find("[data-reconstructed]").textContent = page.reading?.reconstructed || "";
    const timing = ywOcrTimingLabel(page);
    find("[data-timing]").hidden = !timing;
    find("[data-timing] p").textContent = timing;
    const edits = find("[data-edits]");
    edits.hidden = !page.reading?.edits.length;
    const list = edits.querySelector("ul");
    list.replaceChildren();
    for (const edit of page.reading?.edits || []) {
      if (!edit || typeof edit !== "object") continue;
      const item = document.createElement("li");
      item.textContent = ywOcrEditDescription(edit);
      if (edit.originalBox) {
        const locate = document.createElement("button");
        locate.type = "button";
        locate.textContent = "定位改动";
        locate.onclick = () => {
          drawBox({box: edit.originalBox});
          find("[data-original]").scrollIntoView({block: "nearest"});
        };
        item.append(" ", locate);
      }
      if (edit.anchorBox) {
        const anchor = document.createElement("button");
        anchor.type = "button";
        anchor.textContent = "查看可能的插入位置";
        anchor.onclick = () => {
          drawBox({box: edit.anchorBox});
          find("[data-original]").scrollIntoView({block: "nearest"});
        };
        item.append(" ", anchor);
      }
      if (independentEdits().some(value => value.id === edit.id)) {
        const confirm = document.createElement("button");
        confirm.type = "button";
        confirm.textContent = pendingEdits().some(value => value.id === edit.id) ? "这处改动已核对" : "已核对";
        confirm.disabled = confirm.textContent === "已核对";
        confirm.onclick = () => {
          page.reviewedEdits = [...(page.reviewedEdits || []), edit.id];
          page.omit = false;
          render();
          enqueue();
        };
        item.append(" ", confirm);
      }
      list.append(item);
    }
    showToken(page.tokens.find(token => token.id === selected));
    sync();
  }

  function setText(before, activeToken = null) {
    const value = text.value;
    const lostAnchor = ywOcrRemapTokens(page.tokens, before, value, activeToken);
    page.manualNeedsFullReview = Boolean(page.manualNeedsFullReview || lostAnchor);
    page.value = value;
    page.omit = false;
    page.wholeConfirmed = false;
  }

  function applyReading(reading, complete = true) {
    page.reading = reading;
    page.tokens = reading.tokens.map(token => ({...token, reviewed: false}));
    page.reviewedEdits = [];
    page.value = text.value = reading.reconstructed;
    page.wholeConfirmed = false;
    page.manualNeedsFullReview = false;
    page.omit = false;
    selected = null;
    suggested = null;
    status.textContent = complete ? "识别完成。" : "文字已显示，正在核对涂改与疑字…";
    render();
    enqueue();
  }

  function cancelRequest() {
    request?.abort();
    request = null;
    suggested = null;
  }

  async function recognize() {
    if (!online || !image || busy || saving || request) return;
    const controller = new AbortController();
    let before = page.value;
    request = controller;
    const current = () => request === controller && live();
    status.textContent = "正在识别…";
    sync();
    try {
      const upload = await ywOcrUpload(photoBlob, imageSize, page, preview);
      if (!current()) return;
      const started = performance.now();
      const response = await fetch("/api/ocr", {method: "POST", body: upload.blob,
        headers: {"Content-Type": upload.type, "X-OCR-Mode": mode.value, "Accept": "application/x-ndjson"},
        mode: "same-origin", redirect: "error", cache: "no-store", signal: controller.signal});
      const result = await ywOcrResponse(response, previewResult => {
        if (!current()) return;
        const previewReading = ywOcrRead(previewResult, image, page.rotation, page.crop);
        previewReading.provisional = true;
        if (before === page.value && (!before.trim() || before === page.reading?.reconstructed)) {
          applyReading(previewReading, false);
          before = page.value;
        }
      });
      if (!current()) return;
      if (!response.ok) throw new Error(result?.error || "图片识别暂不可用。");
      const heap = performance.memory?.usedJSHeapSize;
      page.lastRequest = {ms: Math.round(performance.now() - started), bytes: upload.blob.size,
        type: upload.type, untouched: upload.untouched, jsHeapBytes: Number.isFinite(heap) && heap > 0 ? heap : null};
      const reading = ywOcrRead(result, image, page.rotation, page.crop);
      page.lastReading = reading;
      if (before === page.value && (!before.trim() || before === page.reading?.reconstructed)) {
        applyReading(reading);
      } else {
        suggested = reading;
        status.textContent = "新识别结果已准备好，当前确认稿仍保留。";
        render();
        enqueue();
      }
    } catch (error) {
      if (current()) status.textContent = error.message || "识别失败，可重试或手工录入。";
    } finally {
      if (current()) { request = null; sync(); }
    }
  }

  async function readPhoto(picker) {
    const file = picker.files[0];
    picker.value = "";
    if (!file || saving) return;
    if (file.size > 32 * 1024 * 1024) {
      status.textContent = "照片超过 32 MB，请先在相册缩小或选择截图。";
      return;
    }
    const version = ++generation;
    const current = () => version === generation && live();
    let loaded = false;
    cancelRequest();
    busy = true;
    status.textContent = "正在读取照片…";
    sync();
    try {
      const decoded = await ywOcrDecode(file);
      if (!current()) return;
      const typed = page.value === page.reading?.reconstructed ? "" : page.value;
      page = {...freshPage(), value: typed, filename: file.name, hasOriginal: true};
      image = decoded.canvas;
      imageSize = decoded;
      photoBlob = file;
      text.value = typed;
      selected = null;
      restoreControls();
      draw();
      render();
      await enqueue(file);
      loaded = true;
      if (current()) status.textContent = "原图已保存。";
    } catch (error) {
      if (current() && storageReady) status.textContent = "无法读取照片，请尝试 JPEG、PNG 或相册截图。";
    } finally {
      if (current()) { busy = false; sync(); }
    }
    if (current() && loaded && storageReady) void recognize();
  }

  function restoreControls() {
    contrast.checked = page.contrast;
    for (const edge of edges) {
      edge.value = page.crop[edge.dataset.side];
      edge.parentElement.querySelector("output").value = edge.value + "%";
    }
    whole.checked = page.wholeConfirmed;
  }

  function changedPhoto() {
    if (!image) return;
    cancelRequest();
    page.wholeConfirmed = false;
    whole.checked = false;
    status.textContent = "识别范围已调整，可重新识别。先前读法仍对应原始照片。";
    draw();
    enqueue();
    sync();
  }

  for (const picker of pickers) picker.onchange = () => void readPhoto(picker);
  find("[data-rotate]").onclick = () => {
    page.rotation = (page.rotation + 1) % 4;
    page.crop = Pi();
    restoreControls();
    changedPhoto();
  };
  contrast.onchange = () => { page.contrast = contrast.checked; changedPhoto(); };
  for (const edge of edges) {
    edge.oninput = () => {
      page.crop[edge.dataset.side] = Number(edge.value);
      edge.parentElement.querySelector("output").value = edge.value + "%";
      changedPhoto();
    };
  }
  if (recognizeButton) recognizeButton.onclick = () => void recognize();
  apply.onclick = () => { if (suggested) applyReading(suggested); };
  text.oninput = () => { setText(page.value); whole.checked = false; render(); enqueue(); };
  whole.onchange = () => { page.wholeConfirmed = whole.checked; page.omit = false; enqueue(); sync(); };
  find("[data-locate]").onclick = () => find("[data-original]").scrollIntoView({block: "nearest"});
  find("[data-select-edit]").onclick = () => {
    const token = page.tokens.find(value => value.id === selected);
    if (token?.from === null || !token) return;
    text.focus();
    text.setSelectionRange(token.from, token.to);
  };
  find("[data-accept]").onclick = () => {
    const token = page.tokens.find(value => value.id === selected);
    if (!token?.box || token.from === null) return;
    token.reviewed = true;
    page.omit = false;
    render();
    enqueue();
  };

  async function restore() {
    try {
      const active = await ywOcrLoad("active", draftId);
      if (!active || committed.some(entry => entry.id === active.pageId) || !live() || generation) return;
      const saved = await ywOcrLoad("pages", active.pageId);
      if (!saved) throw new Error(ywOcrMessages.noStorage);
      let decoded = null, blob = null;
      if (saved.hasOriginal) {
        const source = await ywOcrLoad("originals", saved.id);
        if (!source?.blob) throw new Error(ywOcrMessages.noStorage);
        blob = source.blob;
        decoded = await ywOcrDecode(blob);
      }
      if (!live() || generation) return;
      page = saved;
      image = decoded?.canvas || null;
      imageSize = decoded;
      photoBlob = blob;
      if (saved.lastReading && saved.lastReading.reconstructed !== saved.reading?.reconstructed) {
        suggested = saved.lastReading;
      }
      text.value = page.value;
      restoreControls();
      draw();
      render();
      status.textContent = saved.omit ? "已恢复暂不用于评分的照片校对稿。" : "已恢复上次的照片校对稿。";
    } catch (_) {
      if (live() && !generation) {
        status.textContent = ywOcrMessages.noStorage;
        storageReady = false;
      }
    } finally {
      if (live() && !generation) { busy = false; sync(); }
    }
  }

  return new Promise(resolve => {
    function finish(inserted) {
      if (!dialog.isConnected) return;
      cancelRequest();
      window.removeEventListener("hashchange", leave);
      window.removeEventListener("pagehide", leave);
      dialog.remove();
      if (location.hash === route) returnFocus?.focus?.();
      resolve(inserted);
    }
    function leave() { finish(false); }
    close.onclick = leave;
    dialog.oncancel = event => { event.preventDefault(); if (!busy && !saving) leave(); };
    omit.onclick = async () => {
      if (omit.disabled) return;
      saving = true;
      page.omit = true;
      cancelRequest();
      sync();
      try { await enqueue(); finish(false); } catch (_) { saving = false; sync(); }
    };
    insert.onclick = async () => {
      if (insert.disabled || !live()) return;
      saving = true;
      cancelRequest();
      page.confirmed = text.value.trim();
      status.textContent = "正在保存确认稿…";
      sync();
      try {
        await enqueue();
        const recorded = page.reading || page.lastReading;
        const ocrPage = {id: page.id, raw: recorded?.raw ?? null,
          reconstructed: recorded?.reconstructed ?? null, confirmed: page.confirmed};
        await onConfirm({text: page.confirmed, image: image ? preview.toDataURL("image/jpeg", .82) : null, ocrPage});
        sessionStorageGuard(draftId, false);
        await ywOcrClearPending(draftId, page.id).catch(() => {});
        finish(true);
      } catch (error) {
        if (live()) {
          status.textContent = error.message || "无法保存，请重试。";
          saving = false;
          sync();
        }
      }
    };
    window.addEventListener("hashchange", leave);
    window.addEventListener("pagehide", leave);
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    close.focus();
    sync();
    void restore();
  });
}
