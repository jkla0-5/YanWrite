  // A reviewer may link a physical insertion to any text position, including
  // another physical line. No region inference ever changes text by itself.
  {
    const panel = document.createElement("details");
    panel.innerHTML = '<summary>圈选原图，核对补写或单个字母</summary><p>在确认稿选中要替换的文字，或把光标放到补写位置。然后在原图点两下，框出笔迹。</p><button type="button" data-place>记住文字位置并圈选</button><button type="button" disabled data-read>重读选区</button><p data-hint role="status"></p><div data-options></div><label>按原图抄写 <input type="text" autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="120"></label><button type="button" disabled data-write>写入选中的位置</button>';
    text.parentElement.after(panel);
    const elem = key => panel.querySelector(key);
    let ticket = null, first = null, box = null, answers = [], revision = 0;
    const usable = () => live() && !busy && !saving && !request && image;
    const current = () => usable() && ticket && page.id === ticket.id && page.value === ticket.snapshot;
    const hint = message => { elem("[data-hint]").textContent = message; };
    elem("[data-place]").onclick = () => {
      if (!usable()) return hint("请先导入原图并等候整页识别结束。");
      revision++;
      ticket = {id:page.id, snapshot:page.value, from:text.selectionStart, to:text.selectionEnd};
      first = null; box = null; answers = [];
      elem("[data-read]").disabled = elem("[data-write]").disabled = true;
      elem("[data-options]").replaceChildren();
      elem("input").value = text.value.slice(ticket.from,ticket.to);
      drawBox(null);
      hint("先点笔迹左上角，再点右下角。");
      original.scrollIntoView({block:"nearest"});
    };
    original.addEventListener("click", event => {
      if (!current() || box) return;
      const rect = original.getBoundingClientRect();
      const clamp = value => Math.min(1, Math.max(0,value));
      const point = [clamp((event.clientX-rect.left)/rect.width),clamp((event.clientY-rect.top)/rect.height)];
      if (!first) { first = point; return hint("再点选区另一角。"); }
      const selectedBox = [Math.min(first[0],point[0]),Math.min(first[1],point[1]),Math.abs(first[0]-point[0]),Math.abs(first[1]-point[1])];
      if (selectedBox[2]*original.width<4 || selectedBox[3]*original.height<4) { first=null; return hint("选区太小，请重新点两个角。"); }
      box=selectedBox;
      drawBox({box});
      elem("[data-read]").disabled = false;
      elem("[data-write]").disabled = false;
      hint("可重读这个选区，也可直接照原图抄写。");
      panel.scrollIntoView({block:"nearest"});
    });
    elem("[data-read]").onclick = async () => {
      if (!current() || !box) return hint("正文或照片已变动，请重新记住位置。");
      const version = ++revision;
      elem("[data-read]").disabled=true;
      hint("正在本机重读选区…");
      let blobUrl;
      try {
        let source=original;
        if (photoBlob) {
          blobUrl=URL.createObjectURL(photoBlob);
          const native=new Image();
          await new Promise((ok,fail)=>{native.onload=ok;native.onerror=fail;native.src=blobUrl;});
          source=native;
        }
        const w=source.naturalWidth || source.width, h=source.naturalHeight || source.height;
        const [x,y,bw,bh]=box;
        const scale=Math.min(1,1200/Math.max(bw*w,bh*h));
        const piece=Tn(Math.max(1,Math.round(bw*w*scale)),Math.max(1,Math.round(bh*h*scale)));
        piece.getContext("2d").drawImage(source,x*w,y*h,bw*w,bh*h,0,0,piece.width,piece.height);
        const data=await new Promise(resolve=>piece.toBlob(resolve,"image/png"));
        const response=await fetch("/api/ocr-region",{method:"POST",headers:{"Content-Type":"image/png"},body:data});
        const result=await response.json();
        if (!response.ok) throw new Error(result.error || "局部读取失败。");
        if (version!==revision || !current()) return;
        answers=Array.isArray(result.candidates)?result.candidates:[];
        const options=elem("[data-options]"); options.replaceChildren();
        for (const word of answers) {
          const button=document.createElement("button"); button.type="button"; button.textContent=word;
          button.onclick=()=>{elem("input").value=word;}; options.append(button);
        }
        hint(answers.length?"对照原图选择或手动改正，确认后再写入。":"选区没有可辨认的候选，请对照原图。");
      } catch(error) {
        if (version===revision && current()) hint(error.message || "局部读取失败。");
      } finally {
        if(blobUrl) URL.revokeObjectURL(blobUrl);
        if(version===revision && current()) elem("[data-read]").disabled=false;
      }
    };
    elem("[data-write]").onclick=() => {
      if(!current() || !box) return hint("正文或照片已变动，请重新记住位置。");
      const value=elem("input").value, old=page.value.slice(ticket.from,ticket.to);
      if (!old && !value) return hint("请按原图填写补写内容。");
      page.manualRegions ??= [];
      page.manualRegions.push({bbox:box.slice(),before:old,after:value,from:ticket.from,to:ticket.to,alternatives:answers.slice(),positionUnits:"utf16",confirmed:true});
      const before=page.value;
      text.value=before.slice(0,ticket.from)+value+before.slice(ticket.to);
      text.dispatchEvent(new Event("input"));
      ticket=null; revision++;
      elem("[data-read]").disabled=elem("[data-write]").disabled=true;
      hint("已记录原图位置及本次修改。");
    };
  }
