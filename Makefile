# VeriClaim - common commands. Python commands use .venv if present.
URL ?= http://localhost$(if $(filter-out 80,$(HTTP_PORT)),:$(HTTP_PORT))
HTTP_PORT ?= 80
export HTTP_PORT
PY ?= $(shell [ -x .venv/bin/python ] && echo $(CURDIR)/.venv/bin/python || echo python3)

.PHONY: demo demo-api logs dev down fclean test lint eval eval-gen eval-official judge eval-fraud-hard api-dev web-dev web-build install data reset

demo:            ## ONE COMMAND: build + start backend, frontend and nginx reverse proxy in Docker, wait, print URLs
	@[ -f .env ] || { echo "No .env found: creating it from .env.example (LLM_MODE=mock: no keys needed; set LLM_MODE=live + keys for real models)."; cp .env.example .env; }
	docker compose up -d --build
	@printf "Waiting for the app"; for i in $$(seq 1 90); do \
	  curl -sf $(URL)/api/health >/dev/null && break; printf "."; sleep 2; done; echo
	@curl -sf $(URL)/api/health >/dev/null || { echo "App did not start. See: make logs"; exit 1; }
	@echo ""
	@echo "  VeriClaim is running ($$(curl -s $(URL)/api/health | sed -E 's/.*"llm_mode":"([a-z]+)".*/LLM mode: \1/'))"
	@echo "  Client     -> $(URL)/claim/new"
	@echo "  History    -> $(URL)/claims"
	@echo "  Agent      -> $(URL)/agent"
	@echo "  API docs   -> $(URL)/docs"
	@echo ""
	@echo "  Logs: make logs    Stop: make down"

logs:            ## follow the Docker logs
	docker compose logs -f --tail=100

dev:             ## same app without Docker (local venv + Vite, hot reload); Ctrl-C stops both
	@echo "Client -> http://localhost:3000/claim/new   Agent -> http://localhost:3000/agent"
	@cd frontend && npm install --no-fund --no-audit --silent
	@trap 'kill 0' INT TERM EXIT; \
	  (cd backend && $(PY) -m uvicorn app.main:app --reload --port 8000) & \
	  (cd frontend && npx vite --port 3000 --strictPort) & wait

demo-api:        ## all containers in the foreground (logs in this terminal)
	docker compose up --build

down:
	docker compose down

fclean:          ## stop and remove ALL containers of this project (incl. orphans)
	docker compose down --remove-orphans

install:         ## local dev environment for the API
	python3 -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt

test:            ## backend tests in LLM_MODE=mock (no keys, no cost)
	cd backend && LLM_MODE=mock $(PY) -m pytest -q

lint:
	cd backend && $(PY) -m ruff check app tests scripts ../eval

api-dev:         ## API with reload on :8000 (reads .env)
	cd backend && $(PY) -m uvicorn app.main:app --reload --port 8000

web-dev:         ## React dev server on :3000 (proxies /api to :8000; run api-dev too)
	cd frontend && npm install --no-fund --no-audit && npx vite --port 3000

web-build:       ## typecheck + production build into frontend/dist
	cd frontend && npm ci --no-fund --no-audit && npm run build

eval-official:   ## the 4 official cases vs expected-results.json
	cd backend && $(PY) scripts/eval_official.py

eval-gen:        ## generate the eval cases (deterministic: seed and size in eval/test_split.sha256)
	$(PY) eval/gen_cases.py

eval: eval-official  ## official cases, then the bench: live by default, EVAL_ARGS="--mode mock" needs no keys
	@[ "$$(ls -d eval/cases/EV-* 2>/dev/null | wc -l)" -ge 100 ] || $(PY) eval/gen_cases.py
	$(PY) eval/run_eval.py $(EVAL_ARGS)

# The judge must come from another provider than the writer (gemini-3.5-flash-lite in eval/results.json), so it
# defaults to OpenAI. 20 calls, paced for a 10 requests/minute free tier: run it once the daily quota is reset.
JUDGE ?= openai/gpt-6-luna
judge:           ## LLM judge on the 20 test decisions stored in eval/results.json (about 3 min, ~$0.01)
	LLM_MODE=live JUDGE_MODEL=$(JUDGE) LLM_CONCURRENCY=1 LLM_MIN_INTERVAL_S=6.5 LLM_MAX_RETRIES=1 $(PY) eval/run_eval.py --judge-only

eval-fraud-hard: ## 10 dev-only fraud cases next to the thresholds (mock by default: ARGS="--mode live")
	$(PY) eval/fraud_hard.py $(ARGS)

data:            ## download VehiDE (+ optional fraud CSV); needs your own ~/.kaggle/kaggle.json
	bash scripts/download_data.sh

reset:           ## wipe demo data through the API
	curl -s -X POST $(URL)/api/demo/reset; echo
