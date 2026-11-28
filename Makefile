.PHONY: infra-up infra-down api test

infra-up:
	docker compose up -d postgres redis

infra-down:
	docker compose down

api:
	uvicorn app.main:app --app-dir backend --reload

test:
	python3 -m pytest
