import re, unicodedata,json,sys
from pathlib import Path
import numpy as np
import onnxruntime as ort
p=Path(__file__).resolve().parent
class Entailment:
    def __init__(self,folder):
        self.vocab={w:i for i,w in enumerate((folder/'vocab.txt').read_text('utf8').splitlines())}
        opt=ort.SessionOptions();opt.intra_op_num_threads=2;opt.inter_op_num_threads=1
        self.sess=ort.InferenceSession(str(folder/'model_quantized.onnx'),opt,providers=['CPUExecutionProvider'])
    def encode(self,s):
        words=re.findall(r"[a-z0-9]+|[^\w\s]",unicodedata.normalize('NFKC',s).lower())
        ids=[]
        for w in words:
            cursor=0;parts=[]
            while cursor<len(w):
                end=len(w)
                while end>cursor:
                    v=self.vocab.get(('##' if cursor else '')+w[cursor:end])
                    if v is not None:break
                    end-=1
                if end==cursor:parts=[100];break
                parts.append(v);cursor=end
            ids.extend(parts)
        return ids
    def judge(self,text,hypotheses):
        prem=self.encode(text)[:270];pairs=[]
        for h in hypotheses:
            hs=self.encode(h)[:70];tokens=[101]+prem+[102]+hs+[102];seg=[0]*(len(prem)+2)+[1]*(len(hs)+1)
            pairs.append((tokens,seg))
        size=max(len(it[0]) for it in pairs)
        x=np.array([a+[0]*(size-len(a)) for a,b in pairs],dtype='int64')
        t=np.array([b+[0]*(size-len(b)) for a,b in pairs],dtype='int64')
        vals={'input_ids':x,'token_type_ids':t,'attention_mask':(x!=0).astype('int64')}
        logits=self.sess.run(None,{k.name:vals[k.name] for k in self.sess.get_inputs()})[0]
        prob=np.exp(logits-logits.max(axis=1,keepdims=True));return (prob/prob.sum(axis=1,keepdims=True)).round(5)
hyp={
'交代感谢缘由':'You helped me with something specific.','表达谢意':'I am grateful for what you did for me.',
'介绍个人条件':'I have skills or experience relevant to the position.','提出申请':'I want to apply for this job.',
'介绍历史景点':'There is a place of historical interest to visit.','介绍活动':'There will be an event.','发出邀请':'I would like you to attend.',
'另约时间':'I propose that we meet at a different time.','征求对方意见':'I want to hear what you think of my plan.',
'投诉':'I am dissatisfied with something that happened.','提供游览建议':'I offer you practical advice for your visit.',
'提出诉求':'I want you to resolve my problem.','提出调查计划':'I describe how I plan to conduct a survey.',
'祝贺当选':'I congratulate you on being elected.','致歉':'I apologize for what happened.',
'表达不满':'I am dissatisfied with something that happened.','要求解决':'I want you to resolve my problem.',
'要求退款':'I want my money back.','说明事情经过':'I explain what happened.',
'说明取消拜访并致歉':'I am sorry that I cannot visit as planned.','说明收到用过的球拍':'The racket I received was used.',
'送上祝福':'I wish you success.','邀请出席毕业典礼':'I invite you to attend the graduation ceremony.',
'写明举行时间':'I tell you when the ceremony takes place.','写明举行地点':'I tell you where the ceremony takes place.',
'推荐本市值得去的地点':'I recommend a place in my city for you to visit.','说明推荐地点的特色或价值':'I explain why this place is worth visiting.',
'表达对来校学生的欢迎':'I welcome you to our school.','给出针对校园生活的建议':'I offer advice about living on campus.',
'表达对限塑或塑料污染的看法':'I am concerned about pollution caused by plastic bags.',
'就缓解污染提出具体做法':'I recommend actions to reduce plastic pollution.',
'介绍短剧':'I describe a play adapted from a Chinese novel.','邀请朋友参演':'I invite you to take part in our play.'}
def evidence(model,text,points):
    pairs=[(k,hyp[k]) for k in points if k in hyp]
    if not pairs:return [],[0.5,0.5,0.5]
    out=model.judge(text,[h for _,h in pairs])
    return [(k,*map(float,row)) for (k,h),row in zip(pairs,out)],[float(np.mean(out[:,0])),float(min(out[:,0])),float(max(out[:,2]))]
if __name__=='__main__':
 from target import *
 built={r['id']:r for r in load(p/'builtin-tasks.json')}
 m=Entailment(p/'nli')
 print(m.judge("I regret that I cannot come. Could we meet next Thursday instead?",["I suggest a different time to meet.","I refuse to meet at another time."]))
 info={}
 for r in rows:
    task=r.get('task') or built[r['id']]
    info[r['key']]=evidence(m,r['text'],[q['label'] for q in task['points']])
 dump(p/'sem-data.json',info)
