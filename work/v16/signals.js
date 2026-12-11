// Shared by training and offline scoring. No prompts, IDs, marks or teacher comments enter here.
const functionWords = new Set(("a an the this these those that it its itself there here my your our their her his i me mine we us you he she they them him his myself yourself which what who whom when where why how if whether because as although though since so then while until unless without despite of to for at in on by with from into over under between after before through about per up down out off than and or but nor both each every any all some many much most few more other another is are am was were be been being do does did doing done have has had having can could may might must shall should will would not never no very too also only just even really still such firstly secondly finally first second last like want need think hope wish please let make get give look go come take tell say ask help know good bad well better best would rather").split(" "));
function writingSignals(text) {
  const clean=text.normalize("NFKC").toLowerCase().replace(/[’‘]/g,"'").replace(/\b(?:li (?:ming|hua)|jim|jack)\b/g,"@");
  const tokens=clean.match(/[a-z]+(?:'[a-z]+)?|[.!?,;:]|@/g)||[];
  const words=tokens.filter(t=>/^[a-z]/.test(t));
  const features=Object.create(null);
  const add=(k,n=1)=>{features[k]=(features[k]||0)+n};
  const suffixes=["tion","ment","ness","able","ible","ous","ful","less","ing","ied","ed","ly","al","ity","er","s"];
  const shapes=tokens.map(t=>functionWords.has(t)||t.length<2?t:"~"+(suffixes.find(s=>t.length>s.length+2&&t.endsWith(s))||"w"));
  for(let i=0;i<shapes.length;i++){
    for(let n=1;n<=3 && i+n<=shapes.length;n++)add("g "+shapes.slice(i,i+n).join(" "));
    if(/^[a-z]/.test(tokens[i])){
      const a=tokens[i];
      if(i+1<tokens.length&&(functionWords.has(a)||functionWords.has(tokens[i+1]))) add("p "+a+" "+tokens[i+1]);
      if(a.length>=4)for(let j=0;j<a.length-2;j++)add("c "+a.slice(j,j+3));
    }
  }
  for(const k of Object.keys(features))features[k]=Math.log1p(features[k]);
  const count=words.length, unique=new Set(words).size;
  features["n log length"]=Math.log1p(count);
  features["n diversity"]=unique/Math.sqrt(Math.max(1,count));
  features["n runon"]=Math.log1p((clean.match(/[a-z][.!?,][a-z]/g)||[]).length);
  features["n punct"]=tokens.filter(t=>/[.!?]/.test(t)).length/Math.sqrt(count||1);
  features["n repeated"]=1-unique/(count||1);
  return features;
}
function transferScores(text,model) {
  const f=writingSignals(text);
  const out=model.bias.slice();
  for(const k of Object.keys(f)){
    if(!Object.hasOwn(model.terms,k))continue;
    const coef=model.terms[k];
    for(let j=0;j<out.length;j++)out[j]+=coef[j]*f[k];
  }
  return out;
}
