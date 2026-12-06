"""Read-only Raspberry inventory: no sudo, serial opening, network edits or imports of models."""
import argparse
import glob
import importlib.util
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
from pathlib import Path


def read(path, limit=16384):
    try:
        with open(path, 'rb') as source:
            return source.read(limit).decode('utf-8', errors='replace').strip('\0\n ')
    except OSError:
        return None


def command(args):
    if not shutil.which(args[0]):
        return {'available': False}
    try:
        result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=10, text=True)
        return {'available': True, 'returncode': result.returncode,
                'stdout': result.stdout[:32768], 'stderr': result.stderr[:2048]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {'available': True, 'error': type(exc).__name__}


def inventory():
    memory = {}
    for line in (read('/proc/meminfo') or '').splitlines():
        name, _, value = line.partition(':')
        if name in ('MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree'):
            memory[name] = value.strip()
    usb = []
    for device in sorted(glob.glob('/sys/bus/usb/devices/*')):
        vendor = read(device + '/idVendor')
        if vendor:
            usb.append({'vendor': vendor, 'product_id': read(device + '/idProduct'),
                        'product': read(device + '/product'), 'manufacturer': read(device + '/manufacturer')})
    displays = []
    for path in sorted(glob.glob('/sys/class/drm/*/status')):
        if 'HDMI' in path:
            displays.append({'connector': Path(path).parent.name, 'status': read(path),
                             'modes': read(str(Path(path).parent / 'modes'))})
    services = command(['systemctl', 'list-unit-files', '--no-pager', '--no-legend', 'volpe*', 'volp-e*'])
    details = []
    for line in services.get('stdout', '').splitlines():
        name = line.split()[0]
        if name.endswith('.service'):
            details.append(command(['systemctl', 'show', name, '--no-pager',
                '--property=Id,User,Group,ActiveState,SubState,UnitFileState,FragmentPath,WorkingDirectory,EnvironmentFiles']))
    return {
        'read_only': True, 'platform': platform.platform(), 'machine': platform.machine(),
        'os_release': read('/etc/os-release'), 'hardware_model': read('/proc/device-tree/model'),
        'python': sys.version, 'python_executable': sys.executable, 'python_supported': sys.version_info >= (3, 9),
        'python_bits': struct.calcsize('P') * 8,
        'user': command(['id']), 'memory': memory, 'disk': command(['df', '-Pk', '/', str(Path.home())]),
        'architecture': command(['dpkg', '--print-architecture']),
        'optional_modules': {name: importlib.util.find_spec(name) is not None
                             for name in ('pygame', 'serial', 'httpx', 'websockets', 'webrtcvad', 'vosk', 'pycoral')},
        'usb': usb, 'lsusb': command(['lsusb']),
        'coral_usb_seen': any((item['vendor'], item['product_id']) in (('1a6e', '089a'), ('18d1', '9302')) for item in usb),
        'serial_by_id': [{'path': path, 'target': os.path.realpath(path)} for path in sorted(glob.glob('/dev/serial/by-id/*'))],
        'hdmi': displays, 'framebuffer': {'size': read('/sys/class/graphics/fb0/virtual_size'),
                                        'bpp': read('/sys/class/graphics/fb0/bits_per_pixel')},
        'sessions': command(['loginctl', 'list-sessions', '--no-pager', '--no-legend']),
        'display_environment': {key: os.environ.get(key) for key in ('DISPLAY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'XDG_SESSION_TYPE')},
        'units': services, 'unit_details': details,
        'native_packages': command(['dpkg-query', '--show', '--showformat=${Package}\t${Version}\n',
                                   'python3', 'python3-venv', 'python3-pygame', 'python3-serial',
                                   'python3-webrtcvad', 'python3-pycoral', 'libedgetpu1-std', 'libedgetpu1-max']),
        'running_units': command(['systemctl', 'list-units', '--all', '--no-pager', '--no-legend', 'volpe*', 'volp-e*']),
        'temperature': command(['vcgencmd', 'measure_temp']),
        'throttling': command(['vcgencmd', 'get_throttled']),
        'ports': command(['ss', '-ltn', '( sport = :8765 or sport = :8766 )']),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='optional explicit report file; otherwise stdout only')
    args = parser.parse_args()
    body = json.dumps(inventory(), indent=2, ensure_ascii=False) + '\n'
    if args.output:
        args.output.write_text(body, encoding='utf-8')
    else:
        print(body, end='')


if __name__ == '__main__':
    main()
