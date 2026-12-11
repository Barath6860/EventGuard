"""Measure and chart saved Milestone 16 observations without changing experiment labels."""

import argparse
from datetime import datetime
from html import escape
import json
from math import ceil
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd

from backend.ml.anomaly_model import classification_metrics
from backend.ml.evaluate import BASELINE_FEATURES, baseline_predictions
from backend.ml.metrics import FEATURE_COLUMNS


COLORS = ["#18866e", "#2f68a7", "#c26821", "#9055a2", "#d25663"]
INK = "#172734"
MUTED = "#415769"
GRID = "#dde6e9"


def read(folder, filename):
    return json.loads((folder / filename).read_text(encoding="utf-8"))


def stamp(value):
    return datetime.fromisoformat(value)


def seconds(later, earlier):
    return (stamp(later) - stamp(earlier)).total_seconds()


def p95(values):
    return sorted(values)[ceil(.95 * len(values)) - 1] if values else None


def workload(case):
    attempts = case["attempts"]
    deliveries = [row for row in attempts if row["outcome"] == "DELIVERED"]
    waiting = [1000 * seconds(row["started_at"], row["created_at"]) for row in deliveries]
    completion = [1000 * seconds(row["finished_at"], row["created_at"]) for row in deliveries]
    successful_http = [row["duration_ms"] for row in deliveries]
    intake = [row["intake_ms"] for row in case["requests"]]
    count = len(intake)
    finish = max(row["finished_at"] for row in attempts)
    begin = min(row["created_at"] for row in attempts)
    delivery_seconds = seconds(finish, begin)
    processing_seconds = seconds(finish, min(row["started_at"] for row in attempts))
    return {
        "source": case["source"], "scenario": case["scenario"], "concurrency": case["concurrency"],
        "submitted": count, "accepted": sum(row["intake_status"] == 202 for row in case["requests"]),
        "delivered": len(deliveries), "failed": count - len(deliveries), "attempts": len(attempts),
        "success_rate": len(deliveries) / count, "orders": case["business"]["orders"],
        "receipts": case["business"]["receipts"], "intake_median_ms": median(intake), "intake_p95_ms": p95(intake),
        "http_median_ms": median(successful_http) if successful_http else None, "http_p95_ms": p95(successful_http),
        "queue_wait_median_ms": median(waiting) if waiting else None, "queue_wait_p95_ms": p95(waiting),
        "completion_median_ms": median(completion) if completion else None, "completion_p95_ms": p95(completion),
        "acceptance_per_s": count / case["acceptance_seconds"] if case["acceptance_seconds"] else None,
        "completed_per_s": count / delivery_seconds, "worker_completion_per_s": count / processing_seconds,
        "peak_outstanding_observed": max((row["pending"] + row["in_progress"] + row["scheduled"]
                                          for row in case["backlog"]), default=None),
    }


def window_rows(cases, limits):
    output = []
    for case in cases:
        windows = case["windows"]
        onset = next((item.get("onset") for item in case["requests"] if item.get("onset")), None)
        for window in windows:
            values = {key: window[key] for key in FEATURE_COLUMNS}
            eligible = (window["attempt_count"] >= 5 and len(windows) == 1 and window["isolated"]
                        and window["score"] is not None)
            baseline = bool(baseline_predictions(np.array([[values[k] for k in FEATURE_COLUMNS]]), limits)[0]) if eligible else None
            detected = window["first_detected_at"]
            output.append({
                "source": case["source"], "scenario": case["scenario"], "window_start": window["window_start"],
                "window_end": window["window_end"], **values, "abandoned_count": window["abandoned_count"],
                "eligible_for_evaluation": eligible, "isolated": window["isolated"],
                "expected_anomaly": case["expected_anomaly"], "forest_anomaly": window["is_anomaly"],
                "baseline_anomaly": baseline, "score": window["score"], "threshold": window["threshold"],
                "active_alert": window["alert_active"], "detected_at": detected,
                "close_to_alert_s": seconds(detected, window["window_end"]) if detected else None,
                "onset_to_alert_s": seconds(detected, onset) if detected and onset else None,
                "score_id": window["score_id"],
            })
    return output


