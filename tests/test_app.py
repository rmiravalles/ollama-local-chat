import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app as chat_app
import httpx


class FakeCompletions:
    def __init__(self):
        self.messages = []
        self.models = []
        self.error = None

    def create(self, *, model, messages):
        if self.error:
            raise self.error
        self.messages.append(messages)
        self.models.append(model)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Local answer"))]
        )


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(hasattr(chat_app, "create_app"), "application factory is missing")
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = str(Path(self.directory.name) / "chat.sqlite3")
        self.completions = FakeCompletions()
        client = SimpleNamespace(chat=SimpleNamespace(completions=self.completions))
        self.settings = {
            "TESTING": True,
            "DATABASE": self.database,
            "OLLAMA_BASE_URL": "http://127.0.0.1:11434/v1",
            "OLLAMA_MODEL_NAME": "test-model",
            "OLLAMA_API_KEY": "ollama",
        }
        self.app = chat_app.create_app(self.settings, ollama_client=client)
        self.browser = self.app.test_client()

    def test_chat_persists_across_application_restarts(self):
        response = self.browser.post("/", data={"message": "First question"})
        self.assertEqual(response.status_code, 302)
        location = response.headers["Location"]
        second_app = chat_app.create_app(
            self.settings,
            ollama_client=SimpleNamespace(chat=SimpleNamespace(completions=self.completions)),
        )
        response = second_app.test_client().get(location)
        self.assertIn(b"First question", response.data)
        self.assertIn(b"Local answer", response.data)
        self.assertNotIn(b"chat_history", response.headers.get("Set-Cookie", "").encode())

    def test_multiple_conversations_and_deletion(self):
        first = self.browser.post("/", data={"message": "First conversation"}).location
        second = self.browser.post("/", data={"message": "Second conversation"}).location
        self.assertNotEqual(first, second)
        self.assertIn(b"First conversation", self.browser.get(second).data)
        self.assertIn(b"Second conversation", self.browser.get(first).data)
        self.browser.post(first + "/delete")
        self.assertEqual(self.browser.get(first).status_code, 404)
        self.assertIn(b"Second conversation", self.browser.get(second).data)

    def test_follow_up_sends_saved_history_to_model(self):
        location = self.browser.post("/", data={"message": "First"}).location
        self.browser.post(location, data={"message": "Follow up"})
        self.assertEqual(
            self.completions.messages[-1],
            [
                {"role": "user", "content": "First"},
                {"role": "assistant", "content": "Local answer"},
                {"role": "user", "content": "Follow up"},
            ],
        )

    def test_selected_model_is_remembered_for_conversation(self):
        response = self.browser.post("/", data={"message": "Hello", "model": "zen"})
        self.assertEqual(response.status_code, 302)
        location = response.location
        self.assertEqual(self.completions.models[-1], "qwen-zen")
        self.assertIn(b"qwen-zen", self.browser.get(location).data)
        self.browser.post(location, data={"message": "Again", "model": "base"})
        self.assertEqual(self.completions.models[-1], "qwen-zen")
        second_app = chat_app.create_app(
            self.settings,
            ollama_client=SimpleNamespace(chat=SimpleNamespace(completions=self.completions)),
        )
        second_app.test_client().post(location, data={"message": "After restart"})
        self.assertEqual(self.completions.models[-1], "qwen-zen")

    def test_failed_zen_request_preserves_selection_for_retry(self):
        self.completions.error = chat_app.openai.APIConnectionError(request=None)
        response = self.browser.post("/", data={"message": "Hello", "model": "zen"})
        self.assertEqual(response.status_code, 503)
        self.assertIn(b'value="zen" selected', response.data)
        self.assertIn(b"Hello", response.data)

    def test_unknown_model_selection_is_rejected(self):
        response = self.browser.post("/", data={"message": "Hello", "model": "other-model"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.completions.messages, [])

    def test_existing_database_conversations_use_configured_base_model(self):
        legacy_database = str(Path(self.directory.name) / "legacy.sqlite3")
        with sqlite3.connect(legacy_database) as db:
            db.executescript("""
                CREATE TABLE conversations (id INTEGER PRIMARY KEY, title TEXT NOT NULL);
                CREATE TABLE messages (
                    id INTEGER PRIMARY KEY,
                    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL
                );
                INSERT INTO conversations VALUES (1, 'Old chat');
                INSERT INTO messages VALUES (1, 1, 'user', 'Old question');
            """)
        settings = {**self.settings, "DATABASE": legacy_database}
        app = chat_app.create_app(
            settings, ollama_client=SimpleNamespace(chat=SimpleNamespace(completions=self.completions))
        )
        response = app.test_client().post("/chat/1", data={"message": "Continue"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.completions.models[-1], "test-model")
        self.assertEqual(self.completions.messages[-1][0]["content"], "Old question")
        settings["OLLAMA_MODEL_NAME"] = "new-base"
        restarted = chat_app.create_app(
            settings, ollama_client=SimpleNamespace(chat=SimpleNamespace(completions=self.completions))
        )
        restarted.test_client().post("/chat/1", data={"message": "Continue again"})
        self.assertEqual(self.completions.models[-1], "test-model")

    def test_failure_does_not_save_unanswered_message(self):
        location = self.browser.post("/", data={"message": "Good"}).location
        self.completions.error = chat_app.openai.APIConnectionError(request=None)
        response = self.browser.post(location, data={"message": "Failed question"})
        self.assertIn(b"Failed question", response.data)
        self.assertIn(b"Ollama", response.data)
        self.completions.error = None
        self.browser.post(location, data={"message": "Retry"})
        self.assertNotIn("Failed question", str(self.completions.messages[-1]))

    def test_empty_message_is_rejected(self):
        response = self.browser.post("/", data={"message": "  "})
        self.assertIn(b"Please enter", response.data)
        self.assertEqual(self.completions.messages, [])

    def test_remote_ollama_endpoint_is_rejected(self):
        self.settings["OLLAMA_BASE_URL"] = "https://example.com/v1"
        with self.assertRaisesRegex(ValueError, "local"):
            chat_app.create_app(self.settings, ollama_client=object())

    def test_devcontainer_ollama_service_endpoint_is_allowed(self):
        self.settings["OLLAMA_BASE_URL"] = "http://ollama:11434/v1"
        chat_app.create_app(self.settings, ollama_client=object())

    def test_ollama_service_requires_its_internal_http_endpoint(self):
        for address in ("https://ollama:11434/v1", "http://ollama:11435/v1"):
            with self.subTest(address=address), self.assertRaises(ValueError):
                chat_app.validate_local_url(address)

    def test_codespaces_forwarded_hostname_is_trusted(self):
        with patch.dict(chat_app.os.environ, {"CODESPACES": "true"}):
            app = chat_app.create_app(
                self.settings, ollama_client=SimpleNamespace(chat=SimpleNamespace())
            )
        response = app.test_client().get("/", headers={"Host": "repo-5000.app.github.dev"})
        self.assertEqual(response.status_code, 200)

    def test_page_uses_only_local_assets(self):
        response = self.browser.get("/")
        self.assertNotIn(b"cdn.jsdelivr.net", response.data)
        self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])
        self.assertIn("img-src 'self' data:", response.headers["Content-Security-Policy"])
        for asset in ("marked.min.js", "purify.min.js", "highlight.min.js", "github.min.css"):
            asset_response = self.browser.get("/static/vendor/" + asset)
            self.assertEqual(asset_response.status_code, 200)
            asset_response.close()

    def test_untrusted_host_is_rejected(self):
        response = self.browser.get("/", headers={"Host": "attacker.example"})
        self.assertEqual(response.status_code, 400)

    def test_cross_origin_post_is_rejected(self):
        response = self.browser.post(
            "/", data={"message": "Do not send"}, headers={"Origin": "https://example.com"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.completions.messages, [])

    def test_failed_database_open_is_reported(self):
        Path(self.database).unlink()
        Path(self.database).mkdir()
        response = self.browser.get("/")
        self.assertEqual(response.status_code, 500)
        self.assertIn(b"local chat database", response.data)

    def test_rejects_malformed_and_remote_endpoints(self):
        for address in (
            "http://localhost.example.com/v1",
            "http://127.0.0.1@remote.example/v1",
            "http://192.168.1.1:11434/v1",
            "http://[2001:db8::1]/v1",
            "file:///etc/passwd",
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                chat_app.validate_local_url(address)

    def test_model_redirect_is_not_followed(self):
        requests = []

        def respond(request):
            requests.append(str(request.url))
            return httpx.Response(307, headers={"Location": "https://remote.example/v1/chat/completions"})

        transport = httpx.MockTransport(respond)
        with patch.object(httpx.Client, "_init_transport", return_value=transport):
            app = chat_app.create_app(self.settings)
        response = app.test_client().post("/", data={"message": "private text"})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(requests, ["http://127.0.0.1:11434/v1/chat/completions"])

    def test_localhost_is_resolved_without_dns(self):
        requests = []
        transport = httpx.MockTransport(
            lambda request: (
                requests.append(str(request.url))
                or httpx.Response(200, json={
                    "id": "test", "object": "chat.completion", "created": 1,
                    "model": "test-model",
                    "choices": [{"index": 0, "finish_reason": "stop",
                                 "message": {"role": "assistant", "content": "Local answer"}}],
                })
            )
        )
        self.settings["OLLAMA_BASE_URL"] = "http://localhost:11434/v1"
        with patch.object(httpx.Client, "_init_transport", return_value=transport):
            app = chat_app.create_app(self.settings)
        response = app.test_client().post("/", data={"message": "private text"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(requests, ["http://127.0.0.1:11434/v1/chat/completions"])

    def test_unexpected_api_failure_is_reported_without_losing_prompt(self):
        request = httpx.Request("POST", "http://127.0.0.1:11434/v1/chat/completions")
        self.completions.error = chat_app.openai.APIError("invalid response", request, body=None)
        response = self.browser.post("/", data={"message": "My question"})
        self.assertEqual(response.status_code, 502)
        self.assertIn(b"My question", response.data)

    def test_malformed_model_response_is_reported_without_saving(self):
        self.completions.create = lambda **kwargs: SimpleNamespace(
            choices=[SimpleNamespace(message=None)]
        )
        response = self.browser.post("/", data={"message": "My question"})
        self.assertEqual(response.status_code, 502)
        self.assertIn(b"My question", response.data)
        self.assertNotIn(b"/chat/", self.browser.get("/").data)


if __name__ == "__main__":
    unittest.main()
