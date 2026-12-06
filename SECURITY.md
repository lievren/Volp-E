# Security Notes

This repository should not contain private IP addresses, passwords, tokens, SSH keys, camera captures, or personal filesystem paths.

Before publishing changes, check:

```bash
git status
git diff --cached
```

Runtime captures such as `desktop-brain/latest_scene.jpg` and local model files are ignored by `.gitignore`.

The embedded Brain API binds to loopback; expose only the paired HTTPS mobile
gateway on a trusted local network. Do not forward its port from the Internet.
Keep API credentials, TLS private keys, device cookies, calibration state and
SQLite memories outside the checkout. Public CA certificates are not secrets,
but the installation-specific CA and key material are not release inputs.

`tools/project_audit.py --history --output var/source-audit.json` scans current
non-ignored files and reachable local Git blobs without printing matches. It is
a heuristic aid, not a complete credential or dependency audit. If a real
exposed credential is found, revoke it before cleanup; rewriting published Git
history needs owner approval.

The optional Realtime WebSocket transport requires patched `websockets >=17.4`
(GHSA-6m5v-9gmr-5665). Python 3.9 retains REST conversation/STT and local TTS;
do not reinstall a vulnerable version to enable cloud speech. System/Coral
dependencies require a separately tested OS migration; PyPI scans alone cannot
determine whether Debian backports have fixed an advisory. See
[the consolidation audit](docs/CONSOLIDATION_2026-12-06.md).

Historical scripts and interfaces remain for compatibility. `install.sh` and
`update.sh` refuse an installed Embedded Brain: use versioned release deployment
instead. Never enable a second framebuffer renderer or serial port owner.

The deployed Core now uses an isolated Python 3.9 environment without system
site-packages, WebSockets, pip or setuptools. Installer wheels are retained
separately with verified hashes. The system/Coral Python stack is preserved;
this isolation is not an OS security upgrade. See
[the cleanup and rollback report](docs/CLEANUP_2026-12-06.md).
