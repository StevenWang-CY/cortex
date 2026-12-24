# Cortex — developer shortcuts
# Run `make` with no arguments to see the target list.

UV            := uv
# The pinned Python, unless somebody asks for another one. By itself uv takes the first on the PATH
# that will do: it does not look for that file above the project.
export UV_PYTHON ?= $(shell cat .python-version)
UV_RUN        := $(UV) run --project cortex --locked --extra dev
PY            := $(UV_RUN) python
PYTEST        := $(UV_RUN) pytest
# How many tests run at the same time. `auto`: as many as this Mac has cores.
JOBS          ?= auto
RUFF          := $(UV_RUN) ruff
MYPY          := $(UV_RUN) mypy
EXT_DIR       := cortex/apps/browser_extension

.DEFAULT_GOAL := help

.PHONY: help setup dev test test-unit test-eval together lint format typecheck \
        generate generate-check codegen codegen-check contracts specs audit ci verify \
        ext ext-dev vsix dmg site clean wiki precommit

help: ## Show this help
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# ─── Bootstrap ────────────────────────────────────────────────────────

setup: ## Install the pinned Python and Node packages
	$(UV) sync --project cortex --locked --extra dev
	cd $(EXT_DIR) && pnpm install --frozen-lockfile
	cd cortex/apps/vscode_extension && npm ci
	@echo ""
	@echo "Next:  make precommit   the checks before each commit, once"
	@echo "       make app         Cortex from source"
	@echo "A .env is needed only for what should differ from the defaults: cortex/.env.example"

precommit: ## Install the checks that run before each commit
	$(UV_RUN) pre-commit install

# ─── Run ──────────────────────────────────────────────────────────────

app: ## Start the desktop app, with the daemon in it
	$(PY) -m cortex.apps.desktop_shell.main

dev: ## Start the daemon by itself, in this terminal (HTTP :9472, WebSocket :9473)
	$(PY) -m cortex.scripts.run_dev

# ─── Tests / quality ──────────────────────────────────────────────────

test: ## Python tests on all cores, or on fewer with JOBS=2 (use verify for the full release checks)
	$(PYTEST) cortex/tests/ -q --numprocesses $(JOBS) --dist loadfile

test-unit: ## Unit tests only
	$(PYTEST) cortex/tests/unit/

test-eval: ## The estimate, the study for researchers, and how both are evaluated
	$(PYTEST) cortex/tests/eval/ cortex/tests/unit/estimate/

together: ## Everybody at once: the app, a real browser and an editor, through whole days
	cd $(EXT_DIR) && pnpm exec playwright-core install chromium && node build.mjs --test
	cd cortex/apps/vscode_extension && node build.mjs
	cd $(EXT_DIR) && node tests/together/build.mjs
	CORTEX_TOGETHER=1 $(PYTEST) cortex/tests/together/

lint: ## ruff
	$(RUFF) check cortex/

format: ## ruff --fix
	$(RUFF) check --fix cortex/

typecheck: ## mypy --strict (byte-identical to ci.yml/release.yml ci-gate)
	$(MYPY) --config-file cortex/pyproject.toml cortex/ --strict

generate: ## Write everything again that a program wrote: types, tokens, contracts, vectors, pictures
	$(PY) -m cortex.scripts.generated

generate-check: ## Fail if any of it is out of date
	$(PY) -m cortex.scripts.generated --check

codegen: generate
codegen-check: generate-check

site: ## Build the website into dist/site
	$(PY) -m cortex.scripts.build_site

contracts: ## Links, settings, messages and pins that have to agree
	$(PY) -m cortex.scripts.verify_repository_contracts

