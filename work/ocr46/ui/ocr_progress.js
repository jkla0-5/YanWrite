async function ywOcrResponse(response, onPreview) {
  if (!response.headers.get("Content-Type")?.includes("application/x-ndjson")) {
    return response.json().catch(() => null);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "", result = null;

  function accept(line) {
    if (!line.trim()) return;
    const item = JSON.parse(line);
    if (item.event === "preview") onPreview(item.result);
    if (item.event === "complete") result = item.result;
    if (item.event === "error") throw new Error(item.error || "识别中断，请重试。");
  }

  try {
    for (;;) {
      const {done, value} = await reader.read();
      pending += decoder.decode(value, {stream: !done});
      let newline;
      while ((newline = pending.indexOf("\n")) >= 0) {
        accept(pending.slice(0, newline));
        pending = pending.slice(newline + 1);
      }
      if (done) break;
    }
    accept(pending);
    if (!result) throw new Error("识别连接已中断，已显示的文字可继续校对。");
    return result;
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
