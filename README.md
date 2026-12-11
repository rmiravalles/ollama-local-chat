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
they are installed, the application can work offline with a local model.

## GitHub Codespaces

The repository includes a devcontainer for Codespaces. It starts the chat app
and a private Ollama service together. On startup, Ollama downloads the
`qwen2.5:1.5b` model if needed, creates the optional `qwen-zen` assistant from
the included `Modelfile`, and loads the base model into memory. The initial
startup takes longer while the model downloads. Ollama's named volume keeps
downloaded models when the Codespace is stopped and restarted.

Open port 5000 in the Codespace to use the chat. The Ollama API is available
only to the devcontainer services; it is not forwarded as a public port.
Codespaces runs this CPU-only by default, so generation may be slower than on
a machine with a supported GPU.

Running `python app.py` outside Codespaces continues to use the local Ollama
service configured in `.env`; its default bind address remains `127.0.0.1`.

## Choosing a model

A **local LLM** runs on your own hardware, so inference can happen offline and
your prompts stay on your machine. A **cloud model** runs on a provider's
servers: it needs a network connection, sends prompts to the provider, and may
offer more capable models without requiring powerful local hardware.

Ollama can use cloud models even through its local API. This app restricts its
connection to that API, but does not itself prevent Ollama from using the
cloud. For local-only inference, choose a local model and
[disable Ollama's cloud features](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)
in the Ollama service; restart Ollama after changing its configuration.

**Quick decision guide:**

- **Limited RAM or CPU-only:** start with [qwen2.5:1.5b](https://ollama.com/library/qwen2.5:1.5b)
  or [llama3.2:1b](https://ollama.com/library/llama3.2:1b).
- **More memory or a supported GPU:** try [llama3.2:3b](https://ollama.com/library/llama3.2:3b)
  or [qwen2.5:7b](https://ollama.com/library/qwen2.5:7b) for a potential quality improvement.

Larger models generally need more memory and can be slower. Actual requirements
depend on quantization, context length, and available RAM/VRAM; download size
alone is not the memory requirement. Pull a model with `ollama pull <model>`,
then set its exact name as `OLLAMA_MODEL_NAME` in `.env`.

## Setup

```bash
# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate
# Install required Python packages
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
is connected as `127.0.0.1`. The API key is required by the client; local Ollama commonly uses `ollama`.

### Optional Zen assistant

Create the customized model from the included `Modelfile`:

```bash
ollama create qwen-zen -f Modelfile
```

It uses `qwen2.5:1.5b`, a temperature of 0.9, and a context length of 8,192
tokens (`num_ctx`), with a soothing, pragmatic persona that includes a short
and practical advice on mindfulness and well-being practices in each response,
backed by sayings of Zen masters. These are instructions, not guarantees of
model behavior. Adjust the `num_ctx` parameter in the `Modelfile` if you need a
different context length; 8,192 is a balanced default for everyday use. Edit the
`FROM`, `PARAMETER`, or `SYSTEM` entries to customize the model, then rerun the
create command. If your configured base model differs from `qwen2.5:1.5b`,
change `FROM` to match it before creating the Zen model. If you give the created
model a different name, set
`OLLAMA_ZEN_MODEL_NAME` in `.env` to that name.

## Run and use

```bash
python app.py
```

Open <http://127.0.0.1:5000>. The app checks Ollama and the configured model
at startup. Type a message and select **Send**; choose **New chat** for a new
conversation, or select an existing conversation to continue it. When starting
a chat, choose either the configured base model or the Zen assistant. The
choice is saved for that conversation and cannot be changed later; existing
chats use the configured base model when the app first starts after the upgrade. The
base model remains available without creating the Zen model. **Delete
chat** deletes the selected conversation and its messages from the database.
The app shows **Thinking...** while it waits for a response.
If generation fails, the prompt remains available to retry and is not saved
as a completed turn.

## Local data and privacy

- The application binds to `127.0.0.1`, uses a loopback Ollama endpoint, and
  does not use HTTP proxy environment settings or follow Ollama redirects.
- Conversations are stored in `instance/chats.sqlite3`.
- The database is local but **not encrypted**. Protect your user account and
  disk; other processes with access to the database can read your chats.
- Deleting a chat does not guarantee forensic erasure from the disk or backups.
  Stop the app before manually backing up or deleting the database.
- JavaScript and CSS are bundled locally in `static/vendor/` with their
  licenses. The content security policy blocks automatic remote images and
  other external resources. Clicking a link can still navigate the browser
  away from the application.

This is a single-user local application, not a hardened multi-user server.
**Do not expose it or Ollama to an untrusted network.**

## Tests

Run the local tests without a running model or network access:

```bash
python -m unittest discover -s tests -v
```

The chat interface tests also require Node.js:

```bash
node --test tests/test_chat.js
```

## Troubleshooting

- **Missing configuration:** check `.env` for all three required variables.
- **Model unavailable:** run `ollama list` and pull or select the correct model.
  For the Zen assistant, create it with `ollama create qwen-zen -f Modelfile`.
- **Ollama unreachable:** ensure the local service is running and the URL and
  port are correct.
- **Database error:** check permissions and available space in `instance/`.
- **Slow or failed generation:** retry; the app reports timeouts and API errors
  without adding the failed prompt to chat history.
