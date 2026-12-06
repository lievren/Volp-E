"""Read-only source/history audit. Reports locations and hashes, NEVER matches.

Not a proof that no secret exists: heuristic findings need owner review.
Ignored runtime data, user memories, credentials and captures aren't opened.
"""
import argparse
import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    'private_key': re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    'provider_token': re.compile(rb'\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})'),
    'credential_literal': re.compile(rb'''(?i)\b(?:password|passwd|api_key|access_token)\s*[=:]\s*["']([^\r\n"']{8,})["']'''),
}


def inspect_bytes(data):
    result = []
    for kind, pattern in PATTERNS.items():
        for match in pattern.finditer(data):
            # References/examples are candidates, never automatically secrets.
            result.append({'kind': kind, 'line': data.count(b'\n', 0, match.start())+1,
                           'fingerprint': hashlib.sha256(match.group()).hexdigest()[:16]})
    return result


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def audit(history=False):
    paths = sorted(set(git('ls-files', '--cached', '--others', '--exclude-standard', '-z').decode().split('\0'))-{''})
    findings, unused, syntax = [], [], []
    sources = 0
    for name in paths:
        path = ROOT/name
        if not path.is_file() or path.is_symlink():
            continue
        data = path.read_bytes()
        findings.extend(dict(path=name, **item) for item in inspect_bytes(data))
        if path.suffix != '.py':
            continue
        sources += 1
        try:
            tree = ast.parse(data, filename=name)
        except SyntaxError as error:
            syntax.append({'path': name, 'line': error.lineno})
            continue
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    local = alias.asname or alias.name.split('.')[0]
                    if local not in names and local not in {'*', 'annotations'}:
                        unused.append({'path': name, 'line': node.lineno, 'name': local})
    history_findings = []
    blobs = 0
    if history:
        objects = git('rev-list', '--objects', '--all').splitlines()
        # cat-file --batch avoids one subprocess per historical blob.
        ids = [row.split(b' ', 1)[0] for row in objects]
        batch = subprocess.run(['git', 'cat-file', '--batch'], cwd=ROOT,
                               input=b'\n'.join(ids)+b'\n', stdout=subprocess.PIPE, check=True).stdout
        cursor = 0
        for row in objects:
            end = batch.index(b'\n', cursor)
            header = batch[cursor:end].split()
            size = int(header[2]);data = batch[end+1:end+1+size];cursor = end+size+2
            if header[1] != b'blob':
                continue
            blobs += 1
            path = row.split(b' ', 1)[1].decode(errors='replace') if b' ' in row else '(unknown)'
            history_findings.extend(dict(path=path, blob=header[0].decode(), **item) for item in inspect_bytes(data))
    return {'files': len(paths), 'python_sources': sources, 'syntax_errors': syntax,
            'working_tree_candidates': findings, 'unused_import_candidates': unused,
            'history_blobs': blobs, 'history_candidates': history_findings,
            'limitations': 'Heuristics; reachable local refs only, not deleted remote refs, GitHub logs or third-party dependencies.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--history', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.history)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps({k: len(v) if isinstance(v, list) else v for k, v in result.items()}))
