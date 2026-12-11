"""Install the OCR verification panel into the composed v41+ YanWrite workbench."""

from pathlib import Path

HERE = Path(__file__).resolve().parent


def replace_once(html, old, new):
    if html.count(old) != 1:
        raise ValueError(f"Unsupported OCR editor binding: {old[:70]!r}")
    return html.replace(old, new, 1)


def attach_spelling_policy(html: bytes) -> bytes:
    source = (HERE / "spelling_policy.js").read_bytes()
    if b"</script" in source.lower():
        raise ValueError("Inline spelling policy contains an unsafe closing tag")
    html = replace_once(html, b"function Gi({draftId,", source + b"\nfunction Gi({draftId,")
    old = 'id:"V-DICT-01",category:Y,title:"拼写待复核",severity:"orange",reason:"英美词表未收录这个拼写，附近存在相差一次编辑的标准词形。姓名、术语、外来词和有意创造的新词都可能正确。",example:"A spelling dictionary can suggest a word, but the writer must choose the intended meaning."'
    new = 'id:"V-DICT-01",category:Y,title:"拼写错误",severity:"red",reason:"该单词拼写不正确，请按原意改正。",example:"Every student can learn from a museum visit."'
    html = replace_once(html, old.encode(), new.encode())
    html = replace_once(html, '"核对原意和专名，可比较 "+m.join("、")+"。"'.encode(),
                        '"建议词形："+m.join("、")+"。"'.encode())
    html = replace_once(html,
                        b'issue => issue.severity === "red" && issue.start < end && issue.end > start',
                        b'issue => issue.severity === "red" && !(id === "L-SPELL" && issue.ruleId === "V-DICT-01")'
                        b' && issue.start < end && issue.end > start')
    html = replace_once(html, b'const suspicious = issues.filter(issue=>issue.ruleId==="V-DICT-01");',
                        b'const suspicious = issues.filter(issue=>issue.ruleId==="V-DICT-01"&&issue.severity!=="red");')
    html = replace_once(html, b'var Re=(e,n)=>gi(e,"get",n),Ze=e=>gi(e,"getAll");',
                        b'var Re=(e,n)=>gi(e,"get",n).then(value=>e==="records"?ywSpellingRecord(value):value),'
                        b'Ze=e=>gi(e,"getAll").then(values=>e==="records"?values.map(ywSpellingRecord):values);')
    html = replace_once(html, b'async function Bn(){let e=await As(),n={};',
                        b'async function Bn(){let e=await As(),n={};e.records=e.records.map(ywSpellingRecord);')
    return replace_once(html, b'for(let o of r){if(pi(o),!oi(t,o))',
                        b'for(let o of r){if(t==="records")o=ywSpellingRecord(o);if(pi(o),!oi(t,o))')


def attach_score_feedback(html: bytes) -> bytes:
    source = (HERE / "score_feedback.js").read_bytes()
    if b"</script" in source.lower():
        raise ValueError("Inline score feedback contains an unsafe closing tag")
    start = b"function Gi({draftId,"
    html = replace_once(html, start, source + b"\n" + start)
    old = """'+ve(s.reasons)+'<p class="caution"><b>'+p(s.confidence)+"</b>　"+p(s.uncertainty)+"</p>"+(s.warnings?.length?ve(s.warnings):"")+"<small>"+p(s.method)+" · "+p(s.version)+"</small>"+(semantic?"":Da(s))"""
    new = """'+ywScoreBasis(s,e.text)"""
    html = replace_once(html, old.encode(), new.encode())
    html = replace_once(html,
        'p(semantic?"本机语义评分":r?"本机规则评分":"本次参考估分")'.encode(),
        'p("本次评分")'.encode())
    html = replace_once(html,
        """p(s.band)+"</b>"+(semantic?"":"<p>复核区间 "+p(s.range[0])+"–"+p(s.range[1])+" 分</p>")""".encode(),
        'p(s.band)+"</b>"'.encode())
    html = replace_once(html,
        """</p><small>"+p(i.ruleId)+" · "+p(i.category)+" · 判断可信度 "+p(i.confidence)+'</small><button""".encode(),
        """</p>"+'<button""".encode())
    html = replace_once(html, "iPhone 安装与恢复指南".encode(), "使用与备份恢复".encode())
    html = replace_once(html, '"title":"在 iPhone 上安装和恢复研写"'.encode(),
                        '"title":"使用与备份恢复"'.encode())
    manual_start = html.index(b'"research/install.md":' + b"`")
    manual_end = html.index(b',"research/', manual_start)
    manual = """# 使用与备份恢复

在电脑或手机浏览器中使用工作台。

## 打开工作台

电脑双击 Start-YanWrite.cmd。手机与运行工作台的电脑连接同一 Wi-Fi，运行 Pair-Phone.cmd 后，用手机浏览器打开显示的配对链接。

## 写作与批改

选择英语一题目，输入作文或导入照片。对照原图完成文字校对后，提交批改。可从批改记录继续修改并复批。

## 备份与恢复

在「我的 → 导出备份」保存 JSON 文件。换浏览器或设备后，在同一位置导入。备份包含作文、OCR 原图、校对稿、错题和设置。同编号记录保留本机已有内容。
"""
    html = html[:manual_start] + b'"research/install.md":' + b"`" + manual.encode() + b"`" + html[manual_end:]
    return html


