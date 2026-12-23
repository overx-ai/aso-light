.PHONY: dev-backend dev-frontend dev db-up db-down migrate migration install-backend install-frontend install sync-daily install-sync uninstall-sync

SYNC_PLIST := ai.overx.aso-sync.plist
SYNC_AGENT := $(HOME)/Library/LaunchAgents/$(SYNC_PLIST)
SYNC_LOG := $(HOME)/Library/Logs/aso-sync.log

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

sync-daily:
	cd backend && uv run python -m app.jobs.daily_sync

install-sync:
	@command -v uv >/dev/null || { echo "uv is not installed"; exit 1; }
	mkdir -p "$(HOME)/Library/LaunchAgents" "$(HOME)/Library/Logs"
	cp "ops/$(SYNC_PLIST)" "$(SYNC_AGENT)"
	plutil -remove ProgramArguments.0 "$(SYNC_AGENT)"
	plutil -insert ProgramArguments.0 -string "$$(command -v uv)" "$(SYNC_AGENT)"
	plutil -replace WorkingDirectory -string "$(CURDIR)/backend" "$(SYNC_AGENT)"
	plutil -replace StandardOutPath -string "$(SYNC_LOG)" "$(SYNC_AGENT)"
	plutil -replace StandardErrorPath -string "$(SYNC_LOG)" "$(SYNC_AGENT)"
	-launchctl unload "$(SYNC_AGENT)" 2>/dev/null
	launchctl load "$(SYNC_AGENT)"
	@# load exits with 0 even when launchd refuses the job
	@launchctl list "$(SYNC_PLIST:.plist=)" >/dev/null || { echo "launchd did not load the job"; exit 1; }

uninstall-sync:
	-launchctl unload "$(SYNC_AGENT)"
	rm -f "$(SYNC_AGENT)"
