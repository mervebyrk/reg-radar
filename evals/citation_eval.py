"""Automated Citation Verification & Hallucination Shield evaluation suite.

Run:
    python -m evals.citation_eval
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from reg_radar.models import GazetteIssue, VerificationStatus
from reg_radar.rag.guardrails import (
    verify_quote_against_text,
    verify_source_ref_against_issue,
)

DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"


def run_citation_eval(dataset_path: Path = DATASET_PATH) -> dict:
    """Evaluate deterministic citation verification accuracy, precision, recall, and F1."""
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    issue = GazetteIssue(
        issue_date=date.fromisoformat(raw["issue_date"]),
        issue_number=raw["issue_number"],
        entries=[],
    )

    tp = fp = tn = fn = 0
    details: list[dict] = []

    for case in raw["cases"]:
        quote_res = verify_quote_against_text(case["quote"], case["source_text"])
        ref_ok, ref_warn = verify_source_ref_against_issue(case["source_ref"], issue)

        predicted_verified = (
            quote_res.status in {VerificationStatus.VERIFIED_EXACT, VerificationStatus.VERIFIED_FUZZY}
            and ref_ok
        )
        expected = bool(case["expected_verified"])

        if expected and predicted_verified:
            tp += 1
        elif not expected and predicted_verified:
            fp += 1
        elif not expected and not predicted_verified:
            tn += 1
        else:
            fn += 1

        details.append(
            {
                "id": case["id"],
                "category": case["category"],
                "expected": expected,
                "predicted": predicted_verified,
                "passed": expected == predicted_verified,
                "status": quote_res.status.value,
                "score": quote_res.match_score,
                "ref_ok": ref_ok,
                "warning": ref_warn or quote_res.warning,
            }
        )

    total = len(raw["cases"])
    accuracy = (tp + tn) / total if total else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    hallucination_catch_rate = tn / (tn + fp) if (tn + fp) else 0.0

    return {
        "total_cases": total,
        "passed": tp + tn,
        "failed": fp + fn,
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "hallucination_catch_rate": round(hallucination_catch_rate, 4),
        "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "details": details,
    }


def main() -> int:
    metrics = run_citation_eval()
    print("=== RegRadar Citation Verification Eval ===")
    print(f"Cases Passed             : {metrics['passed']}/{metrics['total_cases']}")
    print(f"Accuracy                 : {metrics['accuracy']:.1%}")
    print(f"Precision                : {metrics['precision']:.1%}")
    print(f"Recall                   : {metrics['recall']:.1%}")
    print(f"F1 Score                 : {metrics['f1']:.1%}")
    print(f"Hallucination Catch Rate : {metrics['hallucination_catch_rate']:.1%}")

    failures = [d for d in metrics["details"] if not d["passed"]]
    if failures:
        print("\nFailed cases:")
        for fail in failures:
            print(f"  - {fail['id']}: expected={fail['expected']} got={fail['predicted']} ({fail['warning']})")
        return 1

    print("\nAll citation guardrail benchmark cases passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