def attach_backup_and_scope(html: bytes) -> bytes:
    source = (HERE / "ocr_backup.js").read_bytes()
    if b"</script" in source.lower():
        raise ValueError("Inline OCR backup contains an unsafe closing tag")
    start = b"function Gi({draftId,"
    html = replace_once(html, start, source + b"\n" + start)
    html = replace_once(html,
        b'let i={app:"YanWrite",version:1,exportedAt:new Date().toISOString(),stores:n,sha256:await mi(n)};',
        b'n.ocr=await ywOcrExportBackup();'
        b'let i={app:"YanWrite",version:2,exportedAt:new Date().toISOString(),stores:n,sha256:await mi(n)};')
    html = replace_once(html, b'n?.app!=="YanWrite"||n.version!==1||!n.stores',
        b'n?.app!=="YanWrite"||![1,2].includes(n.version)||!n.stores')
    html = replace_once(html,
        b'i.push({store:t,value:o})}}let s=await He();if(!s){',
        b'i.push({store:t,value:o})}}const ocr=n.version===2?ywOcrReadBackup(n.stores.ocr):null;'
        b'let s=await He(),photosRestored=0;if(ocr){'
        b'if(!s)throw new Error(ywOcrMessages.noStorage);photosRestored=await ywOcrRestoreBackup(ocr)}if(!s){')
    html = replace_once(html, b'let a={imported:0,skipped:0};r(a);for(let{store:o,value:c}of i)',
        b'let a={imported:0,skipped:0,photosRestored};r(a);for(let{store:o,value:c}of i)')
    message = 'c.imported+" 条，同编号跳过 "+c.skipped+" 条。"'.encode()
    backup_status = 'c.imported+" 条，同编号跳过 "+c.skipped+" 条。"+(c.photosRestored?" 已恢复 "+c.photosRestored+" 张 OCR 原图。":"")'.encode()
    if html.count(message) != 2:
        raise ValueError("Unsupported OCR backup status binding")
    html = html.replace(message, backup_status)
    html = replace_once(html,
        '备份包含作文、照片、错题和设置。导入时按编号合并，同编号保留设备上的记录。'.encode(),
        '备份包含作文、错题、设置、OCR 校对稿和原始照片。导入按编号合并，保留本机已有记录。旧版备份可导入，其中缺失的原图需从原设备重新导出。'.encode())
    html = replace_once(html,
        '<label class="field">题目名称<input id="custom-title"'.encode(),
        '<label class="field">英语一题目名称<input id="custom-title"'.encode())
    submit = b"  const snapshot = structuredClone(e);"
    scope = r'''
  if (snapshot.prompt.custom) {
    const englishTwo = /英语\s*(?:\(\s*(?:二|2|II)\s*\)|(?:二|2|II)(?![\dI]))|英\s*[二2](?!\d)|\bEnglish\s*(?:\(\s*)?(?:II|2)\b/i;
    const examLabels = [snapshot.prompt.title, snapshot.prompt.brief.split(/\r?\n/, 1)[0]];
    if (examLabels.some(label => englishTwo.test(label.normalize("NFKC")))) {
      n.toast("当前只批改考研英语一，请改用英语一题目。");
      s("#custom-title")?.focus();
      return;
    }
  }'''
    return replace_once(html, submit, submit + scope.encode())


