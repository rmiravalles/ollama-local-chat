# Ollama local chat

A local-first browser chat for models running in Ollama on the same machine.
Flask sends messages to Ollama's OpenAI-compatible API and saves conversations
in SQLite. The interface supports multiple chats and Markdown with highlighted
code.

## Requirements

- Python 3.10 or newer
- Ollama installed and running on this machine
- An Ollama model already downloaded locally

Installing software, Python packages, and models requires network access. Once
they are installed, using the application does not require internet access.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Install Ollama using the instructions at <https://ollama.com/download>. Start
Ollama if it is not already running and pull a model:

```bash
ollama serve
# In another terminal:
ollama pull qwen2.5:1.5b
```

Create a `.env` file in the project directory:

```env
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL_NAME=qwen2.5:1.5b
OLLAMA_API_KEY=ollama
```

The base URL must use `localhost` or a numeric loopback address. `localhost`
is connected as `127.0.0.1`; use `[::1]` explicitly for an IPv6-only Ollama
server. Remote Ollama endpoints and HTTP redirects are not supported. The API
key is required by the client; local Ollama commonly uses `ollama`.

## Run and use

```bash
python app.py
```

Open <http://127.0.0.1:5000>. The app checks Ollama and the configured model
at startup. Type a message and select **Send**; choose **New chat** for a new
conversation, or select an existing conversation to continue it. **Delete
chat** deletes the selected conversation and its messages from the database.
If generation fails, the prompt remains available to retry and is not saved
as a completed turn.

## Local data and privacy

- The application binds to `127.0.0.1`, uses a loopback Ollama endpoint, and
  does not use HTTP proxy environment settings or follow Ollama redirects.
- Conversations are stored in `instance/chats.sqlite3`, not browser cookies.
  The database is local but **not encrypted**. Protect your user account and
  disk; other processes with access to the database can read your chats.
- Deleting a chat does not guarantee forensic erasure from the disk or backups.
  Stop the app before manually backing up or deleting the database.
- JavaScript and CSS are bundled locally in `static/vendor/` with their
  licenses. The content security policy blocks automatic remote images and
  other external resources. Clicking a link can still navigate the browser
  away from the application.
- Previous versions stored chat history in a browser cookie. Those chats are
  not automatically imported.

This is a single-user local application, not a hardened multi-user server.
Do not expose it or Ollama to an untrusted network.

## Tests

Run the local tests without a running model or network access:

```bash
python -m unittest discover -s tests -v
```

## Troubleshooting

- **Missing configuration:** check `.env` for all three required variables.
- **Model unavailable:** run `ollama list` and pull or select the correct model.
- **Ollama unreachable:** ensure the local service is running and the URL and
  port are correct.
- **Database error:** check permissions and available space in `instance/`.
- **Slow or failed generation:** retry; the app reports timeouts and API errors
  without adding the failed prompt to chat history.
