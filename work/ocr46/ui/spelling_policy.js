function ywSpellingRecord(record) {
  const result = record?.result;
  if (!Array.isArray(result?.issues)) return record;
  const outdated = result.issues.some(issue => issue?.ruleId === "V-DICT-01"
    && (issue.severity !== "red" || issue.title !== "拼写错误"));
  if (!outdated) return record;

  const issues = result.issues.map(issue => {
    if (issue?.ruleId !== "V-DICT-01") return issue;
    const suggestion = issue.suggestion.replace("核对原意和专名，可比较 ", "建议词形：");
    return {...issue, title: "拼写错误", severity: "red", confidence: "高",
      reason: vi.reason, example: vi.example, suggestion,
      exercise: {...issue.exercise, question: "改正拼写：" + issue.original, answer: suggestion}};
  });
  const errors = issues.filter(issue => issue.severity === "red");
  const features = {...result.features, redDensity: 100 * errors.length / Math.max(1, result.wordCount)};
  if (Number.isFinite(features.sentenceCount)) {
    features.redSentenceShare = new Set(errors.map(issue => issue.sentence)).size
      / Math.max(1, features.sentenceCount);
  }
  const descriptions = values => values?.map(value => value.replaceAll("拼写待复核", "拼写错误")
    .replace(/全文标出 \d+ 处明确语言问题/, "全文标出 " + errors.length + " 处明确语言问题"));
  return {...record, result: {...result, issues, features,
    reasons: descriptions(result.reasons), nextSteps: descriptions(result.nextSteps)}};
}
