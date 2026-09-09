# Developer shortcuts — see CONTRIBUTING.md for the full workflow
.PHONY: help install test test-live run lint clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

install: ## Create venv and install pinned dependencies
	python3 -m venv venv
	./venv/bin/pip install -r requirements.txt
	@echo "Next: cp .env.example .env  (then set BOT_TOKEN + ADMIN_IDS)"

test: ## Offline smoke tests (no network / no token) — what CI runs
	python tests/smoke_test.py

test-live: ## Offline + live network tests (is.gd / tinyurl / PyBypass / PyPI)
	LIVE=1 python tests/smoke_test.py

run: ## Run the bot in the foreground
	python bot.py

lint: ## Byte-compile every module (cheap syntax check)
	python -m compileall -q .

clean: ## Remove caches and runtime artifacts
	rm -rf __pycache__ */__pycache__ */*/__pycache__ .pytest_cache .ruff_cache
	rm -f *.log heartbeat.json
