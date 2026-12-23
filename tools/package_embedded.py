"""Build/verify a reproducible allowlisted release, including unpublished working-tree code.

Never uses the legacy installer, exports secrets, or edits a Git checkout.
"""
import argparse
import gzip
import hashlib
import io
import json
import subprocess
import tarfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
EXPLICIT = ('LICENSE', 'README.md', 'config/pi-core.json', 'config/personality.json',
            'config/behavior_phrases.json', 'desktop-brain/phrases.json',
            'brain/volpe_brain.py', 'desktop-brain/volpe_desktop_brain.py', 'face/fb_face.py',
            'systemd/volpe-core.service', 'systemd/volpe-mouth.service', 'systemd/volpe-mobile.service',
            'systemd/volpe-control.socket','systemd/volpe-control@.service',
            'systemd/volpe-vision-audit-backoff.conf','vision/face_tracker.py')
PATTERNS = ('volpe/*.py', 'tests/test_*.py', 'requirements-*.txt', 'docs/*.md',
            'firmware/volpe_eyes_v05/*.ino',
            'firmware/volpe_eyes_v05/*.md',
            'firmware/volpe_eyes_v06/*.ino', 'firmware/volpe_eyes_v06/*.md',
            'firmware/volpe_eyes_v07/*.ino', 'firmware/volpe_eyes_v07/*.md',
            'firmware/volpe_eyes_v08/*.ino', 'firmware/volpe_eyes_v08/*.md',
            'firmware/volpe_eyes_v09/*.ino', 'firmware/volpe_eyes_v09/*.md',
            'firmware/volpe_eyes_v010/*.ino', 'firmware/volpe_eyes_v010/*.md',
            'firmware/volpe_eyes_v014/*.ino', 'firmware/volpe_eyes_v014/*.md',
            'firmware/volpe_eyes_v013/*.ino', 'firmware/volpe_eyes_v013/*.md',
            'firmware/volpe_eyes_v012/*.ino', 'firmware/volpe_eyes_v012/*.md',
            'firmware/volpe_eyes_v011/*.ino', 'firmware/volpe_eyes_v011/*.md',
            'face/assets/face-v2-layers/*', 'tools/pi_*.py', 'tools/package_embedded.py', 'tools/project_audit.py',
            'tools/volpe_conversation.ps1', 'tools/volpe_conversation.cmd', 'tools/volpe_hotspot_setup.cmd')


def payloads(root):
    paths = set(root / name for name in EXPLICIT)
    for pattern in PATTERNS:
        paths.update(root.glob(pattern))
    result = {}
    for path in sorted(paths):
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError('missing or unsafe release input: ' + str(path))
        name = path.relative_to(root).as_posix()
        data = path.read_bytes()
        if path.suffix in ('.py', '.md', '.json', '.txt', '.service'):
            data = data.replace(b'\r\n', b'\n')
        result[name] = data
    return result


def build(root, output):
    root = Path(root)
    files = payloads(root)
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    identity = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:20]
    try:
        head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
        dirty = bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=root, text=True).strip())
    except (OSError, subprocess.CalledProcessError):
        head, dirty = None, None
    manifest = {'format': 1, 'release_id': identity, 'git_head': head, 'working_tree_dirty': dirty,
                'files': hashes, 'legacy_files_are_test_fixtures': True}
    files['release-manifest.json'] = (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode()
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError('refusing to replace an existing bundle')
    with output.open('xb') as raw, gzip.GzipFile(filename='', fileobj=raw, mode='wb', mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w|', format=tarfile.USTAR_FORMAT) as archive:
            for name, data in sorted(files.items()):
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode, entry.mtime = len(data), 0o644, 0
                archive.addfile(entry, io.BytesIO(data))
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix(output.suffix + '.sha256').write_text(digest + '  ' + output.name + '\n', encoding='ascii')
    return {'release_id': identity, 'archive': str(output.resolve()), 'sha256': digest,
            'files': len(files), 'archive_bytes': output.stat().st_size, 'working_tree_dirty': dirty}


def verify(root):
    root = Path(root).resolve()
    manifest = json.loads((root / 'release-manifest.json').read_text(encoding='utf-8'))
    if manifest.get('format') != 1 or not isinstance(manifest.get('files'), dict):
        raise ValueError('invalid release manifest')
    for name, expected in manifest['files'].items():
        relative = PurePosixPath(name)
        if relative.is_absolute() or '..' in relative.parts or '\\' in name:
            raise ValueError('unsafe manifest path')
        path = root / name
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('unsafe release member')
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('release checksum mismatch: ' + name)
    identity = hashlib.sha256(json.dumps(manifest['files'], sort_keys=True).encode()).hexdigest()[:20]
    if identity != manifest.get('release_id'):
        raise ValueError('release identity mismatch')
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--verify', type=Path)
    args = parser.parse_args(argv)
    if bool(args.output) == bool(args.verify):
        parser.error('choose --output or --verify')
    print(json.dumps(verify(args.verify) if args.verify else build(ROOT, args.output), ensure_ascii=False))


if __name__ == '__main__':
    main()
