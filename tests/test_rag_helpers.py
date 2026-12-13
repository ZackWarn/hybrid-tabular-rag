import unittest
from unittest.mock import MagicMock, patch

from rank_bm25 import BM25Okapi

from src.rag.redaction import parse_redacted_records, redact_sensitive_values
from src.rag.retrieval import (
    RETRIEVAL_TOP_K,
    chunk_search_text,
    reciprocal_rank_fusion,
    tokenize_with_ngrams,
)
from src.rag.vector_store import VectorStore


class RetrievalTests(unittest.TestCase):
    def test_rrf_promotes_a_result_ranked_well_by_both_retrievers(self):
        ranked = reciprocal_rank_fusion(
            dense_scores=[0.9, 0.8, 0.2],
            lexical_scores=[0.0, 2.0, 1.0],
            top_k=2,
        )

        self.assertEqual([item[0] for item in ranked], [1, 0])

    def test_table_search_text_includes_field_names_and_values(self):
        text = chunk_search_text("table_row", {"Name": "Ada", "Dept": "Science"})

        self.assertEqual(text, "Name Ada Dept Science")
        self.assertIn("new_york", tokenize_with_ngrams("New York"))

    def test_bm25_ranks_exact_field_and_name_terms(self):
        documents = [
            tokenize_with_ngrams("Name Ada Department Science"),
            tokenize_with_ngrams("Name Grace Department Mathematics"),
            tokenize_with_ngrams("Name Alan Department Physics"),
        ]
        scores = BM25Okapi(documents).get_scores(
            tokenize_with_ngrams("Ada Science")
        )

        self.assertGreater(scores[0], scores[1])

    def test_rrf_rejects_mismatched_score_lists(self):
        with self.assertRaises(ValueError):
            reciprocal_rank_fusion([0.5], [])

    def test_rrf_defaults_to_top_10_chunks(self):
        scores = [float(i) for i in range(15)]
        ranked = reciprocal_rank_fusion(scores, scores)

        self.assertEqual(RETRIEVAL_TOP_K, 10)
        self.assertEqual(len(ranked), 10)
        self.assertEqual([item[0] for item in ranked], list(range(14, 4, -1)))

    @patch("src.rag.vector_store.register_vector")
    @patch("src.rag.vector_store.psycopg2.connect")
    def test_vector_store_search_defaults_to_top_10(self, mock_connect, _mock_register):
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            (f"c{i}", "d1", "doc.pdf", "text", {"text": f"chunk {i}"}, 0.9 - i * 0.01)
            for i in range(15)
        ]
        mock_connect.return_value.cursor.return_value.__enter__.return_value = mock_cursor

        store = VectorStore("postgresql://user:pass@localhost:5432/db")
        results = store.search([0.1, 0.2])

        self.assertEqual(mock_cursor.execute.call_args.args[1][2], 10)
        self.assertEqual(len(results), 10)
        with self.assertRaises(ValueError):
            store.search([0.1, 0.2], top_k=0)

    @patch("src.api.routes_process.VectorStore")
    @patch("src.api.routes_process.EmbeddingModel")
    def test_search_semantic_chunks_requests_and_returns_at_most_10(
        self, mock_embedder_cls, mock_store_cls
    ):
        from src.api import routes_process

        mock_embedder_cls.return_value.embed.return_value = [0.5, 0.5]
        mock_store_cls.return_value.search.return_value = [
            {
                "chunk_id": f"c{i}",
                "document_id": "d1",
                "source": "doc.pdf",
                "content_type": "text",
                "content_json": {"text": f"chunk {i}"},
                "similarity": 0.9,
            }
            for i in range(12)
        ]

        results = routes_process._search_semantic_chunks("query")

        mock_store_cls.return_value.search.assert_called_once_with([0.5, 0.5], top_k=10)
        self.assertEqual(len(results), 10)

    @patch("src.api.routes_process.psycopg2.connect")
    @patch("src.api.routes_process.EmbeddingModel")
    def test_search_custom_chunks_returns_only_10_chunks(
        self, mock_embedder_cls, mock_connect
    ):
        from src.api import routes_process

        mock_embedder_cls.return_value.embed.return_value = [1.0, 0.0]
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            (
                f"c{i}",
                "d1",
                "doc.pdf",
                "table_row",
                {"Name": f"Person {i}", "Role": "Engineer" if i < 10 else "Other"},
                "[1.0, 0.0]" if i < 12 else "[0.0, 1.0]",
            )
            for i in range(15)
        ]
        mock_connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value = mock_cursor

        results = routes_process._search_custom_chunks("Engineer")

        self.assertEqual(len(results), 10)


class RedactionTests(unittest.TestCase):
    def test_redacts_sensitive_fields_and_free_text(self):
        record = {
            "Email Address": "ada@example.com",
            "Department": "Science",
            "Notes": "Contact ada@example.com; GPA: 3.8",
        }

        redacted = redact_sensitive_values(record)

        self.assertEqual(redacted["Email Address"], "[REDACTED]")
        self.assertEqual(redacted["Department"], "[REDACTED]")
        self.assertNotIn("ada@example.com", redacted["Notes"])
        self.assertNotIn("3.8", redacted["Notes"])

    def test_parses_fenced_json_and_checks_record_count(self):
        result = parse_redacted_records(
            '```json\n[{"email": "ada@example.com"}]\n```',
            original_records=[{"email": "ada@example.com"}],
        )
        self.assertEqual(result, [{"email": "[REDACTED]"}])

        with self.assertRaises(ValueError):
            parse_redacted_records("not json", original_records=[{"name": "Ada"}])
        with self.assertRaises(ValueError):
            parse_redacted_records("[]", original_records=[{"name": "Ada"}])
        with self.assertRaises(ValueError):
            parse_redacted_records(
                '[{"name": "Eve"}]',
                original_records=[{"name": "Ada"}],
            )


if __name__ == "__main__":
    unittest.main()
