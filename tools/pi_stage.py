"""Stage an isolated release in the login user's home; never enables/stops services.

Requires system Python >=3.9 and an already installed native Pygame 2 package.
No apt operation, OS/network edit, firmware upload or migration of old user data.
"""
import argparse
import getpass
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from package_embedded import verify


def private_directory(path):
    if path.is_symlink():
        raise ValueError('refusing a symlink directory')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError('staging directories must be private and owned by the current user')


def write_new(path, body):
    with path.open('x', encoding='utf-8', newline='\n') as target:
        target.write(body)
    path.chmod(0o600)


def profile(source, release, base, framebuffer=False):
    data = dict(source)
    data.update(memory_path=str(base / 'state' / 'brain.sqlite3'),
                ai_budget_path=str(base / 'state' / 'ai-usage.sqlite3'),
                phrases_path=str(release / 'desktop-brain' / 'phrases.json'),
                behavior_phrases_path=str(release / 'config' / 'behavior_phrases.json'),
                cloud_url='', ai_provider='offline', audio_enabled=False, audio_silent=True,
                microphone_enabled=False, local_stt_model_path=None, local_recordings={},
                serial_port='', serial_baudrate=9600, eyes_firmware='0.4', eyes_simulation=False,
                eyes_start_on_boot=False)
    data['behavior'] = {**data['behavior'], 'enabled': False, 'hardware_intents_enabled': False}
    data['gaze'] = {**data.get('gaze', {}), 'enabled': False, 'simulation': True, 'hardware_authorized': False}
    data['openai'] = {**data['openai'], 'stt_enabled': False, 'tts_enabled': False, 'expressions_enabled': False}
    data['offline'] = {**data['offline'], 'monitor_enabled': False}
    data['mouth'] = {**data['mouth'], 'enabled': True, 'socket_path': str(base / 'run' / 'mouth.sock'), 'fps': 25}
    data['mouth']['backend'] = 'framebuffer' if framebuffer else 'sdl'
    if len(data['mouth']['socket_path'].encode()) > 100:
        raise ValueError('choose a shorter base path for the Unix socket')
    return data


def draft_unit(name, user, release, configuration, base, framebuffer=False):
    # Paths are generated from a checked whitespace-free installation root.
    executable = str(release / '.venv' / 'bin' / 'python')
    module = 'volpe' if name == 'core' else 'volpe.mouth_app'
    after = ('network.target volpe-embedded-mouth.service' if name == 'core'
             else 'display-manager.service systemd-user-sessions.service')
    if name == 'mouth' and framebuffer:
        after = 'systemd-user-sessions.service'
    extra = ''
    if name == 'mouth':
        extra = ('EnvironmentFile=-' + str(base / 'config' / 'mouth.env') + '\n'
                 'RestartPreventExitStatus=78\n')
    return ('[Unit]\nDescription=Volp-E Embedded staged ' + name + '\nAfter=' + after + '\n\n'
            '[Service]\nType=simple\nUser=' + user + '\nWorkingDirectory=' + str(release) + '\n'
            'Environment=PYTHONUNBUFFERED=1\nEnvironment=PYTHONDONTWRITEBYTECODE=1\n'
            'Environment=PYGAME_HIDE_SUPPORT_PROMPT=1\n' + extra +
            'ExecStart=' + executable + ' -m ' + module + ' --config ' + str(configuration) + '\n'
            'Restart=on-failure\nRestartSec=3\nTimeoutStopSec=20\nUMask=0077\n'
            'NoNewPrivileges=true\nStandardOutput=journal\nStandardError=journal\n\n'
            '[Install]\nWantedBy=' + ('multi-user.target' if name == 'core' or framebuffer else 'graphical.target') + '\n')


