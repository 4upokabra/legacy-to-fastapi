.PHONY: up down test lint golden shadow canary new rollback reconcile rehearsal

up:
	docker compose up -d --build

down:
	docker compose down -v

test:
	pytest -q

lint:
	ruff check .
	ruff format --check .
	mypy ratings

# Regenerate the golden master from the legacy Perl code
golden:
	python scripts/make_inputs.py > tests/golden/inputs.json
	perl legacy/bin/golden.pl < tests/golden/inputs.json > tests/golden/outputs.json

shadow:
	./scripts/switch.sh shadow

canary:
	./scripts/switch.sh $(or $(PERCENT),10)

new:
	./scripts/switch.sh new

# The rollback is one command and takes about a second
rollback:
	./scripts/switch.sh legacy

reconcile:
	python scripts/reconcile.py

rehearsal:
	./scripts/rehearsal.sh
