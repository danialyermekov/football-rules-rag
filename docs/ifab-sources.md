# Sources of the Football Rules RAG corpus

Checked against public primary sources on 22 October 2026. Both PDFs were downloaded locally, and the edition was verified inside the files.

## Confirmed by the sources

- The [IFAB catalogue](https://theifab.com/documents/) offers the **2026/27** and **2025/26** editions, including an English single-page PDF and a Russian translation. The corpus uses one edition, 2026/27. The availability of older documents does not mean they should be mixed with the current Laws.
- The [English 2026/27 PDF, single pages](https://www.theifab.com/downloads/laws-of-the-game-202627-single-pages?l=en) has 260 PDF pages and 23,437,157 bytes. The cover says 26/27; the inside says 2026/27. A plain urllib request to the downloads domain returned 403; downloading through the official www address with redirects and a User-Agent worked.
- On [24 June 2026 the RFS](https://www.rfs.ru/news/224570) (Russian Football Union) published the official Russian translation of 2026/27 and announced that the Laws take effect on 1 July 2026. The [file linked from that publication](https://www.rfs.ru/subject/1/documents/preview?documentId=2079) has 254 PDF pages and 21,158,429 bytes. The cover confirms both 26/27 and the status of official RFS translation.
- At the time of checking, the link labelled `2026/27 (Russian)` in the IFAB catalogue led to a URL containing `202526`. A URL alone does not prove which edition a file contains, so the Russian source uses the link from the RFS publication, verified inside the PDF. The edition of every file should be checked by its content, not only by a site label or file name.
- [IFAB: Notes on the Laws](https://theifab.com/laws/latest/notes-on-the-laws/) gives the English text precedence where wordings differ. IFAB's official publication languages are English, French, German and Spanish; translations by national associations have a separate status. The RFS translation is therefore useful for search and terminology, but disputed wording must be checked against the English original.
- The site also has HTML sections for the Laws, notes, the VAR protocol, the glossary and guidelines for referees, as well as the [2026/27 changes](https://theifab.com/law-changes/latest/). The `latest` sections can change, so a URL alone is not a reproducible reference to an edition.

## Corpus composition

1. The complete English Laws of the Game 2026/27, single pages: the primary source.
2. The official RFS Russian translation of the same season: a separate language version, linked to the English one at the level of law and subsection. Pages are not assumed to match across languages.
3. The IFAB HTML is used only to check structure and references. It is not indexed as another copy of the same text.

The full PDFs already include the notes, protocols, glossary and guidelines, so these are not added as separate files. Circulars, trials of new laws, and national or competition regulations are excluded because their scope and effective dates differ. The separate document on law changes would duplicate part of the base text.

The URL, publisher, language, season, download time, size, page count and SHA-256 are recorded in [source-manifest.json](source-manifest.json). The source files live in `data/raw/` and are excluded from Git. References distinguish the physical PDF page from the printed page number: for example, Law 12.3 is on PDF page 119 / printed 119 in EN, and on PDF pages 121–122 / printed 119–120 in RU. No constant offset between the languages should be assumed.

Relevance is evaluated with evidence passages tied to a law and subsection within a specific edition, independently of the chunking strategy. See the [dataset description](../data/evaluation/README.md).

## Publishing on GitHub

[IFAB's terms, section 4.2](https://theifab.com/terms-of-service/), restrict the reproduction and distribution of content, including the Laws of the Game. Free access to the PDF is not evidence of an open licence for a public corpus or service.

In practice, this repository publishes its own code, source descriptions, metadata, reproduction steps and independently written test scenarios. The original PDFs, full extracted text, complete chunk set and database dumps should not be added to a public repository without an established basis or permission. Using the content in an external RAG service, sending it to a model provider, or running a public service needs separate clarification; this note does not confirm such permission.

## Scope of the checks

In the initial check, text was extracted page by page with pypdf. Both covers and the pages on the eight-second rule (EN PDF 119, RU PDF 121) were rendered with PyMuPDF 1.26.7 and inspected visually. The pages supporting the pilot answers were read as extracted text.

Ingestion was then implemented with `pypdf==6.21.2` and `fonttools==4.67.0`, pinned in the project's dependencies. All 514 pages were kept; the normalised text was checked against the dataset snapshot, and the development evidence was confirmed to be intact. Seven more pages with lists, tables, vector diagrams and a complex running header were inspected visually.

The completeness and order of the extracted text across the whole corpus, tables, footnotes, illustrations and the full correspondence of the translations have not been verified visually.