def draft_vision_unit(user, release, models):
    """Optional existing camera/Coral process, with no legacy Brain dependency."""
    return ('[Unit]\nDescription=Volp-E Embedded existing camera and Coral\n'
            'After=volpe-embedded-core.service\nWants=volpe-embedded-core.service\n\n'
            '[Service]\nType=simple\nUser=' + user + '\nWorkingDirectory=' + str(release) + '\n'
            'Environment=PYTHONUNBUFFERED=1\nEnvironment=PYTHONDONTWRITEBYTECODE=1\n'
            'Environment=VOLPE_BRAIN_URL=http://127.0.0.1:8766/api/vision\n'
            'Environment=VOLPE_MODELS_DIR=' + str(models) + '\n'
            'ExecStartPre=/bin/sleep 8\nExecStart=/usr/bin/python3 ' + str(release / 'vision' / 'face_tracker.py') + '\n'
            'Restart=on-failure\nRestartSec=4\nTimeoutStopSec=20\nNice=10\n'
            'NoNewPrivileges=true\nUMask=0077\nStandardOutput=journal\nStandardError=journal\n\n'
            '[Install]\nWantedBy=multi-user.target\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, default=Path.home() / 'volpe-embedded')
    parser.add_argument('--ai-dependencies', action='store_true', help='optional pure-wheel HTTP/WebSocket capability; does not enable cloud')
    parser.add_argument('--pygame-wheel', action='store_true', help='install Pygame 2.6.1 binary into this venv; never change the system package')
    parser.add_argument('--framebuffer', action='store_true', help='configure explicit legacy fbdev output, no desktop installation')
    parser.add_argument('--vision-models', type=Path, help='optional existing models directory; drafts vision only, never installs drivers/models')
    args = parser.parse_args(argv)
    if sys.platform != 'linux' or sys.version_info < (3, 9) or os.getuid() == 0:
        parser.error('run as the normal Raspberry login user, on Linux with Python >=3.9')
    release = Path(__file__).resolve().parents[1]
    manifest = verify(release)
    base = args.base.absolute()
    if any(c.isspace() for c in str(base)) or not re.fullmatch(r'[A-Za-z0-9_./-]+', str(base)):
        parser.error('use an absolute base path without whitespace or shell special characters')
    if base.resolve() != base or not base.is_relative_to(Path.home().resolve()):
        parser.error('base must be a real directory inside the current home')
    if not release.is_relative_to(base / 'releases'):
        parser.error('unpack the release under BASE/releases first; never stage over /opt/volp-e')
    try:
        os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
        import pygame
        if pygame.version.vernum[0] < 2 and not args.pygame_wheel:
            parser.error('system Pygame is older than 2; review --pygame-wheel, do not upgrade the OS')
    except ImportError:
        if not args.pygame_wheel:
            parser.error('Pygame missing: review native packages or --pygame-wheel first')
    for folder in (base, base / 'config', base / 'state', base / 'run', base / 'units'):
        private_directory(folder)
    environment = release / '.venv'
    if environment.exists() or environment.is_symlink():
        parser.error('this release already has an environment; inspect it or stage a new release, never overwrite it')
    subprocess.run([sys.executable, '-m', 'venv', '--system-site-packages', str(environment)], check=True)
    python = environment / 'bin' / 'python'
    if args.pygame_wheel:
        subprocess.run([str(python), '-m', 'pip', 'install', '--only-binary=:all:', '--disable-pip-version-check',
                        'pygame==2.6.1'], check=True)
    requirements = ['requirements-pi-core.txt']
    if args.ai_dependencies:
        requirements.append('requirements-ai.txt')
    for requirement in requirements:
        subprocess.run([str(python), '-m', 'pip', 'install', '--only-binary=:all:', '--disable-pip-version-check',
                        '-r', str(release / requirement)], check=True)
    configuration = base / 'config' / ('pi-core-' + manifest['release_id'] + '.json')
    source = json.loads((release / 'config' / 'pi-core.json').read_text(encoding='utf-8'))
    data = profile(source, release, base, args.framebuffer)
    write_new(configuration, json.dumps(data, indent=2, ensure_ascii=False) + '\n')
    units = []
    for name in ('core', 'mouth'):
        path = base / 'units' / ('volpe-embedded-' + name + '-' + manifest['release_id'] + '.service')
        write_new(path, draft_unit(name, getpass.getuser(), release, configuration, base, args.framebuffer))
        units.append(str(path))
    if args.vision_models:
        models = args.vision_models.resolve()
        if not models.is_dir() or not re.fullmatch(r'[A-Za-z0-9_./-]+', str(models)):
            parser.error('vision models must be an existing directory without special characters')
        path = base / 'units' / ('volpe-embedded-vision-' + manifest['release_id'] + '.service')
        write_new(path, draft_vision_unit(getpass.getuser(), release, models))
        units.append(str(path))
    print(json.dumps({'staged_only': True, 'release_id': manifest['release_id'],
                      'python': str(python), 'configuration': str(configuration),
                      'unit_drafts': units, 'services_started': False,
                      'microphone_enabled': False, 'hardware_enabled': False}, indent=2))


if __name__ == '__main__':
    main()
