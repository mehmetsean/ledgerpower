PY := $(shell cat .python-version)
VENV ?= .venv
PAC_VERSION := 2.16.1
PAC_SIGNER := 9A1B131BEE0605433056A4EA3815478A8E177961A968C6C0027C1093D1FEB630
NUGET_DIR := $(or $(NUGET_PACKAGES),$(HOME)/.nuget/packages)
DASHRE := \xe2(\x80[\x90-\x95\xaa-\xae]|\x88\x92|\x81[\xa6-\xa9])

export DOTNET_CLI_TELEMETRY_OPTOUT := 1
export DOTNET_NOLOGO := 1
export PP_TOOLS_TELEMETRY_OPTOUT := 1

NODE_DIR := component

.PHONY: setup tools node-setup lint types dashes test node-lint node-types node-test node-build check

setup:
	uv venv --clear --python $(PY) $(VENV)
	uv pip install --python $(VENV)/bin/python --require-hashes -r requirements-dev.txt
	uv pip install --python $(VENV)/bin/python --no-deps --no-build-isolation -e .
	$(MAKE) tools
	$(MAKE) node-setup

node-setup:
	cd $(NODE_DIR) && npm ci --ignore-scripts --no-audit --no-fund

tools:
	dotnet tool restore
	dotnet nuget verify "$(NUGET_DIR)/microsoft.powerapps.cli.tool/$(PAC_VERSION)/microsoft.powerapps.cli.tool.$(PAC_VERSION).nupkg" --certificate-fingerprint $(PAC_SIGNER)
	dotnet tool run pac telemetry disable
	dotnet tool run pac telemetry status | grep -q "currently disabled"

lint:
	$(VENV)/bin/ruff check . && $(VENV)/bin/ruff format --check .

types:
	$(VENV)/bin/mypy --strict src tests

dashes:
	@! LC_ALL=C git grep -nIP --untracked '$(DASHRE)' -- .
	@git ls-files -z --cached --others --exclude-standard | perl -0ne 'exit 1 if /$(DASHRE)/'
	@echo dash check ok

test:
	CI=true $(VENV)/bin/pytest

node-lint:
	cd $(NODE_DIR) && npm run lint

node-types:
	cd $(NODE_DIR) && npm run refreshTypes && npm run typecheck

node-test:
	cd $(NODE_DIR) && npm test

node-build:
	cd $(NODE_DIR) && npm run build

check: lint types dashes test node-lint node-types node-test node-build
