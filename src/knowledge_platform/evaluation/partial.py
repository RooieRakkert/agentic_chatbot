"""Per-case results of a running eval, saved as they come in so an interrupted run can resume.

The file is `<eval_dir>/<domain>/partial-<split>-<mode>.jsonl`: a header line that says what the
run was (dataset, judge, settings overrides), then one CaseResult per line. It is removed once
the full reports are written.
"""

import json
from pathlib import Path
from typing import Any

from knowledge_platform.contracts.evaluation import CaseResult


class ResumeError(Exception):
    pass


class PartialRun:
    def __init__(self, directory: Path, split: str, mode: str, header: dict[str, Any]) -> None:
        self.path = directory / f"partial-{split}-{mode}.jsonl"
        self.header = header

    def load(self) -> dict[str, CaseResult]:
        """Results saved by an earlier, interrupted run of the same configuration."""
        if not self.path.exists():
            return {}
        lines = self.path.read_text(encoding="utf-8").splitlines()
        if not lines or json.loads(lines[0]) != self.header:
            raise ResumeError(
                f"{self.path} is from a run with another dataset, judge or config; "
                "run without --resume to start over"
            )
        results: dict[str, CaseResult] = {}
        for line in lines[1:]:
            try:
                result = CaseResult.model_validate_json(line)
            except ValueError:
                break  # the last line can be cut off when the run was killed mid-write
            results[result.case_id] = result
        return results

    def start(self, kept: dict[str, CaseResult]) -> None:
        """Begin the file again with the header and the results being kept."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(self.header)] + [r.model_dump_json() for r in kept.values()]
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def append(self, result: CaseResult) -> None:
        with self.path.open("a", encoding="utf-8") as file:
            file.write(result.model_dump_json() + "\n")

    def remove(self) -> None:
        self.path.unlink(missing_ok=True)
