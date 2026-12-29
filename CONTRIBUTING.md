# Contributing

Thanks for helping. These scripts run on machines that are hard to get to, often in someone else's house, so changes need care.

## Ground rules

- **No private data.** This repository is public. No real hostnames, tailnet names, IP addresses, coordinates, UUIDs, email addresses, keys or WiFi names in code, docs, tests, issues or screenshots. Use placeholders such as `example.ts.net`. Every file that holds secrets is git-ignored and has a committed `.example` twin.
- **Installers must be safe to run again.**
- **Do not break live units.** Paths, unit names and config keys are in use on running machines. Say so clearly if a change needs a manual step on them.
- **Generate, do not hand-edit.** Anything derived from `sites.d/` is written by `hub/install.sh`.
- **Port rules live in two places.** `hub/scripts/fleet-lib.sh` and `hub/status/adsb-status.py` must agree with [docs/ports.md](docs/ports.md).
- **Say what you tested on hardware.** "Not tested on hardware" is a fine answer, but write it.
- **File names must be valid on Windows.** No `< > : " / \ | ? *`, no trailing dots or spaces.

## Development

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
make check
```

Shell scripts are bash with `set -euo pipefail` and must pass shellcheck. Python scripts use the standard library only. Add tests in `tests/` for parsing and decision logic.

## Pull requests

Keep them focused. Describe what changes on a node or hub that already runs, and what you tested.

## Security

Please do not open a public issue for a security problem. Use GitHub's private vulnerability reporting on the Security tab, if it is offered there.

## Licence

By contributing you agree that your contribution is licensed under the [MIT licence](LICENSE).
