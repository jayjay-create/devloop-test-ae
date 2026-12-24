.PHONY: check setup test-one services-up fmt-write fmt fmt-file lint lint-file \
	types test-unit test-file test-e2e scan-secrets scan-code

check: fmt lint types test-unit test-e2e scan-secrets scan-code

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements-dev.txt
	.venv/bin/python -m playwright install chromium

fmt:
	.venv/bin/ruff format --check .

fmt-file:
	@test -n "$(FILE)" || { echo "FILE=<path> is missing." >&2; false; }
	.venv/bin/ruff format --check "$(FILE)"

fmt-write:
	.venv/bin/ruff format .

lint:
	.venv/bin/ruff check .

lint-file:
	@test -n "$(FILE)" || { echo "FILE=<path> is missing." >&2; false; }
	.venv/bin/ruff check "$(FILE)"

types:
	.venv/bin/mypy .

test-unit:
	python3 -B -m unittest

test-file:
	@test -n "$(FILE)" || { echo "FILE=<path> is missing." >&2; false; }
	python3 -B -m unittest "$(FILE)"

test-one:
	@test -n "$(NAME)" || { echo "NAME=<test name> is missing." >&2; false; }
	.venv/bin/python -B -m unittest -k "$(NAME)" $(wildcard test_*.py) e2e/test_page.py

test-e2e:
	python3 -B -m unittest test_ausgaben.CommandLineTest
	.venv/bin/python -B -m unittest e2e/test_page.py

scan-secrets:
	gitleaks git --no-banner --redact .
	gitleaks dir --no-banner --redact .

scan-code:
	.venv/bin/ruff check --select S .

services-up:
	@echo "No services have to run."

.PHONY: devloop-check

devloop-check:
	@plan=$$(tr -d '\r' < docs/agents/checks.md | awk -F'|' 'NF >= 8 { if (!seen++) next; for (i = 2; i <= 8; i++) gsub(/^[ \t`]+|[ \t`]+$$/, "", $$i); if ($$2 ~ /^[-:]+$$/) next; if ($$8 !~ /^(filled$$|skipped \((state|user)\):)/) print "empty", $$2; else if ($$7 == "yes" && $$8 == "filled" && $$4 != "-" && $$4 != "") print "run", $$4; else print "off", $$2 }'); \
	if [ -z "$$plan" ]; then echo "check: docs/agents/checks.md holds no row of the check table"; exit 1; fi; \
	undecided=$$(printf '%s\n' "$$plan" | awk '$$1 == "empty" { printf "%s ", $$2 }'); \
	if [ -n "$$undecided" ]; then \
	  files=$$(git ls-files --cached --others --exclude-standard) || files=unreadable; \
	  if printf '%s\n' "$$files" | grep -v -E '\.md$$|^LICENSE[^/]*$$|^\.gitignore$$|^\.gitattributes$$|^\.editorconfig$$|^\.claude/|^\.github/workflows/checks\.yml$$|^(GNUm|[Mm])akefile$$' | grep -q .; then \
	    echo "check: this project holds code, and these check classes are not decided yet: $$undecided"; \
	    echo "check: run /devloop:setup-checks on this branch, which decides them"; \
	    exit 1; \
	  fi; \
	  echo "check: nothing to check yet, this project holds no code"; \
	  exit 0; \
	fi; \
	red=; \
	for target in $$(printf '%s\n' "$$plan" | awk '$$1 == "run" { print $$2 }'); do \
	  $(MAKE) "$$target" || red="$$red $$target"; \
	done; \
	if [ -n "$$red" ]; then echo "check: red:$$red"; exit 1; fi
