"""Real CLI sessions. PROVIDER_URL and PROVIDER_KEY come from the environment."""
import sys,os,json,re
from catalog_check import prepared
from verify import TARGET, FREQUENCY

driver=os.environ.get('DRIVER','openai-chat')
model=os.environ.get('MODEL','deepseek-flash')
config=f"""[models]
chat = "synthetic/{model}"
[providers.synthetic]
driver = {json.dumps(driver)}
base_url = {json.dumps(os.environ.pop("PROVIDER_URL"))}
key = {{secret="fixture-credential"}}
[providers.synthetic.models."{model}"]
window = 128000
"""
if model=='deepseek-flash':
    config+='price = {input = 0.15, cache_read = 0.003, output = 0.60, currency = "USD"}\n'
credentials='fixture-credential = '+json.dumps(os.environ.pop('PROVIDER_KEY'))+'\n'
modes=['full','preset','manual','auto']
def selection(mode):
    preset='[preset]\nname = "Review"\nunlisted = "off"\n'
    if mode=='auto': preset+='auto_lazy = true\n'
    preset+='[features]\nmcp-stats = true\n[limits]\nunattended_steps = 8\n'
    if mode=='preset':
        preset+='[tools]\n'+''.join(f'{name}_{i} = false\n' for i in range(1,20) for name in (TARGET,FREQUENCY))
    if mode=='manual':
        preset+='[lazy]\nmcp-stats = true\n[lazy_tools]\nmcp__stats__summarize = false\nmcp__stats__frequency = true\n'
    return preset

def run(mode,length,repeat):
    with prepared(sys.argv[1],sys.argv[2],2,False,config,False,credentials,selection(mode)) as (home,cli,ask):
        def events():
            return [json.loads(line) for p in (home/'root/sessions').glob('*/*.jsonl') for line in p.read_text().splitlines()]
        def calls():
            f=home/'calls.jsonl'
            return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
        def turn(stage,prompt,new=False):
            before=len(events())
            seen=len(calls())
            try:
                answer=ask('synthetic/'+model,prompt) if new else cli('ask','-c','--timeout','80s',prompt)
            except RuntimeError as ex:
                print(json.dumps(dict(error=str(ex),mode=mode,length=length,stage=stage)),flush=True)
                answer=''
            rows=events()[before:]
            sent=[e['body'] for e in rows if e['kind']=='model.called']
            tools=[b for e in rows if e['kind']=='message.assistant' for b in e['body']['blocks'] if b['type']=='tool_call']
            queries=[json.loads(t['args']) for t in tools if t['name']=='plugin_describe']
            got=calls()[seen:]
            used=[x['name'] for x in got]
            args=[x['arguments'] for x in got]
            if stage=='context': passed='READY' in answer and not used
            else:
                nums=[float(n) for n in re.findall(r'(?<![\d.])\d+(?:\.\d+)?',answer)]
                passed=all(n in nums for n in means) and any(k.startswith('summarize') and x.get('values')==values and x.get('percentiles')==[75] for k,x in zip(used,args))
                if stage=='pair':
                    passed=passed and 'timeout' in answer.lower() and 3 in nums and any(k.startswith('frequency') and x.get('items')==labels for k,x in zip(used,args))
            rounds=[[b['name'] for b in e['body']['blocks'] if b['type']=='tool_call'] for e in rows if e['kind']=='message.assistant']
            record=dict(rounds=rounds,model=model,mode=mode,length=length,repeat=repeat,stage=stage,passed=passed,tools=[t['name'] for t in tools],queries=queries,received=used,
              statuses=[e['body']['status'] for e in rows if e['kind']=='tool.result'],requests=[dict(result=b.get('result'),usage=b.get('usage'),usd=(b.get('cost') or {}).get('amount')) for b in sent])
            print(json.dumps(record),flush=True)
            if os.environ.get('DEBUG'):print(answer[:550],file=sys.stderr)
            return bool(answer)
        if length=='long':
            if not turn('context','Keep this generated CI history as background for a later comparison. Only reply READY.\n'+''.join(f'job {i}: suite-{i%37} build {i%101} elapsed {i*17%900}s outcome {["passed","skipped","failed"][i%3]}\n' for i in range(1700)),True):return
        labels=['timeout','stale','timeout','retry','timeout','stale']
        for stage in ['pair','one']:
            values=([11,17,23,33,41] if stage=='pair' else [13,21,27,35,49])
            means=[sum(values)/len(values),values[3]]
            prompt=f'Use the stats service to compute the mean and 75th percentile of CI durations in seconds {values}.'
            if stage=='pair':
                prompt+=f' Also use that service to find the most frequent failure label and its count in {json.dumps(labels)}. Report only the two durations, label and count.'
            else:prompt+=' Report only the two durations.'
            if not turn(stage,prompt,length=='short' and stage=='pair'): break

if __name__=='__main__':
    for rep in range(int(sys.argv[3])):
        for length in sys.argv[4].split(','):
            for mode in (sys.argv[5].split(',') if len(sys.argv)>5 else modes[rep:]+modes[:rep]):
                run(mode,length,rep)
