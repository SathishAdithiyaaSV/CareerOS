.PHONY: infra-up infra-down api migrate test

infra-up:
	docker compose up -d postgres redis

infra-down:
	docker compose down

api:
	uvicorn app.main:app --app-dir backend --reload

migrate:
	alembic upgrade head

test:
	python3 -m pytest
