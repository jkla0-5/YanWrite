const ywOcrBackupStores = ["pages", "originals", "active"];

async function ywOcrExportBackup() {
  const snapshot = await ywOcrTransaction(ywOcrBackupStores, "readonly", (tx, done) => {
    const stores = {};
    done(stores);
    for (const name of ywOcrBackupStores) {
      const request = tx.objectStore(name).getAll();
      request.onsuccess = () => { stores[name] = request.result; };
    }
  });
  const originals = [];
  for (const {id, filename, blob} of snapshot.originals) {
    if (!(blob instanceof Blob)) throw new Error("一张原始照片无法读取，请重新导出。");
    originals.push({id, filename, type: blob.type, imageData: await Os(blob)});
  }
  return {...snapshot, originals};
}

function ywOcrReadBackup(stores) {
  const invalid = () => new Error("备份中的照片或校对记录无效，未导入任何记录。");
  const validId = id => typeof id === "string" && Boolean(id.trim());
  const uniqueRows = (name, key) => {
    const rows = stores?.[name];
    if (!Array.isArray(rows)) throw invalid();
    const ids = new Set();
    for (const row of rows) {
      if (!validId(row?.[key]) || ids.has(row[key])) throw invalid();
      ids.add(row[key]);
    }
    return rows;
  };
  const pages = uniqueRows("pages", "id");
  const pagesById = new Map(pages.map(page => [page.id, page]));
  for (const page of pages) {
    if (!validId(page.draftId) || page.version !== 1 || typeof page.value !== "string"
      || !Array.isArray(page.tokens) || !Array.isArray(page.reviewedEdits)
      || !page.crop || typeof page.hasOriginal !== "boolean") throw invalid();
  }
  const originals = uniqueRows("originals", "id").map(({id, filename, type, imageData}) => {
    if (!pagesById.get(id)?.hasOriginal || typeof filename !== "string"
      || typeof type !== "string") throw invalid();
    try {
      const decoded = Is(imageData);
      if (!decoded.size) throw invalid();
      return {id, filename, blob: decoded.slice(0, decoded.size, type)};
    } catch (_) {
      throw invalid();
    }
  });
  const active = uniqueRows("active", "draftId");
  if (active.some(pointer => pagesById.get(pointer.pageId)?.draftId !== pointer.draftId)) throw invalid();
  return {pages, originals, active};
}

async function ywOcrRestoreBackup(stores) {
  if (!ywOcrBackupStores.some(name => stores[name].length)) return 0;
  return ywOcrTransaction(ywOcrBackupStores, "readwrite", (tx, done) => {
    let originals = 0;
    done(originals);
    for (const name of ywOcrBackupStores) {
      const store = tx.objectStore(name);
      for (const row of stores[name]) {
        const request = store.getKey(row[store.keyPath]);
        request.onsuccess = () => {
          if (request.result !== undefined) return;
          store.add(row);
          if (name === "originals") done(++originals);
        };
      }
    }
  });
}

