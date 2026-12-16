import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import torch

from football_rules.retrieval.reranking import (
    INSTRUCTION,
    CrossEncoderReranker,
    rank_documents,
)


class RerankingTests(unittest.TestCase):
    def setUp(self):
        self.documents = [
            {"chunk_id": "b", "text": "ball", "score": 0.9},
            {"chunk_id": "a", "text": "referee", "score": 0.8},
        ]

    def fixture(self, lengths=((1, 1, 1), (0, 1, 1))):
        reranker = CrossEncoderReranker.__new__(CrossEncoderReranker)
        reranker.max_tokens = 10
        reranker.batch_size = 2
        reranker.model = Mock()
        reranker.model.preprocess.return_value = {
            "attention_mask": torch.tensor(lengths)
        }
        reranker.model.predict.return_value = [-2.0, 5.0]
        return reranker

    def test_scores_replace_retrieval_scores_with_stable_tie_break(self):
        ranked = rank_documents(self.documents, [-2, 5])
        self.assertEqual([hit["chunk_id"] for hit in ranked], ["a", "b"])
        self.assertEqual(ranked[0]["retrieval_score"], 0.8)
        self.assertEqual(ranked[0]["score"], 5)
        self.assertEqual(self.documents[1]["score"], 0.8)
        self.assertEqual(
            [hit["chunk_id"] for hit in rank_documents(self.documents, [1, 1])],
            ["a", "b"],
        )

    def test_invalid_scores_rejected(self):
        for scores in ([1], [float("nan"), 2], [1, float("inf")]):
            with self.assertRaises(ValueError):
                rank_documents(self.documents, scores)

    def test_checks_full_chat_template_and_uses_same_instruction_for_prediction(self):
        reranker = self.fixture()
        self.assertEqual(
            reranker.rerank("question", self.documents)[0]["chunk_id"], "a"
        )
        options = {
            "prompt": INSTRUCTION,
            "processing_kwargs": {"text": {"truncation": False}},
        }
        pairs = [("question", "ball"), ("question", "referee")]
        reranker.model.preprocess.assert_called_once_with(pairs, **options)
        self.assertEqual(reranker.model.predict.call_args.args[0], pairs)
        for key, value in options.items():
            self.assertEqual(reranker.model.predict.call_args.kwargs[key], value)

    def test_overflow_rejected_before_inference(self):
        reranker = self.fixture(lengths=[[1] * 11, [1] * 11])
        with self.assertRaises(ValueError):
            reranker.rerank("question", self.documents)
        reranker.model.predict.assert_not_called()

    def test_empty_candidates_and_invalid_inputs(self):
        reranker = self.fixture()
        self.assertEqual(reranker.rerank("question", []), [])
        reranker.model.predict.assert_not_called()
        for query, documents in [
            (" ", self.documents),
            ("question", [self.documents[0]] * 2),
            ("question", [{**self.documents[0], "text": " "}]),
        ]:
            with self.assertRaises(ValueError):
                reranker.rerank(query, documents)

    def test_unpinned_files_are_rejected_before_loading_weights(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            self.assertRaisesRegex(ValueError, "pinned reranker"),
        ):
            CrossEncoderReranker(model_path=Path(directory))


if __name__ == "__main__":
    unittest.main()
