# Developer and CI entry points. `make help` lists the targets. Same names in every jtouley/repo-standard repo.
.DEFAULT_GOAL := help
.PHONY: help install hooks lint fmt typecheck test check

UV ?= uv

help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

install: ## Install the locked environment, dev tools included (uv sync)
	$(UV) sync

hooks: ## Install the git commit hooks from .pre-commit-config.yaml
	$(UV) run pre-commit install

lint: ## Lint and check formatting
	$(UV) run ruff check .
	$(UV) run ruff format --check .

fmt: ## Fix lint findings and format the code
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

typecheck: ## Type check (mypy strict, settings in pyproject.toml)
	$(UV) run mypy

test: ## Deterministic tests
	$(UV) run --frozen pytest --dead-fixtures
	$(UV) run --frozen pytest -m "not network" --cov --cov-report=term-missing

check: ## Run CI hooks and tests locally
	$(UV) sync --locked
	$(UV) run --frozen pre-commit run --all-files --show-diff-on-failure
	$(MAKE) test
