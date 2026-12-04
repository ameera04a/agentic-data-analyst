import json
from pathlib import Path

from agentic_data_analyst.sql_evaluator import evaluate_agent


def main() -> None:
    print("Starting SQL agent evaluation...\n")

    report = evaluate_agent()

    print("\nSQL AGENT EVALUATION")
    print("-" * 40)

    print("Total cases:", report["total_cases"])

    print(
        "Execution success:",
        f"{report['execution_success_rate']:.1%}",
    )

    print(
        "Result accuracy:",
        f"{report['result_accuracy']:.1%}",
    )

    print(
        "Retry rate:",
        f"{report['retry_rate']:.1%}",
    )

    print(
        "Average latency:",
        f"{report['average_latency_seconds']:.2f}s",
    )

    print("\nPER-QUESTION RESULTS")
    print("-" * 40)

    for case in report["cases"]:
        status = "PASS" if case["correct"] else "FAIL"

        print(
            f"{case['id']}: {status} "
            f"({case['latency_seconds']:.2f}s)"
        )

        if case["error"]:
            print("  Error:", case["error"])

    report_path = (
        Path(__file__).resolve().parents[1]
        / "reports"
        / "sql_evaluation.json"
    )

    report_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    report_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print(f"\nReport saved to: {report_path}")


if __name__ == "__main__":
    main()