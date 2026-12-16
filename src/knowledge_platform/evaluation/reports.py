"""Evaluation reports: the run as JSON (machine-readable) and Markdown (for people), and a
side-by-side comparison of two runs."""

import math
from pathlib import Path

from knowledge_platform.contracts.evaluation import CaseResult, EvalRun

# Metrics where lower is better; the comparison marks direction with this.
LOWER_IS_BETTER = ("latency_", "errors", "unsupported_claim_rate")
FAILURE_METRICS = ("behavior_correct", "hit@")


def write_run(run: EvalRun, directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"{run.run_id}.json"
    md_path = directory / f"{run.run_id}.md"
    json_path.write_text(run.model_dump_json(indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(run), encoding="utf-8")
    return json_path, md_path


def load_run(path: Path) -> EvalRun:
    return EvalRun.model_validate_json(path.read_text(encoding="utf-8"))


def _number(value: float) -> str:
    if math.isnan(value):
        return "-"
    return f"{value:.0f}" if abs(value) >= 100 or value == int(value) else f"{value:.3f}"


def failed(result: CaseResult) -> bool:
    return bool(result.error) or any(
        value == 0 for name, value in result.metrics.items() if name.startswith(FAILURE_METRICS)
    )


def render_markdown(run: EvalRun) -> str:
    lines = [
        f"# Evaluation `{run.run_id}`",
        "",
        f"- Domain `{run.domain_id}`, split `{run.split}` ({run.case_count} cases, "
        f"dataset sha256 `{run.dataset_sha256[:12]}`), mode `{run.mode.value}`",
        f"- Code `{run.git_commit}`, run at {run.created_at:%Y-%m-%d %H:%M} UTC",
        "- Config: " + ", ".join(f"{key}=`{value}`" for key, value in run.config.items()),
        "- Corpus: "
        + "; ".join(
            f"{c['source_id']} ({c['version_label']}, sha256 `{str(c['sha256'])[:12]}`, "
            f"{c['embedded_chunks']}/{c['searchable_chunks']} chunks embedded)"
            for c in run.corpus
        ),
        "",
        "## Overall",
        "",
        "| Metric | Value |",
        "|---|---|",
        *(f"| {name} | {_number(value)} |" for name, value in run.aggregate.items()),
        "",
        "## By category",
        "",
    ]
    names = sorted({n for s in run.by_category.values() for n in s if not n.startswith("lat")})
    lines += [
        "| Category | " + " | ".join(names) + " |",
        "|---" * (len(names) + 1) + "|",
    ]
    for category, summary in run.by_category.items():
        cells = [_number(summary[n]) if n in summary else "" for n in names]
        lines.append(f"| {category} | " + " | ".join(cells) + " |")

    failures = [r for r in run.cases if failed(r)]
    lines += ["", f"## Failed cases ({len(failures)})", ""]
    for result in failures:
        lines += [
            f"### {result.case_id} ({result.category})",
            "",
            f"**Question:** {result.question}",
            "",
            f"- Expected: `{result.expected_behavior.value}`"
            + (
                f", sections {', '.join(result.expected_sections)}"
                if result.expected_sections
                else ""
            ),
            "- Retrieved (relevance): "
            + ", ".join(
                f"`{p}` ({g})" for p, g in zip(result.retrieved[:5], result.relevance, strict=False)
            ),
        ]
        if result.status:
            lines.append(
                f"- Got: `{result.status.value}`, cited {', '.join(result.cited) or 'none'}"
            )
        if result.answer:
            lines.append(f"- Answer: {result.answer[:600]}")
        if result.error:
            lines.append(f"- Error: {result.error}")
        lines.append("")
    return "\n".join(lines)


def compare(before: EvalRun, after: EvalRun) -> str:
    """Markdown: aggregate metrics side by side, and the cases that changed outcome."""
    lines = [
        f"# `{before.run_id}` vs `{after.run_id}`",
        "",
    ]
    if before.dataset_sha256 != after.dataset_sha256:
        lines += ["**Warning:** the runs used different datasets; numbers are not comparable.", ""]
    changed = {
        key: (before.config.get(key), after.config.get(key))
        for key in sorted(before.config.keys() | after.config.keys())
        if before.config.get(key) != after.config.get(key)
    }
    if changed:
        lines += [
            "Config changes: " + ", ".join(f"{k}: `{a}` -> `{b}`" for k, (a, b) in changed.items()),
            "",
        ]
    lines += ["| Metric | Before | After | Change |", "|---|---|---|---|"]
    for name in sorted(before.aggregate.keys() | after.aggregate.keys()):
        a = before.aggregate.get(name, math.nan)
        b = after.aggregate.get(name, math.nan)
        delta = b - a
        better = delta < 0 if name.startswith(LOWER_IS_BETTER) else delta > 0
        mark = (
            ""
            if math.isnan(delta) or abs(delta) < 1e-9
            else (" (better)" if better else " (worse)")
        )
        lines.append(f"| {name} | {_number(a)} | {_number(b)} | {_number(delta)}{mark} |")

    old = {r.case_id: failed(r) for r in before.cases}
    fixed = [r.case_id for r in after.cases if old.get(r.case_id) and not failed(r)]
    broken = [r.case_id for r in after.cases if old.get(r.case_id) is False and failed(r)]
    lines += [
        "",
        f"Fixed ({len(fixed)}): {', '.join(fixed) or 'none'}",
        "",
        f"Broken ({len(broken)}): {', '.join(broken) or 'none'}",
    ]
    return "\n".join(lines) + "\n"
