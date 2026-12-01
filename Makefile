.PHONY: setup test test-backend test-frontend eval db run-api run-web

PY ?= .venv/bin/python

setup:  ## create the virtualenv and install backend + frontend dependencies
	python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
	cd frontend && npm install

test: test-backend test-frontend  ## everything

test-backend:
	$(PY) -m pytest -q

test-frontend:
	cd frontend && npx tsc --noEmit && npx vitest run

eval:  ## regenerate the three evaluation reports in docs/
	$(PY) scripts/evaluate_engine.py
	$(PY) scripts/evaluate_readiness.py
	$(PY) scripts/evaluate_reliability.py

db:  ## start PostgreSQL in Docker, then: alembic upgrade head
	docker compose up -d db

run-api:
	.venv/bin/uvicorn app.main:app --reload

run-web:
	cd frontend && npm run dev
