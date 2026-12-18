# `make` различает регистр: строчное `s=` принимаем, но подсказываем верное имя.
ifneq ($(s),)
$(warning переменная называется S, а не s: make ... S=$(s))
S := $(shell printf '%s' $(s) | tr '[:lower:]' '[:upper:]')
endif
S ?= S2
R ?=
# `make graph` по умолчанию идёт по записанным ответам (без сети и ключей).
# Живой прогон: `make graph S=S2 OFFLINE=`.
OFFLINE ?= --offline
# Живой прогон записывает ответы фикстурами: `make graph S=S2 OFFLINE= RECORD=1`,
# иначе результат живого измерения не воспроизводится (кэш в .gitignore).
RECORD ?=

.PHONY: setup test lint fmt graph assess explain demo eval eval-live ui clean

setup:
	uv sync

test:
	uv run pytest

# Живой слой (`@pytest.mark.llm`) в `make test` не входит и запускается явно: отбор по
# маркеру плюс флаг `--live`, иначе прогон начал бы дёргать модель и тратить деньги.
# Ключи живых моделей — см. шапку eval/configs/models.yaml (docs/09, Т17).
eval-live:
	uv run pytest -m llm --live

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff format .
	uv run ruff check --fix .

graph:
	uv run python -m agent.build --scenario $(S) $(OFFLINE) $(if $(RECORD),--record,)

assess:
	uv run python -m agent.assess --scenario $(S) $(if $(R),--only-rule $(R),)

eval:
	uv run python -m eval.harness --config eval/configs/default.yaml

demo:
	uv run python -m agent.build --scenario $(S) $(OFFLINE) $(if $(RECORD),--record,)
	uv run python -m agent.assess --scenario $(S)
	uv run python -m agent.explain --scenario $(S)

explain:
	uv run python -m agent.explain --scenario $(S)

ui:
	uv run streamlit run ui/app.py

clean:
	rm -rf data/graph/*.ttl eval/results/*/ eval/results/*.json
