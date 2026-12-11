function ywFeedbackCard(title, description, quote = "") {
  return '<div class="check-line semantic-card"><div><b>' + p(title) + '</b>'
    + '<p>' + p(description) + '</p>'
    + (quote ? '<blockquote lang="en">' + p(quote) + '</blockquote>' : "")
    + '</div></div>';
}

function ywRuleScoreBasis(result, text) {
  if (!text.trim()) return "<p>本次没有提交作文正文，因此得 0 分。</p>";
  const checks = Array.isArray(result.checks) ? result.checks : [];
  const cards = checks.map(item => {
    const quote = Number.isInteger(item.start) && Number.isInteger(item.end)
      && text.slice(item.start, item.end) === item.evidence ? item.evidence : "";
    const description = item.matched ? "这一要求已在文中写出。"
      : item.partial ? "这一要求已有涉及，但意思还没有完整展开。"
      : "这一要求还缺少明确、完整的表述。";
    return ywFeedbackCard(item.label, description, quote);
  });
  const issues = (result.issues || []).filter(item => item.severity === "red"
    && text.slice(item.start, item.end) === item.original);
  for (const issue of issues.slice(0, 4)) {
    const correction = issue.replacement ? "建议改为“" + issue.replacement + "”。" : issue.suggestion;
    cards.push(ywFeedbackCard(issue.title, [issue.reason, correction].filter(Boolean).join(" "), issue.original));
  }
  const development = [
    ["reason", "原因说明", "文中给出了对现象或观点的原因说明。"],
    ["instance", "举例论证", "文中用事例补充了观点。"],
    ["contrast", "对比分析", "文中通过对比展开了讨论。"],
    ["stance", "观点表达", "文中表达了自己的看法或建议。"]
  ];
  const sentences = aa(text);
  for (const [kind, title, description] of development) {
    const sentence = sentences.find(item => ca[kind].test(item.text));
    if (sentence) cards.push(ywFeedbackCard(title, description, sentence.text));
  }
  const minimum = result.type === "small" ? 80 : 150;
  const maximum = result.type === "small" ? 130 : 220;
  if (result.wordCount < minimum) {
    cards.push(ywFeedbackCard("内容展开", "全文约 " + result.wordCount + " 词，篇幅较短，还需要补足相关说明。"));
  } else if (result.wordCount > maximum && result.type === "large") {
    cards.push(ywFeedbackCard("篇幅控制", "全文约 " + result.wordCount + " 词，超过建议篇幅，可精简重复或与主题关系较弱的内容。"));
  }
  if ((result.features?.duplicateRatio || 0) > .2) {
    cards.push(ywFeedbackCard("内容重复", "部分句段重复较多，未能提供更多有效论述。"));
  }
  return cards.join("") || "<p>这条记录缺少具体的批改说明，请重新批改。</p>";
}

function ywScoreBasis(result, text) {
  if (result.mode !== "semantic") return ywRuleScoreBasis(result, text);
  const placeholder = "正文证据支持原估分所在档次";
  const reasons = (Array.isArray(result.reasons) ? result.reasons : [])
    .filter(reason => typeof reason === "string" && reason.trim() && reason !== placeholder
      && !/模型|训练|校准|QWK|MAE|回归|算法/.test(reason))
    .map(reason => reason
      .replace("最高档需要可定位的完整任务和表达质量证据", "任务的完整性或表达质量尚不足以进入最高档")
      .replace("本地语法复核发现需要确认的结构问题", "句子结构中还有影响表达准确性的问题"));
  let evidence;
  try {
    evidence = readSemanticEvidence({
      mode: "semantic", prediction: result.score, band: result.band,
      decision: {reasons}, evidence: result.semanticEvidence
    }, text);
  } catch (_) {
    return '<p>这条记录缺少具体的批改说明，请重新批改。</p>';
  }

  const requirements = evidence.prompt.status === "known" ? evidence.requirements : [];
  const taskItems = requirements.map(item => ({
    ...item, title: item.basis || item.label || "题目要求"
  }));
  const expressions = [
    ["语言表达", evidence.language],
    ["篇章组织", evidence.organization],
    ["内容细节", evidence.specificity]
  ].filter(([, item]) => item).map(([title, item]) => ({...item, title}));
  const items = [...taskItems, ...expressions];
  const notes = reasons.length ? ve([...new Set(reasons)]) : "";
  const taskNotice = evidence.prompt.status === "known" ? ""
    : '<p>题目要求不完整，暂无法判断任务是否全部完成。</p>';
  const findings = items.map(item => {
    const status = shortStatus(item.status);
    const repeated = {
      uneven: "存在明显瑕疵", effective: "主要表达有效", weak: "表达明显受限"
    };
    const descriptions = [...new Set([item.meaning, item.impact].filter(value =>
      value && value !== status && value !== repeated[item.status]))];
    return '<div class="check-line semantic-card"><div><b>' + p(item.title) + '</b>'
      + '<p>评阅判断　' + p(status) + '</p>'
      + descriptions.map(value => '<p>' + p(value) + '</p>').join("")
      + item.quotes.slice(0, 1).map(quote => '<blockquote lang="en">' + p(quote.text) + '</blockquote>').join("")
      + '</div></div>';
  }).join("");
  return notes + taskNotice + findings;
}
