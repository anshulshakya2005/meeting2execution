r"""
Evaluation benchmark for Meeting2Execution.

Measures:
1. Duplicate detection Precision, Recall, F1, and optimal similarity metrics (offline, fast, deterministic)
2. Embedding latency (avg / p50 / p95 ms)
3. Ambiguity check accuracy on labeled tasks
4. Optional live LLM Extraction F1 (tasks & decisions) + end-to-end analysis latency (`--live-llm`)

Run from repository root:
    .\backend\.venv\Scripts\python.exe eval/run_eval.py
    .\backend\.venv\Scripts\python.exe eval/run_eval.py --live-llm
"""

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.services.ambiguity_service import analyze_task_ambiguity
from backend.services.duplicate_service import BORDERLINE_DUPLICATE_THRESHOLD
from backend.services.embedding_service import cosine_similarity, embed_text

DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"
REPORT_PATH = Path(__file__).resolve().parent / "REPORT.md"


def _prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


def _match_count(predicted: list[str], expected: list[str], threshold: float = 0.65) -> int:
    if not predicted or not expected:
        return 0
    pred_vecs = [embed_text(p) for p in predicted]
    exp_vecs = [embed_text(e) for e in expected]
    used_pred: set[int] = set()
    matched = 0
    for ev in exp_vecs:
        best_idx = None
        best_sim = 0.0
        for pi, pv in enumerate(pred_vecs):
            if pi in used_pred:
                continue
            sim = cosine_similarity(ev, pv)
            if sim > best_sim:
                best_sim = sim
                best_idx = pi
        if best_idx is not None and best_sim >= threshold:
            used_pred.add(best_idx)
            matched += 1
    return matched


