.PHONY: test backend-test frontend-test build up down

test: backend-test frontend-test

backend-test:
	docker compose run --rm backend pytest -q -p no:cacheprovider

frontend-test:
	docker compose build frontend

build:
	docker compose build

up:
	docker compose up --build -d --wait

down:
	docker compose down
