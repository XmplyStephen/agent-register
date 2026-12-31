.PHONY: help install-dev lint typecheck test test-unit test-contract test-integration schema-export schema-check eval-smoke ui-install ui-test ui-build reproduce-paper

PYTHON ?= .venv/bin/python
PYTEST ?= .venv/bin/pytest

help:
	@echo "Targets:"
	@echo "  install-dev       Create .venv and install package with dev/eval dependencies"
	@echo "  lint              Run ruff linter and formatter check"
	@echo "  typecheck         Run mypy strict type checking"
	@echo "  test              Run unit, contract, and offline integration tests"
	@echo "  schema-export     Regenerate schemas/v1/*.schema.json and TS types"
	@echo "  schema-check      Verify schemas and TS types match Pydantic models"
	@echo "  eval-smoke        Run 40-case clinical benchmark with offline deterministic mock"
	@echo "  ui-test           Run React reference viewer tests"
	@echo "  reproduce-paper   Regenerate publication tables and figures from frozen results"

install-dev:
	python3 -m venv .venv
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e "packages/agent-register[dev,evals]"
	$(PYTHON) -m pip install -e "packages/agent-register-enterprise"

lint:
	$(PYTHON) -m ruff check packages/agent-register packages/agent-register-enterprise tests benchmarks examples schemas
	$(PYTHON) -m ruff format --check packages/agent-register packages/agent-register-enterprise tests benchmarks examples schemas

typecheck:
	$(PYTHON) -m mypy packages/agent-register/src packages/agent-register-enterprise/src

test-unit:
	$(PYTEST) tests/unit -v

test-contract:
	$(PYTEST) tests/contract -v

test-integration:
	$(PYTEST) tests/integration -v

test: test-unit test-contract test-integration

schema-export:
	$(PYTHON) schemas/scripts/export_schemas.py

schema-check:
	$(PYTHON) schemas/scripts/export_schemas.py --check

eval-smoke:
	$(PYTHON) benchmarks/clinical-reconciliation/harness/ablations.py --provider mock --output research/results/mock_smoke_runs.jsonl

ui-install:
	cd packages/ui-react && npm install

ui-test:
	cd packages/ui-react && npm test

ui-build:
	cd packages/ui-react && npm run build

reproduce-paper:
	$(PYTHON) benchmarks/clinical-reconciliation/harness/reproduce_figures.py --input research/results/mock_smoke_runs.jsonl --out-dir research/results/generated
