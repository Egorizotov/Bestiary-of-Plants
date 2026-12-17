"""Run the reproducible BM25 course benchmark and save per-query metrics."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import Settings
from backend.app.service import PlantKnowledgeService


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", type=Path, default=ROOT / "data" / "benchmark.json")
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "retrieval" / "benchmark-results.json")
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()
    if args.k < 1:
        parser.error("--k must be >= 1")

    benchmark = json.loads(args.benchmark.read_text(encoding="utf-8"))
    settings = Settings.from_env()
    service = PlantKnowledgeService(settings)
    k = max(1, min(args.k, 10))
    answerable = []
    trap_scores = []
    report = []

    for case in benchmark["cases"]:
        query = str(case["query"])
        hits = service.search(query, k)
        ranked_ids = list(dict.fromkeys(item["document_id"] for item in hits))[:k]
        expected = list(case.get("expected_doc_ids", []))
        expected_set = set(expected)
        found = [doc_id for doc_id in ranked_ids if doc_id in expected_set]
        should_abstain = bool(case.get("should_abstain", not expected))

        if should_abstain:
            # Explicitly disable the model: always exercise the actual service
            # abstention path, regardless of the operator's .env configuration.
            abstention_result = service.ask(query, limit=k, agentic=False, use_llm=False)
            abstention_correct = abstention_result.get("status") == "insufficient_data"
            abstention_method = "service_insufficient_data_status"
            trap_scores.append(float(abstention_correct))
            row = {
                "query_id": case["query_id"], "query": query,
                "type": "trap", "ranked_doc_ids": ranked_ids,
                "expected_doc_ids": [], "abstention_correct": abstention_correct,
                "abstention_method": abstention_method,
                "answer_accuracy": None,
            }
        else:
            recall = len(found) / len(expected_set) if expected_set else 0.0
            precision = len(found) / k
            first_relevant_rank = next(
                (rank for rank, doc_id in enumerate(ranked_ids, start=1)
                 if doc_id in expected_set), None
            )
            reciprocal_rank = 1 / first_relevant_rank if first_relevant_rank else 0.0
            answerable.append({"recall": recall, "precision": precision,
                               "reciprocal_rank": reciprocal_rank})
            row = {
                "query_id": case["query_id"], "query": query,
                "type": "answerable", "ranked_doc_ids": ranked_ids,
                "expected_doc_ids": expected,
                f"recall_at_{k}": round(recall, 4),
                f"precision_at_{k}": round(precision, 4),
                f"reciprocal_rank_at_{k}": round(reciprocal_rank, 4),
                "expected_answer": case.get("expected_answer"),
                "answer_accuracy": None,
                "answer_accuracy_note": "Not measured: this benchmark disables the LLM and does not include independent human grading.",
            }
        report.append(row)

    summary = {
        "benchmark_version": benchmark.get("version"),
        "retrieval": "standalone_bm25",
        "corpus": service.stats(),
        "documents": len(service.documents),
        "queries": len(benchmark["cases"]),
        "answerable_queries": len(answerable),
        "trap_queries": len(trap_scores),
        "relevance_annotation_status": benchmark.get("annotation_status", "unspecified"),
        "annotation_note": benchmark.get("annotation_note"),
        "k": k,
        f"recall_at_{k}": round(mean(x["recall"] for x in answerable), 4) if answerable else None,
        f"precision_at_{k}": round(mean(x["precision"] for x in answerable), 4) if answerable else None,
        f"mrr_at_{k}": round(mean(x["reciprocal_rank"] for x in answerable), 4) if answerable else None,
        "answer_accuracy": None,
        "answer_accuracy_status": "not_measured_no_live_llm_or_human_grading",
        "correct_abstention_rate": round(mean(trap_scores), 4) if trap_scores else None,
        "notes": [
            "Для каждого из 10 ответных запросов заданы 3 черновых релевантных ID; разметка требует подтверждения команды.",
            "Пять trap-запросов не должны получать содержательный ответ из корпуса.",
            "Answer accuracy намеренно не рассчитывается: генеративная модель отключена в benchmark, а ручная оценка ответов не проводилась.",
            "BM25 scores являются сигналами ранжирования, а не вероятностями корректности.",
        ],
        "cases": report,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
