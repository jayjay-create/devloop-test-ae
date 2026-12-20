.PHONY: check setup test-one services-up fmt-write fmt fmt-file lint lint-file \
	types test-unit test-file test-e2e scan-secrets

check: fmt lint types test-unit test-e2e scan-secrets

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements-dev.txt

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
	python3 -B -m unittest test_ausgaben.ReportTest

test-file:
	@test -n "$(FILE)" || { echo "FILE=<path> is missing." >&2; false; }
	python3 -B -m unittest "$(FILE)"

test-one:
	@test -n "$(NAME)" || { echo "NAME=<test name> is missing." >&2; false; }
	python3 -B -m unittest -k "$(NAME)"

test-e2e:
	python3 -B -m unittest test_ausgaben.CommandLineTest

scan-secrets:
	gitleaks git --no-banner --redact .
	gitleaks dir --no-banner --redact .

services-up:
	@echo "No services have to run."
