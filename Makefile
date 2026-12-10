.DEFAULT_GOAL := help
COMPOSE := docker compose -f compose.yaml

.PHONY: help up build rebuild stop restart down remove status logs check update rollback-images

help: ## List available commands
	@awk 'BEGIN {FS = ":.*## "} /^[a-z-]+:.*## / {printf "  make %-16s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

up: ## Start the local stack and wait for healthy services
	$(COMPOSE) up -d --wait

build: ## Build local images without starting containers
	$(COMPOSE) build

rebuild: ## Build images and start the local stack with the latest code and .env
	$(COMPOSE) up --build -d --wait

stop: ## Stop the local stack and keep its containers
	$(COMPOSE) stop

restart: ## Restart the local backend, worker and web services
	$(COMPOSE) restart backend worker web

down: ## Remove local containers and networks, keeping database and backup volumes
	$(COMPOSE) down

remove: down ## Alias for make down

status: ## Show local containers, including stopped services
	$(COMPOSE) ps --all

logs: ## Follow recent local logs, optionally with SERVICE=worker
	$(COMPOSE) logs --tail=100 --follow $(SERVICE)

check: ## Validate local Compose configuration without printing secrets
	$(COMPOSE) config --quiet

update: ## Update the OCI deployment using its backup and migration workflow
	./scripts/deploy-oci.sh --update

rollback-images: ## Restore the previous compatible OCI images
	./scripts/deploy-oci.sh --rollback-images
