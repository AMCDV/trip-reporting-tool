# Shortcuts for common tasks. Run "make help" to see them.
#
# Python 3.11 or newer must be installed.
# To use another Python, run for example: make venv PYTHON=python3.12

PYTHON ?= python3
VENV   := .venv
BIN    := $(VENV)/bin
PORT   ?= 5000

# This file changes each time "make venv" installs the packages.
STAMP  := $(VENV)/.installed
BROWSER_STAMP := $(VENV)/.browser-installed
# On a Linux server without a desktop, use BROWSER_OPTIONS=--with-deps. It also installs system packages.
BROWSER_OPTIONS ?=

.DEFAULT_GOAL := help
.PHONY: help venv test browser-test lint run clean

help: ## Show this list
	@grep -E '^[a-z_-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 16

venv: $(STAMP) ## Make the virtual environment and install the packages

$(STAMP): requirements.txt requirements-dev.txt
	@$(PYTHON) -c 'import sys; sys.exit(sys.version_info < (3, 11))' || \
		{ echo "Error: Python 3.11 or newer is necessary. Run: make venv PYTHON=python3.12"; exit 1; }
	test -d $(VENV) || $(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --quiet --upgrade pip
	$(BIN)/pip install --quiet -r requirements-dev.txt
	touch $(STAMP)

test: venv ## Run the automatic tests
	$(BIN)/python -m unittest discover tests

browser-test: $(BROWSER_STAMP) ## Run the tests in a real browser. The first time, it downloads the browser
	$(BIN)/python -m unittest discover browser_tests

$(BROWSER_STAMP): $(STAMP) requirements-browser.txt
	$(BIN)/pip install --quiet -r requirements-browser.txt
	$(BIN)/playwright install $(BROWSER_OPTIONS) --only-shell chromium
	touch $(BROWSER_STAMP)

lint: venv ## Check the Python files and the HTML templates
	@status=0; \
	$(BIN)/ruff check . || status=1; \
	$(BIN)/djlint templates --lint || status=1; \
	exit $$status

run: venv ## Start the app on http://127.0.0.1:5000 (change the port with PORT=8000)
	@test -f .env || { echo "Error: .env is missing. Run: cp .env.example .env. Then fill in each value."; exit 1; }
	$(BIN)/flask --app app run --debug --port $(PORT)

admin: venv ## Add an admin account. It asks for the email, name, and password
	@test -f .env || { echo "Error: .env is missing. Run: cp .env.example .env. Then fill in each value."; exit 1; }
	$(BIN)/flask --app app create-admin

clean: ## Delete the virtual environment and cache files
	rm -rf $(VENV) .ruff_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
