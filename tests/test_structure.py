import unittest

from football_rules.config import RetrievalProfile
from football_rules.ingestion.chunking import ChunkConfig
from football_rules.ingestion.cleaning import clean_page
from football_rules.ingestion.structure import (
    annotate,
    chunk_documents,
    repair_text,
    vocabulary,
)
from football_rules.retrieval.bm25 import tokenize
from football_rules.retrieval.hybrid import boost_same_law
from football_rules.retrieval.reranking import fuse_reranked


def page(number, raw_text, language="en"):
    return clean_page(
        {
            "document_id": "laws",
            "edition": "2026/27",
            "language": language,
            "publisher": "fixture",
            "source_url": "https://example.test",
            "source_sha256": "0" * 64,
            "pdf_page": number,
            "printed_page": number,
            "raw_text": raw_text,
            "text": " ".join(raw_text.split()),
            "raster_image_count": 0,
        }
    )


class StructureTests(unittest.TestCase):
    def setUp(self):
        self.pages = [
            page(1, "Law 11"),
            page(
                2,
                "1. Offside position\nIt is not an offence.\n2. Offside offence\n"
                "A player is only penalised by:\n• interfering with play or",
            ),
            page(3, "• gaining an advantage\nVideo assistant referee (VAR) protocol x"),
            page(4, "Glossary"),
            page(5, "Advantage: play continues."),
        ]

    def test_law_carries_over_pages_and_ends_at_next_chapter(self):
        places = annotate(self.pages)
        self.assertEqual([p["law"] for p in places], [11, 11, 11, None, None])
        self.assertEqual(places[-1]["chapter"], "glossary")
        self.assertEqual(annotate([page(9, "15 Правило", "ru")])[0]["law"], 15)

    def test_list_continued_on_next_page_keeps_law_section_and_lead_in(self):
        chunks = chunk_documents(self.pages, ChunkConfig(1000, 150, "structured"))
        chunk = next(c for c in chunks if c["pdf_page"] == 3)
        for part in ("Law 11 – Offside", "2. Offside offence", "only penalised by:"):
            self.assertIn(part, chunk["heading"])
        self.assertTrue(chunk["text"].startswith(chunk["heading"]))

    def test_provenance_covers_every_kept_character(self):
        config = ChunkConfig(40, 0, "structured")
        chunks = chunk_documents(self.pages, config)
        self.assertEqual(len({c["chunk_id"] for c in chunks}), len(chunks))
        for source in self.pages[1:3]:
            covered = {
                i
                for c in chunks
                if c["pdf_page"] == source["pdf_page"]
                for span in c["source_spans"]
                for i in range(span["start"], span["end"])
            }
            expected = {i for i, x in enumerate(source["text"]) if not x.isspace()}
            self.assertLessEqual(expected, covered)

    def test_repair_joins_broken_words_only(self):
        words = vocabulary(
            [{"cleaned_text": "замена замена помощника видеопомощника за мена в ходе"}]
        )
        self.assertEqual(repair_text("за мена", words), "замена")
        self.assertEqual(repair_text("видео- помощника", words), "видеопомощника")
        self.assertEqual(repair_text("в ходе", words + words), "в ходе")

    def test_prefix_tokens(self):
        self.assertEqual(tokenize("Вратаря вратарь", 5), ["врата", "врата"])


class LawBoostTests(unittest.TestCase):
    profile = RetrievalProfile(bm25_prefix=0, law_boost=0.4, context_budget=100)

    @staticmethod
    def hit(name, score, law, chapter="laws"):
        return {"chunk_id": name, "score": score, "law": law, "chapter": chapter}

    def test_sanction_of_dominant_law_overtakes_unrelated_chunk(self):
        hits = [
            self.hit("offence", 0.030, 11),
            self.hit("position", 0.029, 11),
            self.hit("unrelated", 0.020, 4),
            self.hit("sanction", 0.018, 11),
        ]
        ranked = [h["chunk_id"] for h in boost_same_law(hits, self.profile)]
        self.assertEqual(ranked, ["offence", "position", "sanction", "unrelated"])
        self.assertEqual(hits[0]["score"], 0.030)

    def test_other_chapters_are_demoted_not_removed(self):
        hits = [self.hit("var", 0.030, None, "var"), self.hit("law", 0.028, 5)]
        ranked = [h["chunk_id"] for h in boost_same_law(hits, self.profile)]
        self.assertEqual(ranked, ["law", "var"])

    def test_chunks_without_structure_are_untouched(self):
        hits = [{"chunk_id": "a", "score": 1.0}]
        self.assertIs(boost_same_law(hits, self.profile), hits)

    def test_reranker_is_fused_and_unseen_documents_stay_last(self):
        docs = [{"chunk_id": name, "score": 1.0} for name in "abcd"]
        reranked = [docs[2], docs[0], docs[1]]
        ranked = [d["chunk_id"] for d in fuse_reranked(docs, reranked)]
        self.assertEqual(ranked, ["a", "c", "b", "d"])


if __name__ == "__main__":
    unittest.main()
