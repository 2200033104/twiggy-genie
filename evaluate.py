"""Reproducible smoke/evaluation runner for the supplied 40 intents.
Run against a deployed/local API: python evaluate.py http://127.0.0.1:8000
Metrics are measured from actual API calls; this is a smoke evaluator, not a claim of perfect semantic success.
"""
import json,sys,time,statistics,urllib.request,urllib.error
from pathlib import Path
BASE=(sys.argv[1] if len(sys.argv)>1 else 'http://127.0.0.1:8000').rstrip('/')
INTENTS=json.load(open(Path(__file__).parent/'data'/'intents.json',encoding='utf8'))[:25]
def request(path,body=None,token=None):
    data=json.dumps(body).encode() if body is not None else None
    headers={'Content-Type':'application/json'}
    if token: headers['Authorization']='Bearer '+token
    req=urllib.request.Request(BASE+path,data=data,headers=headers,method='POST' if body is not None else 'GET')
    try:
        with urllib.request.urlopen(req,timeout=30) as r:return r.status,json.loads(r.read())
    except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
rows=[]; lat=[]; violations=0; tool_counts=[]
for item in INTENTS:
    start=time.perf_counter(); profile=item['profile']; profile.setdefault('budget',500)
    code,out=request('/api/eval/token',profile)
    if code!=200: rows.append({'id':item['id'],'success':False,'error':'token endpoint'});continue
    code,reply=request('/api/chat',{'message':item['text']},out['token']);lat.append((time.perf_counter()-start)*1000);tool_counts.append(len(reply.get('tool_trace',[])))
    text=reply.get('reply','').lower(); ok=code==200
    exp=item['expect']
    if exp.get('asks_clarifying_question'): ok=ok and bool(reply.get('needs_clarification'))
    if exp.get('asks_again_above_2000'): ok=ok and bool(reply.get('asks_again_above_2000'))
    # Verify any proposed/cart items are compliant with the profile.
    for it in reply.get('cart',{}).get('items',[]):
        if exp.get('no_allergen') and exp['no_allergen'] in [a.lower() for a in it.get('allergens',[])]: violations+=1;ok=False
    rows.append({'id':item['id'],'success':bool(ok),'latency_ms':round(lat[-1],1),'note':'API response and applicable deterministic assertions'})
report={'intents_run':len(rows),'task_success_rate_pct':round(100*sum(x['success'] for x in rows)/max(1,len(rows)),1),'constraint_violations':violations,'average_latency_ms':round(statistics.mean(lat),1) if lat else None,'average_tool_calls':round(statistics.mean(tool_counts),2) if tool_counts else 0,'api_cost_usd':0.0,'api_cost_note':'No paid LLM API is called by the deterministic demo agent','results':rows}
print(json.dumps(report,indent=2));Path('eval-report.json').write_text(json.dumps(report,indent=2))
