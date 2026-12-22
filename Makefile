.PHONY: gates test

gates:
	uv run ruff check
	uv run ruff format --check
	uv run mypy
	uv run lint-imports

test:
	uv run pytest --cov --cov-report=term
