"""Measure selected real Linux processes and system memory, without logging their arguments."""
import argparse
import json
import os
import time
from pathlib import Path


def memory():
    result = {}
    for line in Path('/proc/meminfo').read_text().splitlines():
        key, _, value = line.partition(':')
        if key in ('MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree'):
            result[key] = int(value.split()[0])
    return result


def process(pid):
    try:
        root = Path('/proc') / str(pid)
        # Split after comm, whose parentheses/spaces otherwise shift the fields.
        fields = root.joinpath('stat').read_text().rsplit(')', 1)[1].split()
        ticks = int(fields[11]) + int(fields[12])
        status = root.joinpath('status').read_text().splitlines()
        values = dict(line.split(':', 1) for line in status if ':' in line)
        return {'ticks': ticks, 'rss_kib': int(values.get('VmRSS', '0 kB').split()[0]),
                'threads': int(values.get('Threads', '0'))}
    except (OSError, ValueError, IndexError):
        return None


def measure(pids, duration, interval):
    clock_ticks = os.sysconf('SC_CLK_TCK')
    started = last = time.monotonic()
    previous, aggregates = {}, {}
    available_min = None
    samples = 0
    while True:
        now = time.monotonic()
        system = memory()
        available = system.get('MemAvailable', 0)
        available_min = available if available_min is None else min(available_min, available)
        for pid in pids:
            current = process(pid)
            record = aggregates.setdefault(str(pid), {'rss_peak_kib': 0, 'cpu_peak_percent_one_core': 0,
                                                      'threads_peak': 0, 'missing_samples': 0})
            if current is None:
                record['missing_samples'] += 1
                previous.pop(pid, None)
                continue
            record['rss_peak_kib'] = max(record['rss_peak_kib'], current['rss_kib'])
            record['rss_end_kib'] = current['rss_kib']
            record.setdefault('rss_start_kib', current['rss_kib'])
            record['threads_peak'] = max(record['threads_peak'], current['threads'])
            if pid in previous:
                cpu = max(0, 100 * (current['ticks'] - previous[pid]) / clock_ticks / max(.00001, now - last))
                record['cpu_peak_percent_one_core'] = round(max(record['cpu_peak_percent_one_core'], cpu), 2)
            previous[pid] = current['ticks']
        samples += 1
        last = now
        if now - started >= duration:
            return {'actual_linux_measurement': True, 'duration_seconds': round(now - started, 2),
                    'samples': samples, 'system_memory_end_kib': system,
                    'system_available_min_kib': available_min, 'processes': aggregates}
        time.sleep(min(interval, duration - (now - started)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pids', nargs='+', required=True, type=int)
    parser.add_argument('--duration', type=float, default=300)
    parser.add_argument('--interval', type=float, default=2)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if (not Path('/proc/self/stat').exists() or not 1 <= args.duration <= 86400
            or not .2 <= args.interval <= 60 or any(pid < 1 for pid in args.pids)):
        parser.error('Linux required; duration 1..86400, interval .2..60, positive PIDs')
    body = json.dumps(measure(args.pids, args.duration, args.interval), indent=2) + '\n'
    if args.output:
        args.output.write_text(body, encoding='utf-8')
    else:
        print(body, end='')


if __name__ == '__main__':
    main()
