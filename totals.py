"""Count all provider-reported tokens, including failed calls that returned usage."""
from pathlib import Path
import json,sys
from collections import Counter

def report(path):
    data=[json.loads(x) for x in Path(path).read_text().splitlines()]
    for label in ('short','long','all','setup','incl_setup'):
        print(path,label)
        print('mode passed/tasks requests queries batch_query query_rounds tool_errors failed_requests missing_usage uncached cache_read cache_write output total_tokens estimated_USD USD_per_completed')
        for m in ('full','preset','manual','auto'):
            rows=[r for r in data if r.get('mode')==m and 'requests' in r and
                  ((label=='setup' and r['stage']=='context') or label=='incl_setup' or
                   (r['stage']!='context' and label in (r['length'],'all')))]
            if not rows:continue
            calls=[q for r in rows for q in r['requests']]
            usage=Counter()
            for q in calls:
                if q['usage']:usage.update(q['usage'])
                if q['usage'] and rows[0]['model']=='deepseek-flash':
                    u=q['usage']
                    assert u['cache_write']==0
                    assert abs((u['uncached']*.15+u['cache_read']*.003+u['output']*.60)/1e6-q['usd'])<1e-10
            totals=[usage[k] for k in ('uncached','cache_read','cache_write','output')]
            counted=[r for r in rows if label=='setup' or r['stage']!='context']
            passed=sum(r['passed'] for r in counted)
            queries=[q for r in rows for q in r['queries']]
            cost=sum(q['usd'] or 0 for q in calls)
            print(m,f'{passed}/{len(counted)}',len(calls),len(queries),sum(len(q.get('names',[]))>1 for q in queries),
                  sum('plugin_describe' in g for r in rows for g in r['rounds']),
                  sum(st!='ok' for r in rows for st in r['statuses']),sum(q['result']!='ok' for q in calls),sum(q['usage'] is None for q in calls),
                  *totals,sum(totals),f'{cost:.9f}',f'{cost/passed:.9f}' if passed else '-')
    for stage in sorted({r['stage'] for r in data if r['stage']!='context'}):
        for m in ('full','preset','manual','auto'):
            rows=[r for r in data if r['stage']==stage and r['mode']==m and 'requests' in r]
            if not rows:continue
            calls=[q for r in rows for q in r['requests']]
            print(stage,m,'tasks',len(rows),'passed',sum(r['passed'] for r in rows),'requests',len(calls),'estimated USD',round(sum(q['usd'] or 0 for q in calls),9))
for path in sys.argv[1:]:report(path)
