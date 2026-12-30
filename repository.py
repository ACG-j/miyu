"""Read-only public project review, using the official filesystem MCP server."""
import sys,os,json,re
from pathlib import Path
from live import config,credentials,model,modes,prepared

server=str(Path(sys.argv[3]).resolve())
root=Path(sys.argv[4]).resolve()
all_names="read_file read_text_file read_media_file read_multiple_files list_directory list_directory_with_sizes directory_tree search_files get_file_info list_allowed_directories".split()
def selection(mode):
    s='[preset]\nname = "Review"\nunlisted = "off"\n'
    if mode=='auto': s+='auto_lazy = true\n'
    s+='[features]\nmcp-stats = true\n[limits]\nunattended_steps = 10\n'
    if mode=='preset':
        s+='[tools]\n'+''.join(f'mcp__stats__{k} = false\n' for k in all_names if k not in ['read_text_file','read_multiple_files','list_directory'])
    if mode=='manual':
        s+='[lazy_tools]\n'+''.join(f'mcp__stats__{k} = {str(k!="read_text_file").lower()}\n' for k in all_names)
    return s

tasks=[
    ("toolchain","Check rust-toolchain.toml and Cargo.toml for the exact Rust channel, workspace rust-version, edition and workspace package version. Return only the four values.",["1.97.0","1.97","2024","2026.12.10"]),
    ("presets","Which preset files are shipped in resources/presets? List all .toml filenames only.",["dev.toml","full.toml","minimal.toml","none.toml"]),
    ("heads","Read heads.toml. Return only the first eight characters of each of the tui, webui and applet revisions, in that order.",["4da6a966","9fbdbaf3","34f3cc28"]),
    ("guides","Compare the top-level Markdown basenames (ignore subdirectories) in docs/zh/guide and docs/en/guide. Return each count and the names missing from the other directory. Use NONE if there are no missing names.",["27","none"]),
]
def review(mode,length,rep):
    with prepared(sys.argv[1],sys.argv[2],2,False,config,False,credentials,selection(mode),[server,'--read-only',str(root)]) as (home,cli,ask):
        def events():
            return [json.loads(line) for p in (home/'root/sessions').glob('*/*.jsonl') for line in p.read_text().splitlines()]
        prompts=tasks.copy()
        if length=='long':
            # Public Miyu manual from the same Git revision.
            background='\n'.join((root/'docs/en/guide'/x).read_text() for x in ['cli.md','config-keys.md','addons.md'])
            prompts.insert(0,('context','Keep these public project manuals as background for later release checks. Only reply READY.\n'+background,['ready']))
        for idx,(stage,question,expected) in enumerate(prompts):
            before=len(events())
            prompt=question if stage=='context' else f'Use the filesystem MCP service to verify against the release snapshot at {root}. '+question
            try:answer=ask('synthetic/'+model,prompt) if idx==0 else cli('ask','-c','--timeout','80s',prompt)
            except RuntimeError as ex:
                print(json.dumps(dict(error=str(ex),mode=mode,length=length,stage=stage)),flush=True)
                answer=''
            rows=events()[before:]
            sent=[e['body'] for e in rows if e['kind']=='model.called']
            rounds=[[b for b in e['body']['blocks'] if b['type']=='tool_call'] for e in rows if e['kind']=='message.assistant']
            tools=[t for group in rounds for t in group]
            queries=[json.loads(t['args']) for t in tools if t['name']=='plugin_describe']
            used=[json.loads(t['args']).get('name') if t['name']=='plugin_invoke' else t['name'] for t in tools if t['name']!='plugin_describe']
            statuses=[e['body']['status'] for e in rows if e['kind']=='tool.result']
            ok=all(x in answer.lower() for x in expected)
            if stage=='toolchain':ok=ok and len(re.findall('1[.]97',answer))>=2
            if stage=='presets':ok=ok and sorted(re.findall(r'[a-z_-]+[.]toml',answer))==sorted(expected)
            if stage=='heads':ok=ok and [answer.find(x) for x in expected]==sorted(answer.find(x) for x in expected)
            if stage!='context':
                successful={e['body']['call_id'] for e in rows if e['kind']=='tool.result' and e['body']['status']=='ok'}
                ok=ok and any(t['call_id'] in successful and t['name']!='plugin_describe' for t in tools)
            if stage=='guides':ok=ok and '28' not in answer
            record=dict(policy_changes=sum(e['kind']=='session.policy_changed' for e in rows),rounds=[[t['name'] for t in group] for group in rounds],model=model,mode=mode,length=length,repeat=rep,stage=stage,passed=ok,tools=[t['name'] for t in tools],queries=queries,targets=used,statuses=statuses,
                requests=[dict(result=b.get('result'),usage=b.get('usage'),usd=(b.get('cost') or {}).get('amount')) for b in sent])
            print(json.dumps(record),flush=True)
            if os.environ.get('DEBUG'):print(stage,answer[:520],file=sys.stderr,flush=True)
            if not answer:break
for rep in range(int(sys.argv[5])):
    for length in sys.argv[6].split(','):
        for mode in (sys.argv[7].split(',') if len(sys.argv)>7 else modes[rep:]+modes[:rep]):
            review(mode,length,rep)
