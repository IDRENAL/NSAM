COMPOSE := docker compose
COMPOSE_DEV := docker compose -f docker-compose.yml -f docker-compose.dev.yml

.PHONY: up dev down stop logs build rebuild migrate revision test shell psql redis-cli

up:
	$(COMPOSE) up -d

dev:
	$(COMPOSE_DEV) up -d

down:
	$(COMPOSE) down

stop:
	$(COMPOSE) stop

logs:
	$(COMPOSE) logs -f

build:
	$(COMPOSE) build

rebuild:
	$(COMPOSE) build --no-cache

migrate:
	$(COMPOSE) exec app alembic upgrade head

revision:
	@test -n "$(m)" || (echo "Usage: make revision m='message'" && exit 1)
	$(COMPOSE) exec app alembic revision --autogenerate -m "$(m)"

test:
	$(COMPOSE_DEV) exec app pytest

shell:
	$(COMPOSE) exec app /bin/bash

psql:
	$(COMPOSE) exec db psql -U $${POSTGRES_USER:-nsam} -d $${POSTGRES_DB:-nsam}

redis-cli:
	$(COMPOSE) exec redis redis-cli