audit: ## Known holes in what Cortex is built from: Python, both extensions, countermand, the relay
	mkdir -p audit-results
	rm -f audit-results/python*.json audit-results/browser*.json audit-results/vscode*.json audit-results/library*.json audit-results/relay*.json
	$(UV_RUN) pip-audit --format json --output audit-results/python.json || true
	@audit_args=""; \
	if [ "$$($(PY) -c 'import platform; print(platform.system() + "-" + platform.machine())')" = "Darwin-x86_64" ]; then \
	  audit_args="--exceptions cortex/security/python-intel-audit-exceptions.json"; \
	fi; \
	$(PY) cortex/scripts/verify_dependency_audit.py --ecosystem pip --report audit-results/python.json --summary-out audit-results/python-summary.json $$audit_args
	cd $(EXT_DIR) && (pnpm audit --json > ../../../audit-results/browser.json || true)
	$(PY) cortex/scripts/verify_dependency_audit.py --ecosystem pnpm --report audit-results/browser.json --exceptions cortex/security/node-audit-exceptions.json --summary-out audit-results/browser-summary.json
	cd cortex/apps/vscode_extension && (npm audit --json > ../../../audit-results/vscode.json || true)
	$(PY) cortex/scripts/verify_dependency_audit.py --ecosystem npm --report audit-results/vscode.json --summary-out audit-results/vscode-summary.json
	cd packages/countermand/ts && (pnpm audit --json > ../../../audit-results/library.json || true)
	$(PY) cortex/scripts/verify_dependency_audit.py --ecosystem pnpm --report audit-results/library.json --summary-out audit-results/library-summary.json
	cd relay/cloudflare && (npm audit --json > ../../audit-results/relay.json || true)
	$(PY) cortex/scripts/verify_dependency_audit.py --ecosystem npm --report audit-results/relay.json --summary-out audit-results/relay-summary.json

specs: ## Check the two protocol models, planted mistakes included (needs Java)
	python3 specs/check.py

ci: lint typecheck test generate-check contracts ## Run local Python/contract CI gates

verify: ## Full local release checks: Python, contracts, browser and editor builds, audits
	./cortex/scripts/run_python_gate.sh
	$(MAKE) generate-check contracts
	cd $(EXT_DIR) && pnpm check && pnpm test && pnpm build
	cd $(EXT_DIR) && pnpm exec playwright-core install chromium && pnpm test:browser
	$(PYTEST) cortex/tests/performance/test_bundle_size.py -q
	cd cortex/apps/vscode_extension && npm run lint && npm run compile && npm test && npm run package:vsix
	cd cortex/apps/vscode_extension && npm exec -- playwright-core install chromium && npm run test:panel
	$(MAKE) together
	cd packages/countermand/ts && pnpm install --frozen-lockfile && pnpm check && pnpm test
	cd relay/cloudflare && npm ci && npm run check && npm test
	$(MAKE) audit

# ─── Browser extension ────────────────────────────────────────────────

ext: ## Build the extension for Chrome and for Edge
	cd $(EXT_DIR) && pnpm build

vsix: ## Build the extension for VS Code
	cd cortex/apps/vscode_extension && npm run package:vsix

ext-dev: ## Build the extension again after every change
	cd $(EXT_DIR) && pnpm dev

# ─── Packaging ────────────────────────────────────────────────────────

dmg: ## Build an architecture-named local DMG (ad-hoc unless release credentials are set)
	./cortex/scripts/build_macos_app.sh

# ─── Hygiene ──────────────────────────────────────────────────────────

clean: ## Remove build artifacts (keeps .venv and node_modules)
	rm -rf build/ dist/ .pytest_cache/ .mypy_cache/ .ruff_cache/
	rm -rf cortex/*.egg-info cortex/__pycache__
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	find . -name '*.pyc' -delete

# ─── Wiki ─────────────────────────────────────────────────────────────

# GitHub renders a wiki from the wiki repository's ``master`` branch only.
# Publish the ``wiki/`` directory as an orphan history so the wiki never
# receives (or displays) the full source tree.
WIKI_REMOTE ?= https://github.com/StevenWang-CY/cortex.wiki.git

wiki: ## Publish wiki/ pages to the GitHub wiki (master branch of the wiki repository)
	@test -d wiki || (echo "wiki/ directory is missing" >&2; exit 1)
	git subtree split --prefix=wiki -b wiki-pages >/dev/null
	git push --force $(WIKI_REMOTE) wiki-pages:master
	git branch -D wiki-pages >/dev/null
