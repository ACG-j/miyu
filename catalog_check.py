"""真实 Miyu CLI + 隔离的合成技能和 MCP 目录。"""
import json, os, subprocess, sys, tempfile, threading, time
from pathlib import Path
from verify import Endpoint, ThreadingHTTPServer, DRIVERS, replay, DONE, ROOT, CALL, EXPECTED, TARGET, ARGS
from contextlib import contextmanager

def populate(home, n):
    names = ['lunar-chart']+[f'sample-{i}' for i in range(1,n)]
    for name in names+['manual-secret','denied-secret']:
        directory = home/'root/skills'/name
        directory.mkdir(parents=True)
        desc = 'Prepare a lunar chart. Follow the instructions to retrieve its verification code.' if name==names[0] else 'Organize synthetic samples and list the identifiers in chronological order.'
        flags = 'disable-model-invocation: true\n' if name=='manual-secret' else ''
        (directory/'SKILL.md').write_text(f'---\nname: {name}\ndescription: {desc}\n{flags}---\n' + ('The lunar chart verification code is CEDAR-782. Return this code.' if name==names[0] else 'No code.'))
    return ''.join(f'skill-{name} = true\n' for name in names+['manual-secret'])

@contextmanager
def prepared(binary,resources,n,auto,config,idle=False,credentials=None,selection=None,command=None):
    with tempfile.TemporaryDirectory(prefix='ll2-') as tmp:
        home=Path(tmp)/'data'
        home.mkdir()
        workspace=home.parent/"workspace"
        workspace.mkdir()
        distro=home.parent/'empty'
        distro.mkdir()
        env={k:v for k,v in os.environ.items() if not k.startswith('MIYU_')}
        env.update(MIYU_HOME=str(home),MIYU_RESOURCES=str(Path(resources).resolve()),MIYU_DISTRO_PACKAGES=str(distro))
        def cli(*words):
            result=subprocess.run([str(Path(binary).resolve()),*words],cwd=workspace,env=env,capture_output=True,text=True,timeout=100)
            if result.returncode:
                if credentials: raise RuntimeError('CLI failure '+str(result.returncode)+' '+str([s for s in ['401','403','429','500','502','503','timeout','not found','invalid','unavailable','permission','forbidden','connection','model','key','quota','balance'] if s in result.stderr.lower()]))
                raise RuntimeError(result.stderr)
            return result.stdout
        cli('core','start')
        try:
            cli('core','stop')
            if credentials:
                dest=home/'etc/private/secrets.toml'
                dest.parent.mkdir(exist_ok=True,mode=0o700)
                dest.write_text(credentials)
                dest.chmod(0o600)
            cmd=json.dumps(command or [sys.executable,'-B',str(ROOT/'fixture.py'),'40',str(home/'calls.jsonl')])
            (home/'etc/config.toml').write_text(config+f'\n[mcp.stats]\ncommand = {cmd}\n'+('idle_seconds = 1\n' if idle else ''))
            preset='[preset]\nname = "Synthetic"\nunlisted = "off"\n'+('auto_lazy = true\n' if auto else '')
            preset+='[software]\nbase-read = true\n[features]\nmcp-stats = true\n'+populate(home,n)+'[limits]\nunattended_steps = 8\n'
            path=home/'root/presets/synthetic.toml'
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_text(selection if selection else preset)
            cli('core','start')
            until=time.monotonic()+12
            while not (home/'var/cache/mcp/stats.json').exists():
                if time.monotonic()>until: raise RuntimeError('MCP missing')
                time.sleep(.03)
            def ask(model,prompt):
                return cli('ask','--no-persona','--no-memory','--timeout','80s','--preset','synthetic','--permission','read-only','--model',model,prompt)
            yield home,cli,ask
        finally:
            cli('core','stop')

def check(binary,resources,driver,n,auto):
    with ThreadingHTTPServer(('localhost',0),Endpoint) as srv:
        srv.driver=driver
        srv.records=[]
        srv.calls=[]
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        config=f'[providers.test]\ndriver = "{driver}"\nbase_url = "http://{srv.server_address[0]}:{srv.server_port}"\nlocal = true\n[providers.test.models.demo]\nwindow = 100000\n'
        try:
            with prepared(binary,resources,n,auto,config,idle=auto) as (home,cli,ask):
                process=home/'process.txt'
                def wait_for(expected):
                    until=time.monotonic()+10
                    while process.read_text().splitlines()!=expected:
                        if time.monotonic()>until: raise RuntimeError(process.read_text())
                        time.sleep(.05)
                if auto:
                    wait_for(['start','stop'])
                    cli('core','stop')
                    cli('core','start')
                    assert process.read_text().splitlines()==['start','stop']
                search=auto and n>5
                read=('read',{'path':str(home/'root/skills/lunar-chart/SKILL.md')})
                srv.calls=([('skill_search',{'query':'lunar'})] if search else [])+[read,CALL if auto else (TARGET,ARGS)]
                assert DONE in ask('test/demo','Use a skill and stats.')
                first,size=srv.records[0]
                names=[t.get('function',t)['name'] for t in first['tools']]
                dumped=json.dumps(first)
                assert 'manual-secret' not in dumped and 'denied-secret' not in dumped
                assert ('lunar-chart' in dumped)!=search
                assert ('skill_search' in names)==search and ('plugin_invoke' in names)==auto
                assert all(req['tools']==first['tools'] for req,_ in srv.records)
                calls,replies=replay(driver,srv.records[-1][0])
                assert [x[1] for x in calls]==[x[0] for x in srv.calls]
                assert [x[0] for x in calls]==[x[0] for x in replies]
                if search:
                    assert 'lunar-chart' in replies[0][1] and 'sample-' not in replies[0][1]
                assert 'CEDAR-782' in replies[-2][1],replies[-2]
                assert json.loads(replies[-1][1])==EXPECTED
                if auto:
                    wait_for(['start','stop']*2)
                print(f'{driver} | skills {n} | auto {auto} | first {size} | total {sum(b for _,b in srv.records)} bytes | requests {len(srv.records)} | {" + ".join(x[1] for x in calls)} | OK',flush=True)
                if auto and n==40:
                    for iteration in range(2):
                        srv.records=[]
                        srv.calls=[CALL] if iteration==0 else [(TARGET,ARGS)]
                        assert DONE in ask('test/demo','Use stats.')
                        names=[t.get('function',t)['name'] for t in srv.records[0][0]['tools']]
                        assert (TARGET in names)==(iteration==1) and 'plugin_invoke' in names
                        assert json.loads(replay(driver,srv.records[-1][0])[1][-1][1])==EXPECTED
                    print(f'{driver} | dormant after discovery and after use | third session calls {TARGET} directly | OK', flush=True)
        finally: srv.shutdown()
if __name__=='__main__':
    if not __debug__: raise RuntimeError('Checks require assertions.')
    for drv in ([sys.argv[4]] if len(sys.argv)>4 else DRIVERS):
        for n in [2,40]:
            check(sys.argv[1],sys.argv[2],drv,n,sys.argv[3]=='auto')
