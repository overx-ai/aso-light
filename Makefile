.PHONY: dev-backend dev-frontend dev db-up db-down migrate migration install-backend install-frontend install

dev-backend:
	cd backend && uv run uvicorn app.main:app --reload --port 8002

dev-frontend:
	cd frontend && npm run dev

dev:
	$(MAKE) dev-backend & $(MAKE) dev-frontend & wait

db-up:
	docker-compose up -d

db-down:
	docker-compose down

migrate:
	cd backend && uv run alembic upgrade head

migration:
	cd backend && uv run alembic revision --autogenerate -m "$(msg)"

install-backend:
	cd backend && uv sync

install-frontend:
	cd frontend && npm install

install: install-backend install-frontend
