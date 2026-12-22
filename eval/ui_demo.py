"""Подготовить независимый офлайн-снимок и открыть его в Streamlit."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from agent import assess, explain
from agent.build import build_scenario
from agent.llm.client import RecordedClient
from agent.settings import Settings


def demo_explanations(scenario: str) -> Path:
    """Демо-ответы S2 не участвуют в измерениях eval."""
    root = Path(__file__).resolve().parents[1]
    base = "ui/fixtures" if scenario == "S2" else "data/fixtures/llm"
    return root / base / explain.PROMPT_VERSION / scenario


def prepare(scenario: str, out: Path) -> None:
    corpus = Path("data/scenarios") / scenario
    fixtures = Path("data/fixtures/llm")
    settings = Settings(
        llm_backend="recorded",
        extractor_model="recorded",
        explainer_model="recorded",
        prompt_version="v1",
        fixtures_dir=fixtures,
        graph_dir=out,
        runs_dir=out,
    )
    result = build_scenario(
        corpus,
        settings,
        RecordedClient(fixtures / "extract-v1" / scenario, prompt_version="extract-v1"),
    )
    args = ["--scenario", scenario, "--graph", str(result.graph_path), "--out"]
    if assess.main([*args, str(out / "assess.json")]):
        raise SystemExit("Ошибка оценки")
    if demo_explanations(scenario).is_dir() and explain.main(
        [*args, str(out / "explain.json"), "--fixtures", str(demo_explanations(scenario))]
    ):
        raise SystemExit("Ошибка объяснения")


if __name__ == "__main__":
    scenario = sys.argv[1]
    if scenario not in {"S1", "S2", "S3", "S9"}:
        raise SystemExit("Выберите S1, S2, S3 или S9")
    with TemporaryDirectory(prefix="infosec-ui-") as folder:
        for key in ("S2", "S3", "S1", "S9"):
            prepare(key, Path(folder) / key)
        env = dict(os.environ, UI_SNAPSHOT=folder, UI_SCENARIO=scenario)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                "ui/app.py",
                "--server.address=127.0.0.1",
                "--server.headless=true",
                "--browser.gatherUsageStats=false",
            ],
            env=env,
            check=True,
        )
