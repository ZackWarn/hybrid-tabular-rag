import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException
from pymongo.errors import ServerSelectionTimeoutError

from src.api.routes_conversations import (
    ConversationPayload,
    list_conversations,
    save_conversation,
)


class ConversationRouteTests(unittest.TestCase):
    @patch("src.api.routes_conversations._collection")
    def test_saves_messages_as_a_session_document(self, collection_factory):
        collection = collection_factory.return_value
        payload = ConversationPayload(
            title="Research",
            createdAt=123,
            messages=[{"id": "m1", "role": "user", "content": "Question"}],
        )

        result = save_conversation("session-1", payload)

        self.assertEqual(result, {"session_id": "session-1", "saved": True})
        update = collection.update_one.call_args
        self.assertEqual(update.args[0], {"session_id": "session-1"})
        self.assertEqual(update.args[1]["$set"]["messages"][0]["id"], "m1")
        self.assertTrue(update.kwargs["upsert"])

    @patch("src.api.routes_conversations._collection")
    def test_lists_conversations_from_the_sorted_collection(self, collection_factory):
        conversations = [{"session_id": "session-1", "title": "Research"}]
        collection_factory.return_value.find.return_value.sort.return_value = conversations

        self.assertEqual(list_conversations(), conversations)

    @patch("src.api.routes_conversations._collection")
    def test_reports_database_unavailability(self, collection_factory):
        collection_factory.return_value.find.side_effect = ServerSelectionTimeoutError(
            "unavailable"
        )

        with self.assertLogs("src.api.routes_conversations", level="ERROR"):
            with self.assertRaises(HTTPException) as raised:
                list_conversations()

        self.assertEqual(raised.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
