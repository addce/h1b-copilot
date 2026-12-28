-include .env
export

POSTGRES_USER ?= h1b
POSTGRES_DB   ?= h1b
PY ?= $(if $(wildcard .venv/bin/python3),.venv/bin/python3,python3)

# By default psql runs inside the db container (no local Postgres install needed).
# To use your own psql instead:  make load PSQL='psql "$$DATABASE_URL" -v ON_ERROR_STOP=1' SQL_DIR=db
PSQL    ?= docker compose exec -T db psql -v ON_ERROR_STOP=1 -U $(POSTGRES_USER) -d $(POSTGRES_DB)
SQL_DIR ?= /db

RAW_FILES := $(wildcard data/raw/*.xlsx data/raw/*.csv)

.PHONY: help install db schema transform load roles load-data test golden ask score web api psql neon-url cloud-db cloud-golden web-key docker deploy check-secrets reset

help:
	@echo "make install    install Python dependencies"
	@echo "make load-data  start Postgres, create schema, clean data/raw/* and load it"
	@echo "make test       run unit tests"
	@echo "make golden     run the golden questions"
	@echo "make ask Q=\"...\"  ask the AI agent a question"
	@echo "make score      grade the agent on the golden questions (SET=heldout for the unseen ones)"
	@echo "make api        start the app, then open http://localhost:8000"
	@echo "make web        build the web page (needs Node.js)"
	@echo "make psql       open a SQL shell"
	@echo "make neon-url   save the hosted database address to .env"
	@echo "make cloud-db   copy the data to the hosted database (NEON_URL in .env)"
	@echo "make cloud-golden  run the golden questions against the hosted database"
	@echo "make web-key    save the website's own Gemini key to .env"
	@echo "make docker     build and run the website's container here, on http://localhost:8080"
	@echo "make deploy     put the website online with Google Cloud Run"
	@echo "make check-secrets  look for passwords in the git history"
	@echo "make reset      delete the database volume (all loaded data)"

install:
	$(PY) -m pip install -r requirements.txt

db:
	docker compose up -d --wait db

schema:
	$(PSQL) -f $(SQL_DIR)/01_schema.sql
	$(PSQL) -f $(SQL_DIR)/02_views.sql

transform:
	@test -n "$(RAW_FILES)" || (echo "No files in data/raw/. Download the LCA disclosure .xlsx first (see README)."; exit 1)
	$(PY) -m etl.transform $(RAW_FILES) --out-dir data/clean

load:
	@for f in data/clean/*.clean.csv; do \
		echo "loading $$f"; \
		$(PSQL) -f $(SQL_DIR)/load.sql < "$$f" || exit 1; \
	done
	$(PSQL) -f $(SQL_DIR)/refresh.sql

roles:
	@test -n "$(AGENT_RO_PASSWORD)" || (echo "Set AGENT_RO_PASSWORD in .env"; exit 1)
	@$(PSQL) -v ro_password="$(AGENT_RO_PASSWORD)" -f $(SQL_DIR)/03_readonly_role.sql

load-data: db schema transform load roles

test:
	$(PY) -m pytest -q

golden:
	@$(PY) -m eval.run_golden $(if $(SET),--set $(SET)) $(if $(Q),--only $(Q))

ask:
	@$(PY) -m agent.cli "$$Q"

score:
	@$(PY) -m eval.score_agent $(if $(SET),--set $(SET)) $(if $(Q),--only $(Q)) $(if $(N),--repeat $(N)) $(if $(PROMPT),--prompt $(PROMPT)) $(if $(NOTE),--note "$(NOTE)")

web:
	cd web && npm ci --no-fund --no-audit && npm test && npm run build

api:
	$(PY) -m uvicorn api.main:app --port 8000 --reload --reload-dir api --reload-dir agent

psql:
	docker compose exec db psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)

neon-url:
	@bash scripts/save_neon_url.sh

cloud-db:
	@bash scripts/load_cloud.sh

cloud-golden:
	@bash scripts/check_cloud.sh

web-key:
	@bash scripts/save_web_key.sh

docker:
	@bash scripts/run_docker.sh

deploy:
	@bash scripts/deploy.sh

check-secrets:
	@bash scripts/check_secrets.sh

reset:
	docker compose down -v
