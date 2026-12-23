# Football Rules evaluation dataset v0.2

A synthetic text dataset for RAG over IFAB 2026/27: **100 scenarios / 200 questions**. Each JSONL line holds one scenario in two languages. This is an agent-checked draft for development and review; there has been no independent expert review. For the architecture and results, see [architecture](../../docs/architecture.md), [early experiments](../../docs/experiments-summary.md) and the [CER experiment log](../../docs/experiments/cer-improvement.md).

## Files

- `scenarios.jsonl`: questions, reference answers, criteria and evidence links.
- `evidence.jsonl`: 83 evidence units; each links one semantic source to passages in the English and Russian documents.
- `manifest.json`: dataset version, origin, counts and checksums.
- [PDF sources and SHA-256](../../docs/source-manifest.json).

## How it was created and checked

The scenarios and answers were written by an AI coding assistant from the local PDFs; no external paid APIs were used for generation. The first 12 were carried over from the pilot with their questions and answers unchanged; their criteria were split into semantic points and translated into both languages. Version 0.1 added 48 scenarios, and v0.2 another 40. The set touches all 17 Laws, which does not mean that every subsection is covered.

The newer part, FR061–FR100, contains ordinary questions, conversational and implicit wording, false premises, missing data and disputed applications of the Laws. Examples: the first touch of the ball in a tackle, the direction of a pass in offside, a defender's deliberate play versus a deflection, a motionless arm, the location of an offence relative to the penalty area line, the timing of a feint at a penalty, and early encroachment with no impact. Where the conditions do not allow a decision, the reference answer must explain the criteria and ask for the missing facts instead of inventing them.

The agent checked the basis of each answer against the corresponding EN/RU text. The same agent wrote the examples, so author and checker may share errors. Every record has the status `agent_source_checked_not_expert_reviewed`. Checking coordinates and hashes does not verify the football interpretation or the translation quality. The PDFs were inspected visually only in part; there has been no full visual audit.

## Record structure

| Field | Meaning |
|---|---|
| `id` | Stable scenario ID, FR001–FR100 |
| `scenario_group` | Group of similar scenarios; must not be divided between dev and test |
| `edition` | Source edition, 2026/27 |
| `split` | 75 `dev` and 25 `test` scenarios; RU/EN stay together |
| `question_type` | Expected type of answer |
| `questions` | Object with `ru` and `en`; an experiment uses only one of them at a time |
| `reference_answers` | Reference explanations in both languages; other correct wordings are acceptable |
| `must_include` | Required semantic points, not literal matches |
| `must_not_claim` | Examples of serious errors; not exhaustive |
| `required_evidence` | All listed units are needed to support the answer; this is an AND list |
| `related_evidence` | Related material only; not proof of a missing answer |
| `review_status`, `provenance` | Authorship, review status, origin in the pilot |

By type: 76 `answerable`, 7 `insufficient_information`, 11 `conditional_answer`, 6 `out_of_scope`. Out-of-scope scenarios have an empty `required_evidence`: they are excluded from ordinary Recall@K and judged by whether the answer states its limits with a reason. Insufficient-information scenarios do have relevant rule criteria, although the facts of the incident are not enough for a decision.

The split is 75/25: 75 scenarios (150 RU/EN questions) are in dev and 25 (50 RU/EN questions) in test. Dev has 58 answerable, 4 insufficient_information, 9 conditional_answer and 4 out_of_scope. Test has 18 answerable, 3 insufficient_information, 2 conditional_answer and 2 out_of_scope. The earlier assignment of FR001–FR060 was kept; of the 40 new scenarios, 30 went to dev and 10 to test. Close variants of existing groups inherit their split. Dev keeps the 12 pilot scenarios and all groups related to them.

The split was chosen by hand before RAG tuning, taking groups, topics and answer types into account; it is not a random representative sample. Dev touches all 17 Laws; test does not touch Laws 15 and 17. Dev groups that have already been used are not moved just to improve test coverage on paper. Test is meant for a final check after settings are chosen on dev. Do not tune chunking, retrieval or prompts on it: once its errors are used systematically for tuning, it stops being a held-out check. The whole set is openly readable, so it is a holdout by use in experiments, not a hidden external benchmark.

RU/EN versions and paraphrases of one example must not be separated between dev and test. Overlap of source rules between the parts is acceptable: the aim is to test new questions about the same corpus, not answers about unseen documents. Grouping should be checked again when the set grows. With 25 test scenarios, one miss changes the scenario success rate by 4 percentage points; RU and EN are not independent observations.

## Link to the source text