def timing(rows, name, kind):
    results = []
    for previous, following in zip(rows, rows[1:]):
        if previous["next_attempt_at"] is None:
            continue
        nominal = min(30, 2 ** (previous["attempt_no"] - 1))
        scheduled = seconds(previous["next_attempt_at"], previous["finished_at"])
        actual = seconds(following["started_at"], previous["finished_at"])
        lateness = seconds(following["started_at"], previous["next_attempt_at"])
        assert lateness >= -.001, (name, previous, following)
        results.append({
            "case": name, "policy": kind, "after_attempt": previous["attempt_no"],
            "nominal_s": nominal, "stored_delay_s": scheduled,
            "jitter_plus_storage_offset_s": scheduled - nominal if kind == "backoff" else None,
            "actual_interval_s": actual, "pickup_lateness_s": lateness,
            "finished_at": previous["finished_at"], "next_attempt_at": previous["next_attempt_at"],
            "actual_started_at": following["started_at"],
        })
    return results


def svg_text(x, y, text, size=14, color=INK, extra=""):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" {extra}>{escape(str(text))}</text>'


def svg(folder, name, title, subtitle, content, height=430):
    header = (f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" viewBox="0 0 1000 {height}" role="img" aria-label="{escape(title, quote=True)}">'
              f'<rect width="1000" height="{height}" rx="12" fill="#f7faf9"/>'
              '<g font-family="Segoe UI, Arial, sans-serif">'
              + svg_text(30, 36, title, 24, extra='font-weight="650"') + svg_text(30, 60, subtitle, 13, MUTED))
    (folder / (name + ".svg")).write_text(header + "".join(content) + "</g></svg>\n", encoding="utf-8")


def bars(folder, name, title, subtitle, labels, series, unit, scale=None):
    limit = scale or max(value for _, values in series for value in values if value is not None) * 1.14 or 1
    left, base, top, right = 77, 344, 105, 955
    span = (right - left) / len(labels)
    width = min(62, (span - 18) / len(series))
    content = []
    for tick in range(5):
        y = base - (base - top) * tick / 4
        content.append(f'<path d="M{left} {y}H{right}" stroke="{GRID}"/>')
        content.append(svg_text(left - 9, y + 4, f"{limit * tick / 4:.2f}".rstrip("0").rstrip("."), 11,
                                MUTED, 'text-anchor="end"'))
    content.append(svg_text(left, top - 11, unit, 12, MUTED))
    for index, label in enumerate(labels):
        centre = left + (index + .5) * span
        content.append(svg_text(centre, base + 20, label, 12, MUTED, 'text-anchor="middle"'))
        for number, (_, values) in enumerate(series):
            value = values[index]
            if value is None:
                continue
            x = centre + (number - len(series) / 2) * width
            height = (base - top) * value / limit
            content.append(f'<rect x="{x+2}" y="{base-height}" width="{width-4}" height="{height}" fill="{COLORS[number]}" rx="2"/>')
    start = left
    for index, (label, _) in enumerate(series):
        content.append(f'<rect x="{start}" y="390" width="13" height="13" fill="{COLORS[index]}" rx="2"/>')
        content.append(svg_text(start + 20, 401, label, 12, MUTED))
        start += min(235, 34 + len(label) * 7)
    svg(folder, name, title, subtitle, content)


