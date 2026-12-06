"""Observe the existing Brain/display; optionally run explicitly requested tests.

Never opens serial, starts a renderer, changes mixer gain, or stores microphone
audio. The temporary microphone test refuses a configured transcriber/cloud.
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen

BASE = 'http://127.0.0.1:8766'


def request(path, payload=None, timeout=3):
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    req = Request(BASE + path, data=data, headers={'Content-Type': 'application/json'})
    with urlopen(req, timeout=timeout) as response:
        return json.load(response)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=10)
    parser.add_argument('--microphone-seconds', type=float, default=0,
                        help='Explicit temporary LOCAL VAD test; microphone always disabled afterward')
    parser.add_argument('--chat', action='store_true', help='Speak a fixed local diagnostic sentence once')
    args = parser.parse_args(argv)
    if not 1 <= args.seconds <= 120 or not 0 <= args.microphone_seconds <= 90:
        parser.error('observation 1..120s, temporary microphone 0..90s')
    health = request('/health')
    if args.microphone_seconds:
        if health['listening']['microphone_enabled']:
            parser.error('microphone already active; refusing to alter its lifecycle')
        if health['stt'] != 'not_configured' or health['cloud_configured']:
            parser.error('local VAD-only test requires no transcriber and no cloud provider')
    result = {'hardware_gaze_requested': False, 'microphone_test': bool(args.microphone_seconds),
              'rendered_states': [], 'max_opening': 0, 'speech_observed': False,
              'samples': 0, 'audio': None, 'microphone_disabled_after': None}
    microphone_requested = False
    future = None
    started = time.monotonic()
    duration = max(args.seconds, args.microphone_seconds)
    with ThreadPoolExecutor(max_workers=1) as worker:
        try:
            if args.microphone_seconds:
                # Set before POST: a timeout can leave capture started remotely.
                microphone_requested = True
                request('/audio/microphone', {'enabled': True})
            while time.monotonic() - started < duration or (future is not None and not future.done()):
                elapsed = time.monotonic() - started
                if args.chat and future is None and elapsed >= min(3, duration / 3):
                    future = worker.submit(request, '/chat', {'text': 'Bonjour', 'speak': True}, 35)
                if microphone_requested and elapsed >= args.microphone_seconds:
                    request('/audio/microphone', {'enabled': False})
                    microphone_requested = False
                mouth = request('/mouth/state')
                audio = request('/audio/state')
                rendered = mouth.get('renderer')
                if mouth.get('renderer_fresh') and rendered:
                    state = rendered['state']
                    if not result['rendered_states'] or result['rendered_states'][-1] != state:
                        result['rendered_states'].append(state)
                    result['rendered_states'] = result['rendered_states'][-64:]
                    result['max_opening'] = max(result['max_opening'], rendered['opening'])
                result['speech_observed'] |= audio.get('speech_active') is True
                result['samples'] += 1
                time.sleep(.1)
            if future is not None:
                response = future.result()
                result['audio'] = response.get('audio')
                result['answer_source'] = response.get('source')
            # Capture short phases acknowledged between diagnostic polls.
            result['recent_rendered_states'] = request('/mouth/state').get('recent_rendered_states', [])
        finally:
            if microphone_requested:
                request('/audio/microphone', {'enabled': False})
            if args.microphone_seconds:
                result['microphone_disabled_after'] = not request('/audio/state')['microphone_enabled']
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
