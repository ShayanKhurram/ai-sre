# Recipes only call Python or npm so they behave the same on Windows and Linux.
PY := uv run python -m
NOT_YET := $(PY) scripts.not_yet

.PHONY: help setup cluster-up cluster-down kube-check bootstrap app-up obs-up chaos \
        test eval lint lint-py lint-ts lint-helm typecheck llm-check \
        azure-plan azure-stop azure-start

help:
	@echo Targets: setup cluster-up cluster-down kube-check lint typecheck test
	@echo Later phases: bootstrap app-up obs-up chaos llm-check eval azure-plan azure-stop azure-start

setup:
	uv sync --all-packages
	npm --prefix dashboard ci

cluster-up:
	$(PY) scripts.cluster up

cluster-down:
	$(PY) scripts.cluster down

kube-check:
	$(PY) scripts.kube_guard

lint: lint-py lint-ts lint-helm

lint-py:
	uv run ruff check .
	uv run ruff format --check .

lint-ts:
	npm --prefix dashboard run lint

lint-helm:
	$(PY) scripts.lint_helm

typecheck:
	uv run mypy
	npm --prefix dashboard run typecheck

test:
	uv run pytest

bootstrap:
	@$(NOT_YET) bootstrap 1

app-up:
	@$(NOT_YET) app-up 1

obs-up:
	@$(NOT_YET) obs-up 2

chaos:
	@$(NOT_YET) chaos 3

llm-check:
	@$(NOT_YET) llm-check 5

eval:
	@$(NOT_YET) eval 9

azure-plan:
	@$(NOT_YET) azure-plan 10

azure-stop:
	@$(NOT_YET) azure-stop 10

azure-start:
	@$(NOT_YET) azure-start 10
