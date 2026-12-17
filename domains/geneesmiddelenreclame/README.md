# Domain pack: Gedragscode Geneesmiddelenreclame

Second real domain (ADR-017): the Dutch self-regulation code for advertising prescription
medicines and for financial relations between pharmaceutical companies and healthcare
professionals, with the Reglement Naleving that governs the Keuringsraad, Codecommissie and
Commissie van Beroep.

| File | Status |
|---|---|
| `domain.yaml` | Sources (one PDF, two documents), hierarchy, chunking, agent settings |
| `vocabulary.yaml` | Draft synonyms (everyday words <-> code terms); not yet reviewed |
| `prompts/persona.md` | Persona for pharma staff and healthcare professionals |
| `evals/` | 49 gold questions (dev 21, validation 12, test 10, adversarial 6); not yet reviewed |

## Curator notes

- **Source:** CGR, <https://cgr.nl/gedragscode/>, "Bundel Gedragscode lopende tekst", version
  1 July 2026 (120 pages), pinned by SHA-256. Pages 3-99 are the code with three appendices,
  pages 100-120 the Reglement Naleving: two sources over the same file.
- **Licensing:** public, not licensed for redistribution. Never commit the PDF.
- **Layout:** captions and article numbers stand in the left margin (`layout` in
  `domain.yaml`; the code's body starts at x 213-241, the Reglement's at x 246).
- **Numbering:** chapters I-IV and VIII have articles `1.1`, chapters V-VII have paragraphs
  (`§ 5.1`) and articles `5.1.1` to `5.2.3.1`. The PDF drops the `§` once (at 5.3), which the
  paragraph pattern allows for. The Reglement numbers `1.` / `2.1` / `2.1.1`.
- **Labels shared by both documents:** articles 5.1.1-5.1.3 exist in the code and in the
  Reglement; gold cases narrow such references with the path (`paragraph:5.1/article:5.1.1`).
- **Validity:** only the 1 July 2026 text is indexed. Questions dated earlier get "no valid
  version"; older bundles can be added as extra sources with their own periods.
- **Not in this pack:** the Code Publieksreclame voor Geneesmiddelen (part of the code by
  reference, 5.6.1, but a separate text), the code for medical devices, rulings in cases.
