<!-- devloop: 0.229.0 -->
# Environment

The program needs Python 3 and nothing else. No services have to be started.

- Run: `python3 ausgaben.py beispiel.csv`
- Unit tests: `python3 -m unittest`
- Once after cloning, for the checks: `make setup` installs `ruff` and `mypy`
  into `.venv/`.
- All checks: `make check`. They also need `gitleaks` on the search path
  (`brew install gitleaks`).
- After a change of `requirements-dev.txt`: `make setup` again.

## Language

language: German
language-recorded: 2026-12-20

## Unattended mode

unattended-mode: yes
unattended-answered: 2026-12-20
