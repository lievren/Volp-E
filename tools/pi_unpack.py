"""Verify a transferred archive hash, then unpack regular allowlisted files into a NEW directory."""
import argparse
import hashlib
import re
import shutil
import tarfile
from pathlib import Path, PurePosixPath


def unpack(archive_path, destination, expected_sha256):
    archive_path, destination = Path(archive_path), Path(destination)
    if not re.fullmatch(r'[0-9a-fA-F]{64}', expected_sha256):
        raise ValueError('a trusted SHA-256 is required')
    digest = hashlib.sha256()
    with archive_path.open('rb') as source:
        for chunk in iter(lambda: source.read(65536), b''):
            digest.update(chunk)
    if digest.hexdigest() != expected_sha256.lower():
        raise ValueError('transferred archive checksum mismatch')
    if destination.exists() or destination.is_symlink():
        raise FileExistsError('never unpack over an existing release or installation')
    with tarfile.open(archive_path, 'r:gz') as archive:
        members = archive.getmembers()
        if len(members) > 500 or sum(item.size for item in members) > 104857600:
            raise ValueError('release exceeds staging limits')
        names = set()
        for item in members:
            path = PurePosixPath(item.name)
            if (not item.isfile() or path.is_absolute() or '..' in path.parts or '\\' in item.name
                    or item.name in names or item.size > 20971520):
                raise ValueError('unsafe archive member')
            names.add(item.name)
        if 'release-manifest.json' not in names:
            raise ValueError('release manifest missing')
        destination.mkdir(mode=0o700, parents=True)
        for item in members:
            target = destination / item.name
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with archive.extractfile(item) as source, target.open('xb') as output:
                shutil.copyfileobj(source, output, 65536)
            target.chmod(0o600)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args(argv)
    print(unpack(args.archive, args.destination, args.sha256))


if __name__ == '__main__':
    main()