def backlog_chart(folder, cases):
    groups = [(case["scenario"], case["backlog"]) for case in cases[:7] if case["backlog"]]
    max_time = max(max(item["elapsed_s"] for item in rows) for _, rows in groups) or 1
    upper = max(item["pending"] + item["in_progress"] + item["scheduled"] for _, rows in groups for item in rows) or 1
    content = []
    for tick in range(5):
        y = 335 - 220 * tick / 4
        content.append(f'<path d="M78 {y}H935" stroke="{GRID}"/>')
        content.append(svg_text(69, y + 5, round(upper * tick / 4), 12, MUTED, 'text-anchor="end"'))
        content.append(svg_text(78 + 857 * tick / 4, 355, f"{max_time * tick / 4:.2f}", 12, MUTED, 'text-anchor="middle"'))
    for index, (label, rows) in enumerate(groups):
        points = " ".join(f'{78 + 857 * row["elapsed_s"] / max_time:.2f},{335 - 220 * (row["pending"] + row["in_progress"] + row["scheduled"]) / upper:.2f}' for row in rows)
        content.append(f'<polyline points="{points}" stroke="{COLORS[index]}" stroke-width="2.25" fill="none"/>')
        content.append(svg_text(82 + index * 230, 401, label.replace("normal_", "").title(), 14, COLORS[index]))
    content.append(svg_text(850, 378, "Elapsed seconds", 12, MUTED))
    svg(folder, "queue-backlog", "Outstanding work during the first burst at each volume",
        "Database samples every ~80–100 ms plus query overhead. Pending, in-progress and scheduled events are added.", content)


