.PHONY: install train run test lint

install:
	pip install -e ".[dev]"

train:
	sentinel train --n-customers 3000 --days 60 --seed 42

run:
	uvicorn sentinel.api:get_app --factory --reload

test:
	pytest -q

lint:
	ruff check src tests
