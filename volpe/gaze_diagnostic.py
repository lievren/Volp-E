"""Safe gaze simulator/replay and read-only live diagnostic. Never opens USB."""
import argparse
import json
import math
import time
from collections import deque
from pathlib import Path
from urllib.request import Request, urlopen
from .gaze_runtime import GazeRuntime
from .gaze_settings import GazeSettings
from .mouth_metrics import rss_kib


class NoHardware:
    firmware_version = '0.4'
    def send_tracking_intent(self, *args):
        raise AssertionError('simulation attempted hardware access')


def person(x, name='A', *, y=.5, width=.14, score=.9):
    x = max(width/2, min(1-width/2, x))
    return {'x': x, 'y': y, 'bbox': [x-width/2, y-.2, x+width/2, y+.2],
            'score': score, 'track_id': name, 'kind': 'person'}


def scene(now, scenario):
    if scenario == 'loss' and 3 < now % 12 < 7:
        return []
    x = .5 + .38*math.sin(now*.45)
    if scenario == 'outliers' and int(now*6.25) % 17 == 0:
        x = .95
    values = [person(x,y=.5+.25*math.sin(now*.7) if scenario=='vertical' else .5)]
    if scenario == 'multiple':
        values.append(person(.25 + .12*math.sin(now*.3), 'B', width=.40, score=.95))
    return values


def write_html(path, records):
    data = json.dumps(records, separators=(',', ':')).replace('<', '\\u003c')
    html = '''<!doctype html><meta charset="utf-8"><title>Volp-E — simulation du regard</title>
<style>body{background:#111;color:#cde;font:16px sans-serif;max-width:850px;margin:30px auto}canvas{background:#000;width:100%}input{width:80%}button{padding:8px}pre{white-space:pre-wrap}</style>
<h1>Simulation GazeTracker</h1><p>Aucune commande envoyée à l’Arduino. Les boîtes sont des métadonnées ; aucun visage n’est enregistré.</p>
<canvas width="800" height="400"></canvas><p><button id="play">Pause</button> <input id="at" type="range" min="0" value="0"></p><pre></pre>
<script>const frames=DATA;let i=0,playing=true;const c=document.querySelector('canvas'),ctx=c.getContext('2d'),s=document.querySelector('input');s.max=Math.max(0,frames.length-1);
function draw(){const f=frames[i];if(!f)return;ctx.clearRect(0,0,800,400);for(const d of f.detections){const b=d.bbox;ctx.strokeStyle='#657';ctx.strokeRect(b[0]*800,b[1]*300,(b[2]-b[0])*800,(b[3]-b[1])*300)}if(f.target){const b=f.target.bbox;ctx.strokeStyle='#12eed8';ctx.lineWidth=3;ctx.strokeRect(b[0]*800,b[1]*300,(b[2]-b[0])*800,(b[3]-b[1])*300)}ctx.fillStyle='#12eed8';ctx.beginPath();ctx.arc(f.position*800,350,9,0,Math.PI*2);ctx.fill();document.querySelector('pre').textContent=JSON.stringify({secondes:f.at,mode:f.mode,phase:f.phase,cible_temporaire:f.target?.track_id,x:f.position,y:f.position_y,estimation_verticale_us:f.vertical_estimated_us,estimation_us:f.estimated_us,intention:f.command},null,2);s.value=i}
document.querySelector('button').onclick=()=>{playing=!playing;document.querySelector('button').textContent=playing?'Pause':'Lecture'};s.oninput=()=>{i=Number(s.value);draw()};setInterval(()=>{if(playing&&frames.length){i=(i+1)%frames.length;draw()}},200);draw();</script>'''
    path.write_text(html.replace('DATA', data), encoding='utf-8')


def replay(path):
    if path.stat().st_size > 10*1024*1024:
        raise ValueError('replay limited to 10 MiB')
    with path.open(encoding='utf-8') as source:
        origin = None
        for line in source:
            if len(line) > 16384:
                raise ValueError('oversized replay line')
            data = json.loads(line)
            at = data['captured_at']
            if type(at) not in (int, float) or not math.isfinite(at):
                raise ValueError('invalid replay time')
            if origin is None:
                origin = at
            data['captured_at'] = at-origin
            yield data