def confusion(folder, methods):
    content = []
    for index, (label, result) in enumerate(methods.items()):
        x = 75 + 480 * index
        content.extend([svg_text(x, 105, label, 20), svg_text(x + 56, 140, "Predicted normal", 13, MUTED),
                        svg_text(x + 213, 140, "Predicted abnormal", 13, MUTED)])
        for n, (key, legend) in enumerate((("true_negatives", "TN"), ("false_positives", "FP"),
                                          ("false_negatives", "FN"), ("true_positives", "TP"))):
            left = x + 43 + (n % 2) * 155
            top = 154 + (n // 2) * 88
            value = result[key]
            fill = "#d4f0e8" if n in (0, 3) else "#fae6d7"
            content.append(f'<rect x="{left}" y="{top}" width="146" height="80" rx="6" fill="{fill}"/>')
            content.extend([svg_text(left + 12, top + 22, legend, 12, MUTED), svg_text(left + 12, top + 59, value, 25)])
        content.extend([svg_text(x + 43, 355, "Top row actual normal · Bottom row actual abnormal", 12, MUTED)])
    svg(folder, "confusion-matrices", "Frozen detector comparison", "Only isolated, eligible, independently labelled live windows.", content)


def charts(folder, cases, workloads, windows, results, retry, pool):
    normal = [row for row in workloads if row["scenario"].startswith("normal")]
    labels = ["6 / 1", "20 / 4", "40 / 8"]
    grouped = [[row for row in normal if row["submitted"] == size] for size in (6, 20, 40)]
    values = lambda key: [median(row[key] for row in group) for group in grouped]
    bars(folder, "throughput", "Bounded intake and delivery throughput", "Events submitted / concurrent clients. Medians of two independent runs per workload.",
         labels, [("Intake acceptance", values("acceptance_per_s")), ("End-to-end completion", values("completed_per_s"))], "Events per second")
    bars(folder, "latency", "Latency across normal workloads", "Events submitted / concurrent clients. Median of per-run P95 values.",
         labels, [("Intake API", values("intake_p95_ms")), ("Receiver HTTP", values("http_p95_ms")),
                  ("Queue wait", values("queue_wait_p95_ms")), ("End-to-end", values("completion_p95_ms"))], "Milliseconds")
    backlog_chart(folder, cases)
    persistent = [row for row in retry if row["case"] == "six_automatic"]
    bars(folder, "retry-timing", "Measured exponential backoff and worker pickup",
         "Persistent HTTP 503. Intervals start at completion of the failed attempt. Attempt 1 is included in the budget.",
         [str(row["after_attempt"]) for row in persistent], [
             ("Nominal", [row["nominal_s"] for row in persistent]),
             ("Stored due interval", [row["stored_delay_s"] for row in persistent]),
             ("Actual next start", [row["actual_interval_s"] for row in persistent]),
         ], "Seconds")
    singles = [row for row in retry if row["case"].startswith("temporary-")]
    bars(folder, "first-retry-jitter", "Independent first-retry jitter samples",
         "Each payment saw one HTTP 503. Immediate scheduling below is an offline reference, separate from actual worker runs.",
         [row["case"] for row in singles], [
             ("Immediate reference", [0] * len(singles)), ("Nominal 1 second", [1] * len(singles)),
             ("Stored due interval", [row["stored_delay_s"] for row in singles]),
             ("Actual next start", [row["actual_interval_s"] for row in singles]),
         ], "Seconds")
    reliability = read(folder, "reliability.json")["cases"]
    selected = [("Replay", "pending_start_and_duplicate"), ("HTTP 400", "permanent"),
                ("Persistent 503", "six_automatic"), ("Manual recovery", "manual_after_budget"),
                ("Crash recovery", "crash_reconciled")]
    bars(folder, "business-effects", "Delivery attempts and unique business effects",
         "Real test-database scenarios. Direct duplicate replay HTTP requests are separate from the worker attempt count.",
         [name for name, _ in selected], [
             ("Worker attempts", [len(reliability[key]["attempts"]) for _, key in selected]),
             ("Orders", [reliability[key]["business"]["orders"] for _, key in selected]),
             ("Receipts", [reliability[key]["business"]["receipts"] for _, key in selected]),
         ], "Records")
    for mode in ("fresh", "pooled"):
        item = pool[mode]
        assert item["delivery_samples_ms"]
    bars(folder, "pooling", "Fresh HTTPX clients versus pooled delivery",
         "Local duplicate-safe receiver replay. Equal payloads and observations per arm.",
         ["Cold first", "Median", "P95"], [
             ("Fresh client", [pool["fresh"][key] for key in ("first_delivery_ms", "delivery_median_ms", "p95_ms")]),
             ("Pooled", [pool["pooled"][key] for key in ("first_delivery_ms", "delivery_median_ms", "p95_ms")]),
         ], "Milliseconds")
    confusion(folder, results)
    metrics = ("accuracy", "precision", "recall", "f1")
    bars(folder, "detector-quality", "Accuracy, precision, recall and F1",
         "Frozen Isolation Forest and recalibrated fixed rules on the same fresh live inputs.",
         ["Accuracy", "Precision", "Recall", "F1"], [
             (label, [100 * result[key] for key in metrics]) for label, result in results.items()
         ], "Percent", 105)
    eligible = [row for row in windows if row["eligible_for_evaluation"]]
    bars(folder, "live-window-p95", "P95 by normal and abnormal scenario", "Nearest rank over observed attempts. Two live windows per scenario.",
         [row["scenario"].replace("normal_", "") for row in eligible], [
             ("Normal", [row["p95_latency_ms"] if not row["expected_anomaly"] else None for row in eligible]),
             ("Abnormal", [row["p95_latency_ms"] if row["expected_anomaly"] else None for row in eligible]),
         ], "Milliseconds")
    hits = [row for row in eligible if row["expected_anomaly"] and row["detected_at"]]
    if hits:
        bars(folder, "detection-delay", "Observed Isolation Forest alert delays", "From UTC minute close and from first controlled fault onset.",
             [row["scenario"] for row in hits], [
                 ("After close", [row["close_to_alert_s"] for row in hits]),
                 ("After onset", [row["onset_to_alert_s"] for row in hits]),
             ], "Seconds")


def format_value(value, digits=2):
    if value is None:
        return "—"
    if isinstance(value, (float, np.floating)):
        return f"{value:.{digits}f}"
    return str(value)


def write_tables(folder, workloads, windows, methods, retry, pool):
    lines = ["# Milestone 16 measurement tables", "", "## Normal traffic and resource use", "",
             "| Workload | Accepted | Delivered | Attempts | Intake median / P95 ms | HTTP median / P95 ms | Queue median / P95 ms | End-to-end median / P95 ms | Accept / complete per s | Worker per s | Peak sampled outstanding |",
             "|---|---:|---:|---:|---|---|---|---|---|---:|---:|"]
    for row in workloads:
        if not row["scenario"].startswith("normal"):
            continue
        pair = lambda first, last: f"{format_value(row[first])} / {format_value(row[last])}"
        items = [
            f'{row["scenario"]} ({row["source"].split("-")[2]})', row["accepted"], row["delivered"], row["attempts"],
            pair("intake_median_ms", "intake_p95_ms"), pair("http_median_ms", "http_p95_ms"),
            pair("queue_wait_median_ms", "queue_wait_p95_ms"), pair("completion_median_ms", "completion_p95_ms"),
            pair("acceptance_per_s", "completed_per_s"), row["worker_completion_per_s"], row["peak_outstanding_observed"],
        ]
        lines.append("| " + " | ".join(format_value(value) for value in items) + " |")
    resources = folder / "resources.csv"
    if resources.exists():
        frame = pd.read_csv(resources)
        lines += ["", "CPU is process CPU time used over the sampling period. Working set is sampled physical memory, not peak allocation.",
                  "The PostgreSQL row describes the tracked listener process only.", "",
                  "| Process | Samples | CPU seconds Δ | Median working set MiB | Max sampled working set MiB |",
                  "|---|---:|---:|---:|---:|"]
        for role, samples in frame.groupby("role"):
            memory = samples["working_set_mib"].astype(float)
            cpu = samples["cpu_seconds"].astype(float)
            delta = format_value(cpu.dropna().iloc[-1] - cpu.dropna().iloc[0], 3) if cpu.notna().sum() > 1 else "Unavailable"
            lines.append(f"| {role} | {len(samples)} | {delta} | {memory.median():.2f} | {memory.max():.2f} |")
    lines += ["", "## Live metric windows (UTC)", "",
              "| Scenario | Window UTC | Attempts | Error % | Timeout % | P95 ms | Retry % | Score | Threshold | Expected | Forest | Baseline | Active | Detected UTC | Close→alert s | Onset→alert s |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|---|---:|---:|"]
    label = lambda flag: "Unscored" if flag is None else "Anomaly" if flag else "Normal"
    rate = lambda number: 100 * number if number is not None else None
    for row in windows:
        items = [row["scenario"], row["window_start"][11:19], row["attempt_count"],
                 rate(row["error_rate"]), rate(row["timeout_rate"]), row["p95_latency_ms"], rate(row["retry_rate"]),
                 format_value(row["score"], 6), format_value(row["threshold"], 6), label(row["expected_anomaly"]),
                 label(row["forest_anomaly"]), label(row["baseline_anomaly"]), row["active_alert"],
                 row["detected_at"][11:23] if row["detected_at"] else None, row["close_to_alert_s"], row["onset_to_alert_s"]]
        lines.append("| " + " | ".join(format_value(value) for value in items) + " |")
    lines += ["", "## Detector performance", "",
              "| Detector | TP | TN | FP | FN | Accuracy | Precision | Recall | F1 | FPR | Slow success detected |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, data in methods.items():
        items = [name, *(data[key] for key in ("true_positives", "true_negatives", "false_positives", "false_negatives")),
                 *(f"{100*data[key]:.2f}%" for key in ("accuracy", "precision", "recall", "f1", "false_positive_rate")),
                 f'{data["slow_hits"]}/{data["slow_windows"]}']
        lines.append("| " + " | ".join(str(value) for value in items) + " |")
    lines += ["", "## Persistent HTTP 503 retry timing", "",
              "| After attempt | Nominal s | Due interval s | Jitter plus storage offset s | Actual start interval s | Pickup lateness s |",
              "|---:|---:|---:|---:|---:|---:|"]
    for row in retry:
        if row["case"] == "six_automatic":
            lines.append("| " + " | ".join(format_value(row[key], 3) for key in ("after_attempt", "nominal_s",
                 "stored_delay_s", "jitter_plus_storage_offset_s", "actual_interval_s", "pickup_lateness_s")) + " |")
    lines += ["", "## HTTP client pooling", "",
              "| Client mode | Requests | Clients created | Setup median ms | Cold median ms | Delivery median ms | P95 ms | Warm median ms | Serial requests/s |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for mode in ("fresh", "pooled"):
        row = pool[mode]
        items = [mode, *(row[key] for key in ("samples", "clients_created", "client_setup_run_median_ms", "first_delivery_ms",
                 "delivery_median_ms", "p95_ms", "warm_median_ms", "serial_deliveries_per_s"))]
        lines.append("| " + " | ".join(format_value(value) for value in items) + " |")
    (folder / "measurements.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(folder):
    cases = read(folder, "live.json")["cases"]
    if len(cases) != 15 or any("windows" not in case for case in cases):
        raise ValueError("The live capture must contain all 15 observed cohorts and their closed windows.")
    frozen = json.loads(Path("backend/ml/optimized_selection.json").read_text(encoding="utf-8"))
    limits = tuple(frozen["recalibrated_baseline"][key] for key in BASELINE_FEATURES)
    windows = window_rows(cases, limits)
    eligible = [row for row in windows if row["eligible_for_evaluation"]]
    actual = np.array([row["expected_anomaly"] for row in eligible])
    results = {}
    for method, key in (("Isolation Forest", "forest_anomaly"), ("Fixed thresholds", "baseline_anomaly")):
        predicted = np.array([row[key] for row in eligible], dtype=bool)
        result = classification_metrics(actual, predicted)
        result["true_negatives"] = int(np.count_nonzero(~actual & ~predicted))
        result["false_negatives"] = result["missed_anomalies"]
        result["accuracy"] = float(np.mean(actual == predicted))
        normal = result["false_positives"] + result["true_negatives"]
        result["false_positive_rate"] = result["false_positives"] / normal if normal else None
        slow = [row[key] for row in eligible if row["scenario"] == "slow"]
        result["slow_hits"] = sum(slow)
        result["slow_windows"] = len(slow)
        results[method] = result
    reliability = read(folder, "reliability.json")["cases"]
    supplemental = read(folder, "reliability-supplemental.json")["cases"]
    retry = []
    for name, data in (reliability | supplemental).items():
        if name == "six_automatic" or name.startswith("temporary-") or name == "invalid-header":
            retry.extend(timing(data["attempts"], name, "backoff"))
        if name in ("scheduled_restart_http_date", "numeric_retry_after"):
            retry.extend(timing(data["attempts"], name, "retry_after"))

    workloads = [workload(case) for case in cases]
    for filename, records in [("workloads", workloads), ("windows", windows), ("retry-intervals", retry)]:
        pd.DataFrame(records).to_csv(folder / (filename + ".csv"), index=False)
    snapshots = [{"source": case["source"], **sample} for case in cases for sample in case["backlog"]]
    pd.DataFrame(snapshots).to_csv(folder / "queue-samples.csv", index=False)
    pool = read(folder, "pooling.json")
    managed = ["status-502", "status-504", "temporary-0", "temporary-1", "temporary-2",
               "precommit_recovered", "postcommit_replayed", "six_automatic", "permanent"]
    subset = [reliability[name]["attempts"] for name in managed]
    hits = [row for row in eligible if row["expected_anomaly"] and row["detected_at"]]
    summary = {
        "submitted": sum(row["submitted"] for row in workloads),
        "delivered": sum(row["delivered"] for row in workloads),
        "failed": sum(row["failed"] for row in workloads),
        "attempts": sum(row["attempts"] for row in workloads),
        "eligible": len(eligible), "excluded": len(windows) - len(eligible),
        "methods": results, "baseline_limits": dict(zip(BASELINE_FEATURES, limits, strict=True)),
        "faulted_subset": {
            "events": len(subset),
            "single_attempt_delivered_counterfactual": sum(rows[0]["outcome"] == "DELIVERED" for rows in subset),
            "observed_delivered_with_automatic_retry": sum(rows[-1]["outcome"] == "DELIVERED" for rows in subset),
        },
        "alert_delay_seconds": {
            field: {"median": median(row[field] for row in hits), "min": min(row[field] for row in hits),
                    "max": max(row[field] for row in hits)} for field in ("close_to_alert_s", "onset_to_alert_s") if hits
        },
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    charts(folder, cases, workloads, windows, results, retry, pool)
    write_tables(folder, workloads, windows, results, retry, pool)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    main(parser.parse_args().directory)
