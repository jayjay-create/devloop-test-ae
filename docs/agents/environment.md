<!-- devloop: 0.242.0 508737215 -->
# Environment

The program needs Python 3 and nothing else. No services have to be started.

- Run: `python3 ausgaben.py beispiel.csv`
- Run the page: `python3 -m unsergeld FOLDER [--port N]`, from the project
  folder; `FOLDER` holds the CSV exports and lies outside the project (invented
  ones are in `beispiele/`). It serves on 127.0.0.1, port 8765 by default, until
  Ctrl+C.
- The page writes what you enter on it into `FOLDER/unser-geld.json`, so use a
  copy of `beispiele/` as `FOLDER` when trying it out. Deleting that file takes
  every entry back.
- Unit tests: `python3 -m unittest`
- Browser test: `.venv/bin/python -B -m unittest e2e/test_page.py`
- Once after cloning, for the checks: `make setup` installs `ruff`, `mypy` and
  `playwright` into `.venv/` and the Chromium of that Playwright.
- All checks: `make check`. They also need `gitleaks` on the search path
  (`brew install gitleaks`).
- After a change of `requirements-dev.txt`: `make setup` again.

## Installed outside the project

- `.venv/bin/python -m playwright install chromium` (run by `make setup`) —
  `~/Library/Caches/ms-playwright`

## Language

language: German
language-recorded: 2026-12-20

