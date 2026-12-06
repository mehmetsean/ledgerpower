PY := $(shell cat .python-version)
VENV ?= .venv
PAC_VERSION := 2.16.1
PAC_SIGNER := 9A1B131BEE0605433056A4EA3815478A8E177961A968C6C0027C1093D1FEB630
SYNTHBIZ := git+https://github.com/mehmetsean/synthbiz@5ce1ee1e0b555e52c168f271303bb99308a3eaa7
NUGET_DIR := $(or $(NUGET_PACKAGES),$(HOME)/.nuget/packages)
DASHRE := \xe2(\x80[\x90-\x95\xaa-\xae]|\x88\x92|\x81[\xa6-\xa9])

export DOTNET_CLI_TELEMETRY_OPTOUT := 1
export DOTNET_NOLOGO := 1
export PP_TOOLS_TELEMETRY_OPTOUT := 1

NODE_DIR := component
FX_DIR := powerfx/LedgerPower.Fx.Tests
LP_OS := $(shell uname -s)
PCF_OFF := {"settingVersion":"1.0","uniqueId":"00000000-0000-0000-0000-000000000000","telemetryEnabled":false}
ifeq ($(LP_OS),Linux)
PCF_HOME := $(abspath $(NODE_DIR))/.pcf-home
PCF_SETTINGS := $(PCF_HOME)/.config/Microsoft/PowerAppsCli
PCF_ENV := HOME="$(PCF_HOME)" DOTNET_CLI_HOME="$(HOME)" NUGET_PACKAGES="$(NUGET_DIR)"
else
PCF_SETTINGS := $(NODE_DIR)/~/Library/Microsoft/PowerAppsCli
PCF_ENV :=
endif

.PHONY: setup tools node-version node-telemetry node-setup lint types dashes test solution connector flow settings stamp version fx pack bench bench-write readme demo demo-check node-bench node-bench-write node-lint node-types node-test node-build check

setup: node-version
	uv venv --clear --python $(PY) $(VENV)
	uv pip install --python $(VENV)/bin/python --require-hashes -r requirements-dev.txt
	uv pip install --python $(VENV)/bin/python --no-deps --no-build-isolation -e .
	uv pip install --python $(VENV)/bin/python --no-deps "synthbiz @ $(SYNTHBIZ)"
	$(MAKE) tools
	$(MAKE) node-setup

node-version:
	node -e 'const need=require("$(abspath $(NODE_DIR))/package.json").engines.node.replace(">=","").split(".").map(Number);const have=process.versions.node.split(".").map(Number);let ok=true;for(let i=0;i<3;i++){const n=need[i]||0;if(have[i]!==n){ok=have[i]>n;break}}if(!ok){console.error("Node "+need.join(".")+" or later is needed, found "+process.version);process.exit(1)}'

node-telemetry:
	mkdir -p "$(PCF_SETTINGS)"
	printf '%s\n' '$(PCF_OFF)' > "$(PCF_SETTINGS)/usersettings.json"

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
	$(VENV)/bin/mypy --strict src tests tools benchmarks scripts

dashes:
	@! LC_ALL=C git grep -nIP --untracked '$(DASHRE)' -- .
	@git ls-files -z --cached --others --exclude-standard | perl -0ne 'exit 1 if /$(DASHRE)/'
	@echo dash check ok

test:
	CI=true $(VENV)/bin/pytest

solution:
	$(VENV)/bin/python tools/gen_entities.py --check
	$(VENV)/bin/python -m ledgerpower.solutioncheck solution/src

connector:
	$(VENV)/bin/python -m ledgerpower.connectorcheck connector/apiDefinition.swagger.json connector/apiProperties.json

flow:
	$(VENV)/bin/python -m ledgerpower.flowcheck solution/src

settings:
	$(VENV)/bin/python -m ledgerpower.settings solution/deployment-settings.json solution/src

stamp:
	$(VENV)/bin/python tools/stamp_version.py --write

version:
	$(VENV)/bin/python tools/stamp_version.py --check

fx:
	dotnet restore $(FX_DIR) --locked-mode --disable-build-servers
	dotnet format $(FX_DIR) --verify-no-changes --no-restore
	dotnet test $(FX_DIR) -m:2 --no-restore --disable-build-servers

demo:
	$(MAKE) node-build
	$(VENV)/bin/python -m tools.build_demo

demo-check:
	$(MAKE) node-build
	$(VENV)/bin/python -m tools.build_demo --check

bench:
	$(VENV)/bin/python -m benchmarks.planted --check

bench-write:
	$(VENV)/bin/python -m benchmarks.planted --write

pack: node-telemetry
	cd "$(CURDIR)/solution" && $(PCF_ENV) dotnet build
	$(VENV)/bin/python -m ledgerpower.zipcheck solution/bin/Debug/ledgerpower.zip solution/src component/AgingBuckets/ControlManifest.Input.xml VERSION

node-lint:
	cd $(NODE_DIR) && npm run lint

node-types: node-telemetry
	cd $(NODE_DIR) && $(PCF_ENV) npm run refreshTypes && $(PCF_ENV) npm run typecheck

node-test:
	cd $(NODE_DIR) && npm test

node-build: node-telemetry
	cd $(NODE_DIR) && $(PCF_ENV) npm run build -- --buildMode production
	@! grep -qiE 'vitest|jsdom|axe-core|fast-check|caniuse|node_modules' $(NODE_DIR)/out/controls/AgingBuckets/bundle.js
	@echo bundle check ok

node-bench:
	$(MAKE) node-build
	cd $(NODE_DIR) && node bench/run.mjs --check

node-bench-write:
	$(MAKE) node-build
	cd $(NODE_DIR) && node bench/run.mjs --write

readme:
	$(MAKE) node-build
	$(VENV)/bin/python -m scripts.reproduce_readme --check

check: lint types dashes test solution connector flow settings version fx node-lint node-types node-test node-build demo-check node-bench pack bench readme
