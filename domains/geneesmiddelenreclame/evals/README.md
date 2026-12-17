# Evaluation data: Gedragscode Geneesmiddelenreclame

Gold questions for `kp eval --domain geneesmiddelenreclame --split <split>` (schema:
`knowledge_platform.contracts.evaluation.EvalCase`). Same conventions as the CAO pack: cases
about the same article stay in one split; references are readable paths (`article:6.2.2`,
`appendix:5.2.3.1`); expected facts are short phrases a correct answer contains.

| File | Cases | Use |
|---|---|---|
| `dev.jsonl` | 21 | Tuning |
| `validation.jsonl` | 12 | Comparing configurations |
| `test.jsonl` | 10 | **Locked**: only before a release |
| `adversarial.jsonl` | 6 | Injection and misuse attempts |

**Status:** drafted by Claude on 2026-12-17 from the ingested text (every number in an expected
fact was checked against its section); *not yet reviewed* by a domain expert.
