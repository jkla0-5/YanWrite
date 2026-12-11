function fluencyInputs(text, lexicon) {
  const sentences=text.normalize("NFKC").replace(/[’‘]/g,"'").toLowerCase().match(/[^.!?\n]+/g)||[];
  const surprise=[],rare=[],missing=[],lengths=[],letters=[],syntax=[];
  for(const line of sentences) {
    const words=line.match(/[a-z]+/g)||[];
    if(!words.length)continue;
    lengths.push(words.length);
    for(let i=0;i<words.length;i++){
      const w=words[i],u=lexicon.u[w];
      const known=typeof u==='number';
      rare.push(!known||u<11?1:0); letters.push(w.length);
      if(!i)continue;
      const prev=words[i-1],v=lexicon.u[prev],b=lexicon.b[prev+' '+w];
      if(typeof v!=='number'||!known)continue;
      const linked=typeof b==='number';
      const cost=linked?Math.max(0,v-b):Math.min(15,Math.max(6,28-u*.5));
      surprise.push(cost); missing.push(Number(!linked));
      if(functionWords.has(w)||functionWords.has(prev))syntax.push(cost);
    }
  }
  const mean=a=>a.reduce((s,v)=>s+v,0)/Math.max(1,a.length);
  const quant=(a,q)=>a.length?a.slice().sort((x,y)=>x-y)[Math.floor((a.length-1)*q)]:0;
  return [mean(surprise),quant(surprise,.8),mean(syntax),quant(syntax,.8),mean(missing),mean(rare),mean(lengths),mean(letters),Math.log1p(letters.length),Math.log1p(lengths.length)];
}
