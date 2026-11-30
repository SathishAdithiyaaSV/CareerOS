.PHONY: infra-up infra-down api worker scheduler frontend migrate compiler-image test

infra-up:
	docker compose up -d postgres redis

infra-down:
	docker compose down

api:
	uvicorn app.main:app --app-dir src/backend --reload

worker:
	PYTHONPATH=src/backend celery -A app.workers.celery_app:celery_app worker --loglevel=INFO

scheduler:
	mkdir -p data
	PYTHONPATH=src/backend celery -A app.workers.celery_app:celery_app beat --loglevel=INFO --schedule=data/celerybeat-schedule

frontend:
	cd src/frontend && npm run dev

migrate:
	alembic upgrade head

compiler-image:
	docker build -f infra/docker/resume.Dockerfile -t careeros-resume-compiler:local .

test:
	python3 -m pytest
