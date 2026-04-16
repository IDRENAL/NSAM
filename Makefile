.PHONY: up down logs migrate test shell

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f

migrate:
	docker compose exec app alembic upgrade head

test:
	docker compose exec app pytest

shell:
	docker compose exec app /bin/bash
