VENV := .venv
PY := $(VENV)/bin/python

.DEFAULT_GOAL := help

.PHONY: help setup hooks env check test test-deploy lint djlint audit \
	docker-env docker-env-force docker-up docker-down docker-rebuild \
	docker-logs docker-shell docker-test

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

setup: ## Create .venv, install dev+test deps, generate the .env and activate the hooks
	python3 -m venv $(VENV)
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements/dev.txt
	$(PY) -m pip install -r requirements/test.txt
	@$(MAKE) --no-print-directory env
	mkdir -p tmp/db-backups
	@if git config --get core.hooksPath >/dev/null 2>&1; then \
		git config --unset-all core.hooksPath; \
	fi
	$(PY) -m pre_commit install --install-hooks
	git config core.hooksPath .githooks

env: ## Generate the .env if it is missing (never overwrites an existing one)
	@if [ -f .env ]; then \
		echo ".env ya existe: no se toca (para regenerar: make env-force)"; \
	else \
		$(PY) scripts/generate_env.py --development; \
	fi

env-force: ## Regenerate the .env, keeping the current key pair
	$(PY) scripts/generate_env.py --development --force

hooks: ## Point git at the versioned hooks in .githooks/
	git config core.hooksPath .githooks

check: ## Run the Django system check
	$(PY) manage.py check

test: ## Run the full Django test suite and the deploy script tests
	$(PY) manage.py test
	bash deploy/tests/run.sh

test-deploy: ## Run the shell script tests (deploy/*.sh, run_huey.sh, hooks)
	bash deploy/tests/run.sh

lint: ## Run ruff check and ruff format --check
	$(VENV)/bin/ruff check .
	$(VENV)/bin/ruff format --check .

djlint: ## Lint Django templates
	$(VENV)/bin/djlint . --lint

audit: ## Audit the runtime dependencies for known CVEs
	$(VENV)/bin/pip-audit -r requirements/base.txt

# --- Entorno Docker (`local-prod`) -----------------------------------------
# No reemplaza a `runserver`: sirve para validar el perfil de produccion antes de
# publicar. Ver docs/4-entorno-docker.md.

docker-env: ## Create .env.docker with a fresh SECRET_KEY/ENCRYPTION_KEY pair
	@if [ -f .env.docker ]; then \
		echo ".env.docker ya existe: no se toca (para rotar: make docker-env-force)"; \
	else \
		tmp=$$(mktemp -d); \
		$(PY) scripts/generate_env.py --development --env-file $$tmp/.env >/dev/null && \
			grep -E '^(SECRET_KEY|ENCRYPTION_KEY)=' $$tmp/.env > .env.docker && \
			rm -rf $$tmp && \
			chmod 600 .env.docker && \
			echo ".env.docker generado (600): solo el par de claves"; \
	fi

docker-env-force: ## Rotate the Docker key pair (invalidates its sessions and cookies)
	@rm -f .env.docker
	@$(MAKE) --no-print-directory docker-env

docker-up: docker-env ## Build the image and start the whole stack
	docker compose up -d --build

docker-down: ## Stop the stack, keeping its data volumes
	docker compose down

docker-rebuild: ## Rebuild after changing requirements/ or the Dockerfile
	docker compose build --no-cache
	docker compose up -d --force-recreate web huey

docker-logs: ## Follow the logs of every service
	docker compose logs -f --tail=100

docker-shell: ## Django shell inside the web container
	docker compose exec web python manage.py shell

docker-test: ## Run the suite inside the web container (T=apps.meteo to narrow it)
	docker compose run --rm -e RUN_DJANGO_SETUP=0 web sh -c \
		'unset PRODUCTION; export DEBUG=False; exec python manage.py test $(T)'
