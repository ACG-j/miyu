"""Compare the read-mode timeline on both binaries with a scripted model."""
import sys,threading,json
from catalog_check import prepared
from verify import ARGS,CALL,DONE,FREQUENCY,TARGET,Endpoint,ThreadingHTTPServer,DRIVERS,replay

def run(driver,old):
    with ThreadingHTTPServer(("localhost",0),Endpoint) as server:
        server.driver=driver
        server.records=[]
        queries=[("plugin_describe",{"name":n}) for n in (TARGET,FREQUENCY)] if old else [
            ("plugin_describe",{"names":[TARGET,FREQUENCY]})]
        server.calls=queries+[CALL]
        threading.Thread(target=server.serve_forever,daemon=True).start()
        config=f'[providers.test]\ndriver="{driver}"\nbase_url="http://{server.server_address[0]}:{server.server_port}"\nlocal=true\n[providers.test.models.demo]\nwindow=100000\n'
        try:
            with prepared(sys.argv[1],sys.argv[2],2,True,config) as (home,cli,ask):
                assert DONE in ask("test/demo","Check parameters for both tools, then summarize.")
                output=cli("session","export","--md","--for","read","--last","1","-o","-")
                titles=[line for line in output.splitlines() if line.startswith("### Tool:")]
                assert len(titles)==len(queries)+1
                calls=[json.loads(x) for x in (home/"calls.jsonl").read_text().splitlines()]
                assert [(x["name"],x["arguments"]) for x in calls]==[("summarize",ARGS)]
                assert all(x[0]["tools"]==server.records[0][0]["tools"] for x in server.records)
                called,replies=replay(driver,server.records[-1][0])
                assert [x[0] for x in called]==[x[0] for x in replies]
                if not old:
                    assert "Look up tool parameters" in titles[0] and f"{TARGET}, {FREQUENCY}" in titles[0]
                    assert "Summarize observations" in titles[-1]
                    assert [x["name"] for x in json.loads(replies[0][1])]==[TARGET,FREQUENCY]
                    assert all(set(x)=={"name","parameters"} for x in json.loads(replies[0][1]))
                print(driver,"| 40 MCP tools |",len(server.records),"model requests | CLI Markdown titles")
                print(*titles,sep="\n")
                print("MCP calls:",len(calls),"|",calls[0]["name"],calls[0]["arguments"],flush=True)
        finally:server.shutdown()
for driver in (sys.argv[4:] or DRIVERS):
    run(driver,sys.argv[3]=='old')