An evidence unit has a `section` and `locators.en` / `locators.ru`. The language versions are alternative confirmations of one provision, not a requirement to find both languages at once. For EN-only retrieval, use the English coordinates even for a Russian question; for RU-only, the Russian ones. In a mixed corpus, finding the translation again does not count as extra evidence.

Each locator holds a document ID, the physical PDF page number (from 1), the printed page, a character range and the passage's SHA-256. `section` is valid within the stated edition; numbering is not assumed to be stable between seasons.

Ranges refer to a **local normalised page snapshot**, `data/processed/reference-pages.json`: the pypdf text of each page passed through `' '.join(text.split())`, without Unicode normalisation. `char_start` is inclusive and `char_end` exclusive; the unit is a Python Unicode code point, not a byte. The snapshot hash is recorded in the manifest. Repeated extraction of both PDFs with `pypdf==6.21.2` and `fonttools==4.67.0` was checked: the normalised pages matched the snapshot completely. Coordinates are not guaranteed to match after an arbitrary change of parser.

The snapshot is serialised as UTF-8 without BOM, with LF and a trailing newline. For JSON/JSONL artifacts with checksums, LF is fixed in `.gitattributes` so that Git does not change bytes on checkout on another system.

The source files, snapshot and full text are not in Git. Restoring the snapshot from the same PDFs is described below; if its hash does not match, find out why instead of accepting new coordinates automatically. These coordinates do not refer to cleaned chunks: ingestion must keep a mapping to the source, or a new verified mapping is needed.

Some evidence spans several pages and includes surrounding text. Any overlap with a range does not by itself prove that a chunk is relevant: the chunk must contain the necessary provision, including its essential conditions. The evidence is a sufficient, checked basis for the reference answers, not an exhaustive annotation of every relevant place in the corpus. Before computing strict chunk-level Precision/Recall, assess the alternative passages found; the absence of a passage from the annotations does not prove that it is irrelevant.

## Validation

From the project root, with no extra dependencies:

```powershell
python scripts/validate_dataset.py
python -m unittest discover -s tests -v
```

To check the local PDFs, snapshot and coordinates as well:

```powershell
python scripts/validate_dataset.py --check-sources
```

After an ordinary clone, the last mode needs the local source files and the same snapshot. The coordinate integrity test is skipped when the snapshot is missing; the other tests work without PDFs. The scripts use assertions, so running with `python -O` is not supported.

Once the PDFs are downloaded to the paths and match the SHA-256 values in source-manifest, the snapshot can be restored from PowerShell in the project root. The command uses a temporary uv environment and does not change the application's dependencies:

```powershell
@'
import hashlib, json
from pathlib import Path
from pypdf import PdfReader
sources = json.loads(Path('docs/source-manifest.json').read_text(encoding='utf-8'))
for s in sources:
    assert hashlib.sha256(Path(s['local_path']).read_bytes()).hexdigest() == s['sha256']
pages = {s['language']: [' '.join((p.extract_text() or '').split()) for p in PdfReader(s['local_path']).pages] for s in sources}
content = (json.dumps(pages, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
expected = json.loads(Path('data/evaluation/manifest.json').read_text(encoding='utf-8'))['source_snapshot']
assert hashlib.sha256(content).hexdigest() == expected['sha256']
target = Path(expected['local_path'])
target.parent.mkdir(parents=True, exist_ok=True)
target.write_bytes(content)
'@ | uv run --no-project --with 'pypdf==6.21.2' --with 'fonttools==4.67.0' python -
```

The validator checks IDs, required RU/EN fields, exact duplicate questions, links, coverage of all 17 Laws, split-group integrity, sizes and hashes. The tests also check that deliberately corrupted data is rejected. These checks do not compute retrieval or generation metrics and do not replace a semantic review.

## Use in experiments

Only the question in the chosen language and the retrieved context go to the RAG system. Reference answers, rubrics and required evidence IDs stay with the evaluator and are not indexed with the Laws. The LLM should be compared separately with the reference context and with real retrieval results.

Retrieval is judged by required evidence and rank, separately from answer quality. Duplicates and translations must not inflate coverage. When several pieces of evidence are required, MRR alone is not enough: completeness of the evidence found must be checked. Chunking comparisons should account for both equal K and the context budget.

Limitations of v0.2: a small synthetic set dominated by answerable questions; some questions spell out the conditions in detail and are easier than natural user queries. Real images, other seasons and competition regulations are not included. Mentions of video frames in text questions are not visual inputs. The 200 language questions are 100 dependent scenario pairs, not 200 independent observations. Language comparisons need paired analysis, and uncertainty estimates should use scenario groups. The conversational wording was written by the agent, not collected from users.

Test status: the split was run on four earlier 0.6B configurations, but not on the current default. Details are in the [CER experiment log](../../docs/experiments/cer-improvement.md).
