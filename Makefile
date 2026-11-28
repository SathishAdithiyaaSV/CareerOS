.PHONY: infra-up infra-down api worker frontend migrate test

infra-up:
	docker compose up -d postgres redis

infra-down:
	docker compose down

api:
	uvicorn app.main:app --app-dir backend --reload

worker:
	PYTHONPATH=backend celery -A app.workers.celery_app:celery_app worker --loglevel=INFO

frontend:
	cd frontend && npm run dev

migrate:
	alembic upgrade head

test:
	python3 -m pytest
