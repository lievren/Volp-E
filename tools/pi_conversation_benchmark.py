"""Offline benchmark of real Brain/context code; fake AI and temporary memory only.

Never accesses production memory, microphone, serial, speaker or cloud API.
Use --report-url only to read existing authenticated-free loopback metrics;
it cannot start a conversation. Live traces require an operator-started session.
"""
import argparse,json,math,statistics,tempfile,time
from dataclasses import replace
from pathlib import Path
from urllib.request import urlopen

def summary(values):
    values=sorted(values);n=len(values)
    return {'count':n,'median_ms':statistics.median(values) if n else None,
            'p95_ms':values[math.ceil(n*.95)-1] if n else None}

def benchmark(samples=100,items=20,root=None):
    from volpe.config import load_config
    from volpe.core import BrainCore
    root=Path(root) if root is not None else Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='volpe-benchmark-') as folder:
        cfg=replace(load_config(root/'config/pi-core.json'),memory_path=Path(folder)/'memory.sqlite3',
                    ai_provider='fake',audio_enabled=False,eyes_simulation=True,microphone_enabled=False)
        core=BrainCore.from_config(cfg)
        try:
            for i in range(items):core.memory.set_preference('fixture-'+str(i),'Preference de test '+str(i)+' : '+'x'*180)
            context,reference,turns=[],[],[]
            def original_context():
                result=[]
                for entry in core.memory.list(limit=core.memory.settings.context_items):
                    item={'text':entry.text,'kind':entry.kind,'subject':entry.subject,'key':entry.key}
                    if len(json.dumps(result+[item],ensure_ascii=False))<=core.memory.settings.context_characters:result.append(item)
                return result
            assert original_context()==core.memory.context()
            for i in range(samples):
                operations=[(original_context,reference),(core.memory.context,context)]
                for operation,values in operations[::(-1 if i%2 else 1)]:
                    start=time.perf_counter();operation();values.append((time.perf_counter()-start)*1000)
                start=time.perf_counter();core.chat('Explique cette idee simplement.');turns.append((time.perf_counter()-start)*1000)
            assert core.eyes._serial is None and not core.audio.listening_status()['microphone_enabled']
            return {'mode':'offline_fake','samples':samples,'fixture_memory_items':items,'context':summary(context),
                    'reference_context_same_process':summary(reference),'turn':summary(turns),'performance':core.performance.snapshot() if hasattr(core,'performance') else None,
                    'physical_or_cloud_tests':False}
        finally:core.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--samples',type=int,default=100)
    p.add_argument('--items',type=int,default=20);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--root',type=Path,help='source release containing config/pi-core.json')
    p.add_argument('--report-url',choices=('http://127.0.0.1:8766/performance/state',))
    args=p.parse_args()
    if not 1<=args.samples<=500 or not 0<=args.items<=50:p.error('bounded sample/fixture sizes required')
    if args.report_url:
        with urlopen(args.report_url,timeout=8) as r:result=json.load(r)
    else:result=benchmark(args.samples,args.items,args.root)
    with args.output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2)
    print(json.dumps({'saved':str(args.output),'mode':result.get('mode','read_only_live_metrics')}))

if __name__=='__main__':main()
