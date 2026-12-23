---
runner: make
all: devloop-check
---

<!-- devloop: 0.242.0 508737215 -->
# Checks

| Class | Per-file | Whole | Files | Duration | Blocking | Status |
|---|---|---|---|---|---|---|
| format | fmt-file | fmt | *.py | <1s | yes | filled |
| lint | lint-file | lint | *.py | <1s | yes | filled |
| types | - | types | *.py | 2s | yes | filled |
| unit | test-file | test-unit | test_*.py | <1s | yes | filled |
| integration | - | - | - | - | - | skipped (state): one program with no parts that talk to each other and nothing external |
| end-to-end | - | test-e2e | - | 2s | yes | filled |
| secrets | - | scan-secrets | - | <1s | yes | filled |
| dependencies | - | - | - | - | - | skipped (state): the program uses no third-party packages |
| code-security | - | scan-code | *.py | <1s | yes | filled |

## Running a single test

make test-one NAME=<test name>

## What these checks do not cover

- Nothing checks that the program uses only the standard library.
- Known gaps in `ruff` and `mypy` are not listed here; both run with their default rules,
  and the code security check is the `S` rules of `ruff`.
- The check tools themselves (`requirements-dev.txt`) are not scanned for vulnerabilities.

## Services that must be running

make services-up