def simulate(seconds=15, scenario='single', *, steps=None, input_path=None, html=None, quiet=False,vertical=False):
    now = [0.0]
    settings = GazeSettings(enabled=True,vertical_enabled=vertical)
    engine = GazeRuntime(NoHardware(), settings, clock=lambda: now[0], resource_guard=lambda _: True)
    count = steps if steps is not None else round(seconds/.05)
    next_frame = next_display = 0.0
    seq = sent = max_rate = 0
    times = deque()
    records = []
    input_frames = iter(replay(input_path)) if input_path else None
    next_input = next(input_frames, None) if input_frames is not None else None
    started, cpu = time.perf_counter(), time.process_time()
    initial_rss = rss_kib()
    for index in range(count):
        t = now[0] = index*.05
        if input_frames is not None:
            while next_input is not None and next_input['captured_at'] <= t:
                engine.observe(next_input)
                next_input = next(input_frames, None)
        elif t >= next_frame:
            seq += 1
            engine.observe({'version': 1, 'stream_id': 'simulation', 'seq': seq,
                            'captured_at': t, 'detections': scene(t, scenario),
                            'metrics': {'source': 'simulation'}})
            next_frame += .16
        if scenario == 'priorities':
            engine.set_interaction(4 <= t < 7)
            if index == 160:
                engine.note_command('STOP')
            if index == 200:
                engine.note_command('START')
        engine.tick()
        if engine._sent != sent:
            sent = engine._sent
            while times and times[0] <= t-1:
                times.popleft()
            times.append(t)
            max_rate = max(max_rate, len(times))
        if t >= next_display and not steps:
            s = engine.snapshot()
            row = {k: s[k] for k in ('mode', 'phase', 'target', 'position', 'estimated_us', 'detections','position_y','vertical_estimated_us')}
            row.update(at=round(t, 2), command=s['recent_commands'][-1]['command'] if s['recent_commands'] else None)
            if html:
                records.append(row)
            if not quiet:
                graph = ['.']*32
                graph[round(row['position']*31)] = 'O'
                print(f"{t:6.2f} {row['mode']:11s} {''.join(graph)} x={row['position']:.3f} estimate={row['estimated_us']}us {row['command']}")
            next_display += .2
    elapsed = max(.000001, time.perf_counter()-started)
    if html:
        write_html(html, records)
    return {'simulation': True, 'hardware_access': False, 'steps': count,
            'virtual_seconds': round(count*.05, 2), 'wall_seconds': round(elapsed, 6),
            'cpu_percent_one_core': round((time.process_time()-cpu)/elapsed*100, 2) if elapsed >= .25 else None,
            'rss_start_kib': initial_rss, 'rss_end_kib': rss_kib(), 'planned_commands': sent,
            'max_commands_in_one_second': max_rate, 'retained_commands': len(engine._recent),
            'final': {k: engine.snapshot()[k] for k in ('mode', 'phase', 'position', 'target')}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', choices=('single', 'multiple', 'loss', 'outliers', 'priorities','vertical'), default='single')
    parser.add_argument('--vertical',action='store_true',help='simulate approved two-axis intentions, never hardware')
    parser.add_argument('--seconds', type=float, default=15)
    parser.add_argument('--benchmark', type=int, help='accelerated 20 Hz steps, no history/console frames')
    parser.add_argument('--input', type=Path, help='explicit metadata-only JSONL replay')
    parser.add_argument('--html', type=Path, help='optional desktop HTML visualization, at most 60 seconds')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--quiet', action='store_true')
    parser.add_argument('--live', action='store_true', help='read-only existing Brain /gaze/state')
    parser.add_argument('--enable-shadow', action='store_true', help='enable only simulated gaze through existing Brain API')
    parser.add_argument('--disable', action='store_true')
    args = parser.parse_args(argv)
    if not math.isfinite(args.seconds) or not .1 <= args.seconds <= 3600:
        parser.error('seconds must be in .1..3600')
    if args.benchmark is not None and not 100 <= args.benchmark <= 1000000:
        parser.error('benchmark steps must be in 100..1000000')
    if args.html and (args.seconds > 60 or args.benchmark):
        parser.error('HTML is limited to 60 simulated seconds')
    if args.enable_shadow or args.disable:
        request = Request('http://127.0.0.1:8766/gaze/control',
            data=json.dumps({'enabled': False} if args.disable else {'enabled': True, 'simulation': True}).encode(),
            headers={'Content-Type': 'application/json'})
        with urlopen(request, timeout=3) as response:
            print(response.read(20000).decode())
        return 0
    if args.live:
        end = time.monotonic()+args.seconds
        while time.monotonic() < end:
            with urlopen('http://127.0.0.1:8766/gaze/state', timeout=3) as response:
                print(response.read(20000).decode())
            time.sleep(.5)
        return 0
    result = simulate(args.seconds, args.scenario, steps=args.benchmark,
                      input_path=args.input, html=args.html, quiet=args.quiet,vertical=args.vertical or args.scenario=='vertical')
    if args.report:
        args.report.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
