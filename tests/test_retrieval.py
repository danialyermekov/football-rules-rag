import tempfile
import unittest
from pathlib import Path

from football_rules.io import write_jsonl
from football_rules.retrieval.store import (
    DenseRetriever,
    index_chunks,
    read_chunks,
    resolve_collection,
    validate_vectors,
)


class FixtureEmbedder:
    dimension = 2

    def __init__(self):
        self.calls = 0
        self.query_calls = 0

    def parameters(self):
        return {"model": "test-fixture", "dimension": self.dimension}

    def encode(self, texts):
        self.calls += 1
        return [
            [1.0, 0.0] if "ball" in text or "мяч" in text else [0.0, 1.0]
            for text in texts
        ]

    def encode_queries(self, texts):
        self.query_calls += 1
        return self.encode(texts)


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.chunks = self.root / "chunks.jsonl"
        self.database = self.root / "qdrant"
        self.embedder = FixtureEmbedder()
        self.records = [
            {"chunk_id": "a", "text": "ball", "language": "en", "pdf_page": 1},
            {"chunk_id": "b", "text": "мяч", "language": "ru", "pdf_page": 2},
            {"chunk_id": "c", "text": "referee", "language": "en", "pdf_page": 3},
        ]
        write_jsonl(self.chunks, self.records)

    def test_persistent_index_language_filter_and_idempotent_reuse(self):
        report = index_chunks(self.chunks, self.database, self.embedder)
        self.assertFalse(report["reused"])
        repeated = index_chunks(self.chunks, self.database, self.embedder)
        self.assertTrue(repeated["reused"])
        self.assertEqual(self.embedder.calls, 1)
        self.assertEqual(self.embedder.query_calls, 0)
        retriever = DenseRetriever(self.database, report["collection"], self.embedder)

        try:
            hits = retriever.search("ball", "en", 2)
            self.assertEqual([hit["chunk_id"] for hit in hits], ["a", "c"])
            self.assertAlmostEqual(hits[0]["score"], 1.0)
            self.assertEqual(hits[0]["pdf_page"], 1)
            self.assertEqual(
                [hit["chunk_id"] for hit in retriever.search("мяч", "ru")], ["b"]
            )
            self.assertEqual(self.embedder.query_calls, 2)

            for query, language, k in [
                ("", "en", 1),
                ("ball", "de", 1),
                ("ball", "en", 0),
            ]:
                with self.assertRaises(ValueError):
                    retriever.search(query, language, k)
        finally:
            retriever.close()

    def test_new_corpus_has_new_collection_and_original_is_preserved(self):
        first = index_chunks(self.chunks, self.database, self.embedder)
        write_jsonl(self.chunks, self.records[:1])
        second = index_chunks(self.chunks, self.database, self.embedder)
        self.assertNotEqual(first["collection"], second["collection"])
        self.assertTrue((self.database / f"{first['collection']}.json").exists())

    def test_interrupted_index_can_be_completed_without_deletion(self):
        report = index_chunks(self.chunks, self.database, self.embedder)
        (self.database / f"{report['collection']}.json").unlink()
        recovered = index_chunks(self.chunks, self.database, self.embedder)
        self.assertFalse(recovered["reused"])
        self.assertEqual(recovered["points"], 3)

    def test_embedding_mismatch_and_modified_manifest_are_rejected(self):
        report = index_chunks(self.chunks, self.database, self.embedder)
        self.embedder.dimension = 3
        with self.assertRaisesRegex(ValueError, "differs"):
            DenseRetriever(self.database, report["collection"], self.embedder)

        self.embedder.dimension = 2
        path = self.database / f"{report['collection']}.json"
        path.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "manifest differs"):
            index_chunks(self.chunks, self.database, self.embedder)

    def test_cuda_indexed_collection_can_be_queried_from_cpu(self):
        cuda_embedder = FixtureEmbedder()
        cuda_embedder.parameters = lambda: {
            "model": "Qwen/Qwen3-Embedding-0.6B",
            "dimension": 2,
            "device": "cuda",
            "torch": "2.14.1+cu130",
        }
        report = index_chunks(self.chunks, self.database, cuda_embedder)
        cpu_embedder = FixtureEmbedder()
        cpu_embedder.parameters = lambda: {
            "model": "Qwen/Qwen3-Embedding-0.6B",
            "dimension": 2,
            "device": "cpu",
            "torch": "2.14.1",
        }
        retriever = DenseRetriever(self.database, report["collection"], cpu_embedder)
        try:
            hits = retriever.search("ball", "en", 1)
            self.assertEqual(hits[0]["chunk_id"], "a")
        finally:
            retriever.close()

    def test_invalid_chunks_and_vectors_are_rejected(self):
        for records in [
            [],
            self.records + self.records[:1],
            [{"chunk_id": "d", "text": " "}],
        ]:
            write_jsonl(self.chunks, records)
            with self.assertRaises(ValueError):
                read_chunks(self.chunks)

        for vectors in [[], [[1.0]], [[float("nan"), 1.0]], [[0.0, 0.0]]]:
            with self.assertRaises(ValueError):
                validate_vectors(vectors, 1, 2)


class CollectionTests(unittest.TestCase):
    def test_resolve_collection_discovers_matching_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory)
            (db / "football_bge.json").write_text(
                '{"collection": "football_bge", "embedding": {"model": "BAAI/bge-m3"}}',
                encoding="utf-8",
            )
            (db / "football_qwen.json").write_text(
                '{"collection": "football_qwen", "embedding": {"model": "Qwen/Qwen3-Embedding-0.6B"}}',
                encoding="utf-8",
            )
            self.assertEqual(
                resolve_collection(db, None, "Qwen/Qwen3-Embedding-0.6B"),
                "football_qwen",
            )
            self.assertEqual(resolve_collection(db, "explicit"), "explicit")
            with self.assertRaisesRegex(ValueError, "No Qdrant collection manifest"):
                resolve_collection(db, None, "unknown/model")


if __name__ == "__main__":
    unittest.main()
