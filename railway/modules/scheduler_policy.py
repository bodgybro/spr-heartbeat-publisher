"""Validated schedule reference and private-runtime audit.

The existing scheduler, recovery and retry state machines remain authoritative.
This does not start jobs, read credentials, print private source or modify it.
"""
import ast, json, re, sys
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

HERE=Path(__file__).resolve().parent
def load(path=HERE/'scheduler-policy.json'):
    def unique(pairs):
        out={}
        for k,v in pairs:
            if k in out:raise ValueError('Duplicate configuration key')
            out[k]=v
        return out
    d=json.loads(Path(path).read_text(),object_pairs_hook=unique)
    if type(d) is not dict or set(d)!={'schema','timezone','spr_roster_times','roc_scheduled_time','platform_refresh'} or type(d['schema']) is not int or d['schema']!=1 or d['timezone']!='Australia/Sydney':
        raise ValueError('Invalid scheduler policy')
    times=d['spr_roster_times']
    def clock(t):
        return isinstance(t,str) and re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',t)
    if not isinstance(times,list) or not 1<=len(times)<=24 or not all(map(clock,times)) or sorted(set(times))!=times or d['roc_scheduled_time'] not in times:
        raise ValueError('Invalid or unordered update slots')
    p=d['platform_refresh']
    if type(p) is not dict or set(p)!={'owner','window_start','window_end_inclusive','max_attempts'} or p['owner']!='website-platform-cron' or not clock(p['window_start']) or not clock(p['window_end_inclusive']) or p['window_start']>p['window_end_inclusive'] or type(p['max_attempts']) is not int or not 1<=p['max_attempts']<=24:
        raise ValueError('Invalid platform refresh reference')
    return d

def slots(d):
    return [tuple(map(int,t.split(':'))) for t in d['spr_roster_times']]

def slot_key(d,instant):
    if not isinstance(instant,datetime) or instant.tzinfo is None or instant.utcoffset() is None:raise ValueError('Timezone-aware instant required')
    local=instant.astimezone(ZoneInfo(d['timezone']))
    clock=local.strftime('%H:%M')
    if clock not in d['spr_roster_times']:return None
    return {'slot':local.strftime('%Y-%m-%d %H:%M'),'roc':clock==d['roc_scheduled_time']}

def audit_source(source,d):
    """Strictly check identifiable literal policy without executing private code.
    Refuse ambiguous or computed scheduling rather than infer from stale text.
    Other behavior (recovery, login, locks) requires separate runtime tests.
    """
    tree=ast.parse(source)
    assigned=[]
    for n in tree.body:
        if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='AUTO_RUN_TIMES' for t in n.targets):assigned.append(n.value)
        elif isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name) and n.target.id=='AUTO_RUN_TIMES':assigned.append(n.value)
    if len(assigned)!=1:raise ValueError('Schedule assignment absent or ambiguous')
    try:actual=ast.literal_eval(assigned[0])
    except (ValueError,TypeError):raise ValueError('Schedule assignment is not a verifiable literal') from None
    if actual!=slots(d):raise ValueError('Private update slots differ from maintained configuration')
    def unique(name):
        f=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name]
        if len(f)!=1:raise ValueError('Missing or ambiguous scheduler function: '+name)
        return f[0]
    scheduler=unique('auto_update_scheduler')
    status=unique('publish_updater_status')
    if not any(isinstance(n,ast.Name) and n.id=='AUTO_RUN_TIMES' and isinstance(n.ctx,ast.Load) for n in ast.walk(scheduler)):
        raise ValueError('Scheduled worker does not reference declared slots')
    lists=[n for n in ast.walk(status) if isinstance(n,ast.List) and all(isinstance(x,ast.Constant) and isinstance(x.value,str) for x in n.elts)]
    if not any(ast.literal_eval(n)==d['spr_roster_times'] for n in lists):raise ValueError('Status slot list does not match scheduled slots')
    rh,rm=map(int,d['roc_scheduled_time'].split(':'))
    expected=ast.dump(ast.parse(f'h=={rh} and m=={rm}',mode='eval').body,include_attributes=False)
    preds=[kw.value for n in ast.walk(scheduler) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='start_background_update' for kw in n.keywords if kw.arg=='roc_noon']
    if len(preds)!=1 or ast.dump(preds[0],include_attributes=False)!=expected:raise ValueError('ROC scheduled trigger does not match maintained policy')
    return {'timezone':d['timezone'],'spr_roster_times':d['spr_roster_times'],'roc_scheduled_time':d['roc_scheduled_time'],'private_schedule_literals_match':True,'runtime_execution_verified':False,'live_write':False}

def audit_private(root):
    import modularize as legacy
    root=Path(root)
    if not root.is_absolute() or root.is_symlink() or not (root/'READY').is_file():raise ValueError('Verified v1 release required')
    m=legacy.verify(root)
    files={name:(root/name).read_text().splitlines(keepends=True) for name in m['files'] if name.endswith('.py')}
    source=''.join(''.join(files[e['module']][e['start']:e['end']]) for e in m['sequence'])
    return audit_source(source,load())

if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit('Usage: scheduler_policy.py /absolute/private/v1')
    try:print(json.dumps(audit_private(sys.argv[1]),indent=2))
    except Exception as e:
        # Do not expose private source, raw exception strings or file contents.
        print('SCHEDULER_PRIVATE_AUDIT_BLOCKED '+type(e).__name__,file=sys.stderr)
        raise SystemExit(1)
