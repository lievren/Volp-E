"""Exercise a private fake Brain API; never contacts the robot's real API/hardware."""
import argparse
import json
import sys
import threading
import time
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from volpe.api import CoreServer
from volpe.mouth_metrics import rss_kib


class FakeCore:
    def observe_presence(self, value):
        pass


def run(count):
    server = CoreServer(('127.0.0.1', 0), FakeCore())
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01})
    thread.start()
    url = 'http://127.0.0.1:' + str(server.server_port) + '/api/vision?face=0'
    baseline = peak = None
    started = time.monotonic()
    try:
        for index in range(count + 1000):
            with urlopen(url, timeout=5) as response:
                if not json.load(response)['ok']:
                    raise RuntimeError('invalid fake API response')
            if index == 999:
                baseline = peak = rss_kib()
            elif index >= 1000 and index % 1000 == 0:
                sample = rss_kib()
                if sample is not None:
                    peak = max(peak or sample, sample)
        final = rss_kib()
        if final is not None:
            peak = max(peak or final, final)
        legacy = getattr(server, '_threads', None)
        retained = len(legacy) if isinstance(legacy, list) else 0
        workers = len(server._workers._threads)
        growth = peak - baseline if peak is not None and baseline is not None else None
        return {'synthetic_only': True, 'real_robot_api_contacted': False,
                'actual_linux_measurement': sys.platform == 'linux', 'requests': count,
                'warmup_requests': 1000, 'elapsed_seconds': round(time.monotonic()-started, 2),
                'rss_baseline_kib': baseline, 'rss_end_kib': final, 'rss_peak_kib': peak,
                'rss_growth_kib': growth, 'retained_request_threads': retained,
                'workers': workers,
                'ok': workers <= 4 and retained <= 4 and (growth is None or growth <= 8192)}
    finally:
        server.shutdown()
        thread.join(5)
        server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--requests', type=int, default=100000)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not 1000 <= args.requests <= 500000:
        parser.error('requests must be in 1000..500000')
    result = run(args.requests)
    body = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.write_text(body, encoding='utf-8')
    print(body, end='')
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
