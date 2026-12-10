"""Склеить summary.csv из нескольких results_dir в один файл.

Использование:
    uv run python eval/merge_summary.py \\
        eval/results/live-deepseek \\
        eval/results/live-qwen \\
        eval/results/live-mimo \\
        --out eval/results/summary-t36.csv

Выводит таблицу средних по (model, scenario) для entity_f1 и relation_f1,
и показывает, пройдены ли пороги протокола (entity_f1 >= 0.70, relation_f1 >= 0.60).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ENTITY_F1_THRESHOLD = 0.70
RELATION_F1_THRESHOLD = 0.60


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dirs", nargs="+", type=Path, help="каталоги с summary.csv")
    parser.add_argument("--out", type=Path, default=None, help="путь для общего CSV")
    args = parser.parse_args()

    frames: list[pd.DataFrame] = []
    for d in args.dirs:
        f = d / "summary.csv"
        if not f.is_file():
            print(f"[skip] нет файла: {f}", file=sys.stderr)
            continue
        df = pd.read_csv(f)
        frames.append(df)
        print(f"[ok]   {f}  ({len(df)} строк)")

    if not frames:
        print("нет данных для склейки", file=sys.stderr)
        return 1

    merged = pd.concat(frames, ignore_index=True)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        merged.to_csv(args.out, index=False)
        print(f"\nЗаписано: {args.out}  ({len(merged)} строк)")

    # Агрегат по (model, scenario)
    agg_cols = [c for c in ("entity_f1", "relation_f1") if c in merged.columns]
    if agg_cols:
        pivot = (
            merged.groupby(["model", "scenario"])[agg_cols]
            .mean()
            .round(4)
        )
        print("\n=== Среднее по (model, scenario) ===")
        print(pivot.to_string())

        # Проверка порогов по S1 (единственный сценарий с gold-сущностями/связями)
        s1 = merged[merged["scenario"] == "S1"]
        if not s1.empty:
            print("\n=== Пороги протокола (S1) ===")
            by_model = s1.groupby("model")[agg_cols].mean().round(4)
            passed = True
            for model, row in by_model.iterrows():
                ef = row.get("entity_f1", float("nan"))
                rf = row.get("relation_f1", float("nan"))
                ef_ok = ef >= ENTITY_F1_THRESHOLD
                rf_ok = rf >= RELATION_F1_THRESHOLD
                status = "✓" if (ef_ok and rf_ok) else "✗"
                print(
                    f"  {status} {model:20}  entity_f1={ef:.4f} (>={ENTITY_F1_THRESHOLD})  "
                    f"relation_f1={rf:.4f} (>={RELATION_F1_THRESHOLD})"
                )
                if not (ef_ok and rf_ok):
                    passed = False
            print()
            print("Пороги: ПРОЙДЕНЫ" if passed else "Пороги: НЕ ПРОЙДЕНЫ")
            return 0 if passed else 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
