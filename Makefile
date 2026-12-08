S ?= S2

.PHONY: setup test lint fmt graph assess eval ui clean

setup:
	uv sync

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff format .
	uv run ruff check --fix .

graph:
	uv run python -m agent.build --scenario $(S)

assess:
	uv run python -m agent.assess --scenario $(S)

eval:
	uv run python -m eval.harness --config eval/configs/default.yaml

ui:
	uv run streamlit run ui/app.py

clean:
	rm -rf data/graph/*.ttl eval/results/*.json
