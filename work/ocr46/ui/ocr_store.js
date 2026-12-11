const ywOcrMessages = {
  noStorage: "无法把稿件可靠地保存到这台设备。请保留照片和文字，恢复浏览器存储后再试。",
  pending: "有一页照片仍在校对。请打开「拍照导入」，确认插入或选择暂不采用这页。"
};
let ywOcrDatabase;

function ywOcrOpenDatabase() {
  if (!ywOcrDatabase) {
    ywOcrDatabase = new Promise((resolve, reject) => {
      const request = indexedDB.open("yanwrite-ocr46-local", 1);
      let blocked = false;
      request.onupgradeneeded = () => {
        for (const [name, keyPath] of [["pages", "id"], ["originals", "id"], ["active", "draftId"]]) {
          request.result.createObjectStore(name, {keyPath});
        }
      };
      request.onblocked = () => {
        blocked = true;
        reject(new Error(ywOcrMessages.noStorage));
      };
      request.onerror = () => reject(request.error);
      request.onsuccess = () => {
        if (blocked) return request.result.close();
        request.result.onversionchange = () => {
          request.result.close();
          ywOcrDatabase = null;
        };
        resolve(request.result);
      };
    }).catch(error => {
      ywOcrDatabase = null;
      throw error;
    });
  }
  return ywOcrDatabase;
}

async function ywOcrTransaction(stores, mode, run) {
  const db = await ywOcrOpenDatabase();
  return new Promise((resolve, reject) => {
    let transaction;
    let result;
    try {
      transaction = db.transaction(stores, mode);
      transaction.oncomplete = () => resolve(result);
      transaction.onabort = () => reject(transaction.error || new Error(ywOcrMessages.noStorage));
      run(transaction, value => { result = value; });
    } catch (error) {
      transaction?.abort();
      reject(error);
    }
  });
}

function ywOcrLoad(store, key) {
  return ywOcrTransaction([store], "readonly", (tx, done) => {
    const request = tx.objectStore(store).get(key);
    request.onsuccess = () => done(request.result || null);
  });
}

function ywOcrSave(page, blob) {
  return ywOcrTransaction(blob ? ["pages", "active", "originals"] : ["pages", "active"], "readwrite", tx => {
    tx.objectStore("pages").put(page);
    if (blob) tx.objectStore("originals").put({id: page.id, blob, filename: page.filename});
    const pointer = tx.objectStore("active");
    if (blob || !page.hasOriginal) {
      pointer.put({draftId: page.draftId, pageId: page.id});
    }
  });
}

function ywOcrClearPending(draftId, pageId) {
  return ywOcrTransaction(["active"], "readwrite", tx => {
    const store = tx.objectStore("active");
    const current = store.get(draftId);
    current.onsuccess = () => {
      if (current.result?.pageId === pageId) store.delete(draftId);
    };
  });
}

async function ywOcrPendingBlocks(draftId, committed = []) {
  try {
    const active = await ywOcrLoad("active", draftId);
    if (!active) return sessionStorageGuard(draftId);
    if (committed.some(item => item.id === active.pageId)) return false;
    const page = await ywOcrLoad("pages", active.pageId);
    return !page || !page.omit;
  } catch (_) {
    // A legacy text-only editor remains usable even if this optional store is inaccessible.
    // An open panel still disables OCR insertion until its own transaction succeeds.
    return sessionStorageGuard(draftId);
  }
}

function sessionStorageGuard(draftId, value) {
  try {
    const key = "yanwrite-ocr-pending-" + draftId;
    if (value === true) sessionStorage.setItem(key, "1");
    if (value === false) sessionStorage.removeItem(key);
    return sessionStorage.getItem(key) === "1";
  } catch (_) {
    return false;
  }
}

const ywOcrHistoryData = new Map();
function ywOcrHistoryLinks(pages) {
  if (!Array.isArray(pages) || !pages.length) return "";
  const shown = pages.filter(page => page && typeof page.id === "string").slice(0, 8);
  if (!shown.length) return "";
  ywOcrHistoryData.clear();
  for (const page of shown) ywOcrHistoryData.set(page.id, page);
  return '<details class="panel pad yw-ocr-history"><summary>照片与识别记录</summary>' +
    shown.map((page, index) =>
      '<button type="button" data-yw-ocr-history="' + p(page.id) + '">查看第 ' + (index + 1) + ' 页</button>'
    ).join("") + "</details>";
}

document.addEventListener("click", async event => {
  const trigger = event.target.closest?.("[data-yw-ocr-history]");
  if (!trigger || document.querySelector(".yw-photo")) return;
  const record = await ywOcrLoad("pages", trigger.dataset.ywOcrHistory).catch(() => null);
  const source = await ywOcrLoad("originals", trigger.dataset.ywOcrHistory).catch(() => null);
  const metadata = ywOcrHistoryData.get(trigger.dataset.ywOcrHistory);
  if (!trigger.isConnected || document.querySelector(".yw-photo")) return;
  const dialog = document.createElement("dialog");
  dialog.className = "yw-photo yw-ocr46";
  dialog.setAttribute("aria-label", "照片与识别记录");
  dialog.innerHTML = '<header class="yw-photo-title"><h2>照片与识别记录</h2><button type="button" data-close aria-label="关闭">×</button></header>' +
    '<div class="yw-photo-body"><div data-original></div><div data-editions></div></div>';
  const original = dialog.querySelector("[data-original]");
  let url;
  if (source?.blob) {
    url = URL.createObjectURL(source.blob);
    const img = document.createElement("img");
    img.src = url;
    img.alt = "导入时保存的原始照片";
    const link = document.createElement("a");
    link.href = url;
    link.download = source.filename || "原始照片";
    link.textContent = "下载原始照片";
    original.append(img, link);
  } else {
    original.textContent = "当前设备上找不到这页原始照片。";
  }
  const editions = dialog.querySelector("[data-editions]");
  for (const [label, value] of [
    ["原始 OCR", record?.reading?.raw ?? record?.lastReading?.raw ?? metadata?.raw],
    ["重建稿", record?.reading?.reconstructed ?? record?.lastReading?.reconstructed ?? metadata?.reconstructed],
    ["插入时确认的稿件", record?.confirmed ?? metadata?.confirmed]
  ]) {
    const heading = document.createElement("h3");
    heading.textContent = label;
    const body = document.createElement("pre");
    body.textContent = value ?? "未保存";
    editions.append(heading, body);
  }
  const timing = ywOcrTimingLabel(record);
  if (timing) {
    const aside = document.createElement("p");
    aside.textContent = timing;
    editions.append(aside);
  }
  const close = () => {
    if (url) URL.revokeObjectURL(url);
    window.removeEventListener("hashchange", close);
    dialog.remove();
    if (trigger.isConnected) trigger.focus();
  };
  dialog.querySelector("[data-close]").onclick = close;
  dialog.oncancel = e => { e.preventDefault(); close(); };
  window.addEventListener("hashchange", close);
  document.body.append(dialog);
  if (typeof dialog.showModal === "function") dialog.showModal();
  else dialog.setAttribute("open", "");
});
