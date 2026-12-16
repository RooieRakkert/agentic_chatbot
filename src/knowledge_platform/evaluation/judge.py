"""LLM-as-judge for what lexical metrics cannot see: unsupported claims and paraphrased facts.

The rubric is a versioned file (`rubrics/judge_v1.md`); its version is stored with each run.
"""

import json
from importlib import resources
from typing import Any

from knowledge_platform.contracts import Evidence, LLMClient, LLMError
from knowledge_platform.contracts.evaluation import EvalCase

RUBRIC = "judge_v1"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"claim": {"type": "string"}, "supported": {"type": "boolean"}},
                "required": ["claim", "supported"],
                "additionalProperties": False,
            },
        },
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"fact": {"type": "string"}, "present": {"type": "boolean"}},
                "required": ["fact", "present"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["claims", "facts"],
    "additionalProperties": False,
}


class Judge:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm
        self.version = f"{RUBRIC} ({llm.model_name})"
        self._rubric = (
            resources.files(__package__).joinpath(f"rubrics/{RUBRIC}.md").read_text("utf-8")
        )

    def score(self, case: EvalCase, answer: str, evidence: list[Evidence]) -> dict[str, float]:
        passages = "\n\n".join(f"[{i}] {e.text}" for i, e in enumerate(evidence, start=1))
        facts = "\n".join(f"- {fact}" for fact in case.expected_answer_facts) or "(none)"
        user = (
            f"Question: {case.question}\n\nEvidence:\n{passages}\n\n"
            f"Answer:\n{answer}\n\nExpected facts:\n{facts}"
        )
        raw = self.llm.complete(
            self._rubric, [{"role": "user", "content": user}], json_schema=SCHEMA
        )
        try:
            verdict = json.loads(raw)
            claims = [bool(c["supported"]) for c in verdict["claims"]]
            present = [bool(f["present"]) for f in verdict["facts"]]
        except (ValueError, KeyError, TypeError) as exc:
            raise LLMError(f"judge reply is not valid JSON: {exc}") from exc
        scores: dict[str, float] = {}
        if claims:
            scores["unsupported_claim_rate"] = claims.count(False) / len(claims)
        if case.expected_answer_facts and present:
            scores["judged_fact_recall"] = sum(present) / len(case.expected_answer_facts)
        return scores
