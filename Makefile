.PHONY: gates test eval

gates:
	uv run ruff check
	uv run ruff format --check
	uv run mypy
	uv run lint-imports

test:
	uv run pytest --cov --cov-report=term

# Search quality on the sample memory, with the real embedding model.
eval:
	uv run pytest -m evaluation -s