async def run_evaluation(live_llm: bool = False) -> None:
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))

    # 1. Duplicate Detection & Embedding Latency
    embed_latencies_ms: list[float] = []
    tp = fp = fn = tn = 0
    pair_details: list[dict] = []

    # Warm-up once so model load doesn't skew latency metrics
    _ = embed_text("warmup query")

    for pair in dataset["duplicate_pairs"]:
        t0 = time.perf_counter()
        va = embed_text(pair["a"])
        embed_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        t1 = time.perf_counter()
        vb = embed_text(pair["b"])
        embed_latencies_ms.append((time.perf_counter() - t1) * 1000.0)

        sim = cosine_similarity(va, vb)
        pred = sim >= BORDERLINE_DUPLICATE_THRESHOLD
        gold = bool(pair["is_duplicate"])

        if pred and gold:
            tp += 1
        elif pred and not gold:
            fp += 1
        elif not pred and gold:
            fn += 1
        else:
            tn += 1

        pair_details.append(
            {"a": pair["a"], "b": pair["b"], "similarity": round(sim, 4), "gold": gold, "pred": pred}
        )

    dup_metrics = _prf(tp, fp, fn)
    dup_metrics["tn"] = tn
    dup_metrics["threshold"] = BORDERLINE_DUPLICATE_THRESHOLD

    # 2. Ambiguity Detection Metrics (deterministic baseline)
    amb_tp = amb_fp = amb_fn = amb_tn = 0
    for meeting in dataset["meetings"]:
        for t in meeting["expected_tasks"]:
            res = analyze_task_ambiguity(
                title=t["title"],
                description=t["title"],
                assignee=t.get("assignee"),
                deadline=t.get("deadline"),
                evidence=meeting["transcript"],
            )
            pred = bool(res["is_ambiguous"])
            gold = bool(t["is_ambiguous"])
            if pred and gold:
                amb_tp += 1
            elif pred and not gold:
                amb_fp += 1
            elif not pred and gold:
                amb_fn += 1
            else:
                amb_tn += 1
    amb_metrics = _prf(amb_tp, amb_fp, amb_fn)

    # 3. Optional Live LLM Extraction F1 & Latency
    task_ext_metrics = None
    dec_ext_metrics = None
    llm_latencies_ms: list[float] = []

    if live_llm:
        from backend.services.llm_service import analyze_transcript

        t_tp = t_fp = t_fn = 0
        d_tp = d_fp = d_fn = 0
        for meeting in dataset["meetings"]:
            start = time.perf_counter()
            analysis = await analyze_transcript(meeting["transcript"])
            llm_latencies_ms.append((time.perf_counter() - start) * 1000.0)

            pred_tasks = [a.title for a in analysis.action_items]
            exp_tasks = [t["title"] for t in meeting["expected_tasks"]]
            mt = _match_count(pred_tasks, exp_tasks, threshold=0.65)
            t_tp += mt
            t_fp += max(0, len(pred_tasks) - mt)
            t_fn += max(0, len(exp_tasks) - mt)

            pred_decs = [d.decision_text for d in analysis.decisions]
            exp_decs = meeting["expected_decisions"]
            md = _match_count(pred_decs, exp_decs, threshold=0.65)
            d_tp += md
            d_fp += max(0, len(pred_decs) - md)
            d_fn += max(0, len(exp_decs) - md)

        task_ext_metrics = _prf(t_tp, t_fp, t_fn)
        dec_ext_metrics = _prf(d_tp, d_fp, d_fn)

    embed_stats = {
        "count": len(embed_latencies_ms),
        "avg_ms": round(statistics.mean(embed_latencies_ms), 2),
        "p50_ms": _percentile(embed_latencies_ms, 50),
        "p95_ms": _percentile(embed_latencies_ms, 95),
    }

    report_lines = [
        "# Meeting2Execution Evaluation Report",
        "",
        f"- Dataset: `eval/dataset.json` ({len(dataset['meetings'])} meetings, {len(dataset['duplicate_pairs'])} duplicate pairs)",
        f"- Mode: `{'live-llm' if live_llm else 'offline-embeddings'}`",
        "",
        "## Duplicate Detection",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Threshold (cosine) | `{dup_metrics['threshold']}` |",
        f"| Precision | `{dup_metrics['precision']}` |",
        f"| Recall | `{dup_metrics['recall']}` |",
        f"| **F1 Score** | **`{dup_metrics['f1']}`** |",
        f"| TP / FP / FN / TN | `{tp} / {fp} / {fn} / {tn}` |",
        "",
        "## Ambiguity Detection (Deterministic Baseline)",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Precision | `{amb_metrics['precision']}` |",
        f"| Recall | `{amb_metrics['recall']}` |",
        f"| **F1 Score** | **`{amb_metrics['f1']}`** |",
        "",
    ]

    if task_ext_metrics and dec_ext_metrics:
        report_lines.extend(
            [
                "## LLM Extraction Quality",
                "",
                "| Entity | Precision | Recall | F1 |",
                "| :--- | ---: | ---: | ---: |",
                f"| Action Items | `{task_ext_metrics['precision']}` | `{task_ext_metrics['recall']}` | **`{task_ext_metrics['f1']}`** |",
                f"| Decisions | `{dec_ext_metrics['precision']}` | `{dec_ext_metrics['recall']}` | **`{dec_ext_metrics['f1']}`** |",
                "",
            ]
        )

    report_lines.extend(
        [
            "## Latency",
            "",
            "| Stage | Avg (ms) | P50 (ms) | P95 (ms) |",
            "| :--- | ---: | ---: | ---: |",
            f"| Embedding (`fastembed`, 384d) | `{embed_stats['avg_ms']}` | `{embed_stats['p50_ms']}` | `{embed_stats['p95_ms']}` |",
        ]
    )
    if llm_latencies_ms:
        report_lines.append(
            f"| LLM Analysis (Groq) | `{round(statistics.mean(llm_latencies_ms), 1)}` | `{_percentile(llm_latencies_ms, 50)}` | `{_percentile(llm_latencies_ms, 95)}` |"
        )

    report_lines.extend(["", "## Pairwise Duplicate Scores", ""])
    for d in pair_details:
        status = "PASS" if d["pred"] == d["gold"] else "MISS"
        report_lines.append(
            f"- **{status}** (`sim={d['similarity']}`, gold=`{d['gold']}`, pred=`{d['pred']}`): \"{d['a']}\" vs \"{d['b']}\""
        )

    REPORT_PATH.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print("\n".join(report_lines))
    print(f"\nSaved report to {REPORT_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-llm", action="store_true", help="Also evaluate live Groq extraction F1 & latency.")
    args = parser.parse_args()
    asyncio.run(run_evaluation(live_llm=args.live_llm))
