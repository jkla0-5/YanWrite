function letterFeatures(text, task, result) {
  const body = getLetterBody(text.normalize("NFKC")).replace(/[’‘]/g, "'");
  const words = body.match(/[A-Za-z]+(?:'[A-Za-z]+)?/g) || [];
  const sentences = (body.match(/[^.!?\n]+[.!?]*/g) || []).filter(s => (s.match(/[a-z]+/gi)||[]).length >= 4);
  const evidence = readerEvidence(text, task);
  const repairs = [
    /\b(?:can|could|must|may|should|have to) (?:to \w+|arrived|given|went|wrote|received|attended|invited|participated|taken|visited|saw|bought|sent)\b/i,
    /\b(?:was|were|am|is|are) (?:buy|lend|return|do|go|give|use|make|like|offer)\b/i,
    /\b(?:have|has|had) (?:buy|lend|return|do|go|give|use|make|like|offer)\b/i,
    /\b(?:would|could) have been (?:missed|lost) (?:my|our|the|an?)\b/i,
    /\b(?:because|since) (?:of not (?:follow|use|check|see|have)\b|[^.!?]+,? (?:she|he|they) said[.!?]?$)\b/i,
    /\b(?:to (?:complaint|advice)|appreciate if|(?:occur|happen) (?:any|much|some) (?:trouble|difficulties|inconveniences?))\b/i,
    /\b(?:another|other new|good) replace (?:it|the|this)\b/i,
    /\b(?:need|needs|want|wants) (?:take|use|give|make|stop|seek|attend) (?:the|an?|our|my|your|some|\d+)\b/i,
    /\b(?:can|could) (?:skilled|communication)\b/i,
    /\b(?:is|are|was|were) it has been\b/i
  ];
  const severeSentences = sentences.filter(s => repairs.some(r=>r.test(s)) || evidence.damaged.includes(s.trim()));
  const plain = sentences.map(s=>s.trim()).filter(s=>!/^\s*(?:I (?:am writing|look forward|am looking forward|really hope)|Thank you|Once again|Please accept|I feel bad to trouble you|Again,)/i.test(s));
  const main = plain.length ? plain : sentences;
  const lex = fluencyInputs(main.join(" "), frequency);
  const context = result.features;
  const covered = result.checks.filter(c=>c.matched).length;
  const fraction = covered/Math.max(1,result.checks.length);
  const misspelling = result.issues.filter(a=>a.ruleId==="V-DICT-01").length;
  const eventConflict = evidence.conflicts.length;
  // Complaint evidence must appear in a sentence that supplies a fact or requests a remedy.
  const isComplaint = /投诉|complaint/i.test([task.genre,task.title,task.brief].join(" "));
  const purchase = /\b(?:bought|purchased|ordered|received|paid for|delivered|from your|your (?:shop|store|company|department))\b/i;
  const issue = /\b(?:broke|broken|does not work|didn't work|wrong size|delayed|dirty|scratched|refused|rude|defective|horrible|disappointing|damaged|battery|warranty|ignored|leaks?|waited|unsafe)\b/i;
  const remedy = /\b(?:refund|replace|repair|exchange|money back|reimburse|return|cancel|investigate)\b/i;
  const request = /\b(?:please|could you|would you|can you|if you (?:could|would|can)|I (?:would like|request|ask|expect)|I hope (?:you|to receive))\b/i;
  const problemSentence = sentences.find(s=>issue.test(s)&&!/\b(?:no problem|no issues)\b/i.test(s));
  const cleanRemedy = sentences.find(s=>remedy.test(s)&&request.test(s)&&!severeSentences.includes(s)&&!/\b(?:do not|don't) (?:want|need|request|ask for)\b/i.test(s));
  const complaintEvidence = isComplaint ? {
    incident: sentences.find(s=>purchase.test(s))?.trim() || "",
    problem: problemSentence?.trim() || "",
    requestedAction: cleanRemedy?.trim() || "",
    damagedRequest: sentences.some(s=>remedy.test(s)&&request.test(s)&&severeSentences.includes(s))
  } : null;
  return {
    flag: {covered, required:result.checks.length, wrongPerson:context.audienceConflict, tone:context.toneSignals, missingIntent:context.missingIntent, reversal:!!evidence.reversal, conflict:!!eventConflict, words:words.length, severeSentences, complaintEvidence},
    x: [fraction, context.formatRate, Math.min(1,words.length/95), Math.min(6,main.length)/6,
      Math.min(4,context.groundedSentences)/4, 1-Math.min(1,context.promptCopiedWords/26),
      Math.min(1,(misspelling+.5*Math.log1p(context.redDensity))/4),
      Math.min(1,severeSentences.length/Math.max(1,main.length)), Number(!!evidence.reversal),
      Number(!!context.audienceConflict || !!context.missingIntent || !!eventConflict),
      Math.min(2,context.toneSignals)/2, lex[2], lex[4], lex[5], context.clauseRatio]
  };
}