def workbench_html(html: bytes) -> bytes:
    start = b"function Gi({onConfirm}) {"
    end = b"function Ba(e){"
    if html.count(start) != 1 or html.count(end) != 1:
        raise ValueError("Apply the OCR extension after the v41 photo dialog")
    left, dialogue = html.split(start, 1)
    _, right = dialogue.split(end, 1)
    source = b"\n".join((HERE / name).read_bytes() for name in ("ocr_store.js", "ocr_progress.js", "photo_ui46.js"))
    styles = (HERE / "photo_ui46.css").read_bytes()
    if b"</script" in source.lower() or b"</style" in styles.lower():
        raise ValueError("Inline OCR panel contains an unsafe closing tag")
    html = left + b"\n" + source + b"\n" + end + right
    html = replace_once(html, b"</head>", b"<style>" + styles + b"</style></head>")
    html = attach_spelling_policy(attach_score_feedback(attach_backup_and_scope(html)))
    html = replace_once(html,
        b'<textarea lang="en" spellcheck="false" autocapitalize="sentences" id="essay"',
        b'<textarea lang="en" spellcheck="false" autocorrect="off" autocapitalize="off" autocomplete="off" id="essay"')
    html = replace_once(html,
        b"Gi({onConfirm:async({text:k,image:z})=>{",
        b"Gi({draftId:e.id,committed:e.ocrPages,onConfirm:async({text:k,image:z,ocrPage})=>{")
    html = replace_once(html,
        b"let K=t.value,te=e.image,re=e.images||[],oe=",
        b"let K=t.value,te=e.image,re=e.images||[],ocrBefore=e.ocrPages,oe=")
    html = replace_once(html,
        b"t.value=X,z&&(e.image=z,e.images=[...oe,z]),b();",
        b"if(ocrPage && !await He()) throw new Error(ywOcrMessages.noStorage);"
        b"t.value=X,z&&(e.image=z,e.images=[...oe,z]);"
        b"if(ocrPage)e.ocrPages=[...(e.ocrPages||[]),ocrPage];b();")
    html = replace_once(html,
        b"e.image=te,e.images=re,b(),Z",
        b"e.image=te,e.images=re,e.ocrPages=ocrBefore,b(),Z")
    html = replace_once(html,
        b'async function Vi(e,n){let[i,s,t,r]=e.split("/"),a,o,c="",l=null,d=null,u=[];',
        b'async function Vi(e,n){let[i,s,t,r]=e.split("/"),a,o,c="",l=null,d=null,u=[],ocrPages=[];')
    html = replace_once(html, b"d=m.image,u=m.images||[]}if(!a)", b"d=m.image,u=m.images||[],ocrPages=m.ocrPages||[]}if(!a)")
    html = replace_once(html, b"text:c,parentId:l,image:d,images:u,time:", b"text:c,parentId:l,image:d,images:u,ocrPages,time:")
    newline = b"\r\n" if b"if (!useSemantic) lockEditor();\r\n" in html else b"\n"
    html = replace_once(html,
        newline.join((b"if (!useSemantic) lockEditor();", b"  try {", b"    await h();")),
        b"if (!useSemantic) lockEditor();\n  try {\n"
        b"    if (await ywOcrPendingBlocks(snapshot.id, snapshot.ocrPages)) {\n"
        b"      n.toast(ywOcrMessages.pending);\n"
        b"      s('#photo-import')?.focus();\n"
        b"      return;\n"
        b"    }\n"
        b"    if (!isCurrent() || snapshot.text !== t.value) return;\n"
        b"    await h();")
    html = replace_once(html,
        b"parentId: snapshot.parentId || null, image: snapshot.image || null, images: snapshot.images || [], result",
        b"parentId: snapshot.parentId || null, image: snapshot.image || null, images: snapshot.images || [],"
        b" ocrPages: snapshot.ocrPages || [], result")
    html = replace_once(html,
        b"""+'<div class="result-layout"><div class="result-main">""",
        b"""+ywOcrHistoryLinks(e.ocrPages)+'<div class="result-layout"><div class="result-main">""")
    return html
