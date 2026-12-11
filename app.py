import ipaddress
import os
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import openai
from dotenv import load_dotenv
from flask import Flask, abort, g, redirect, render_template, request, url_for


def validate_local_url(value: str) -> None:
    try:
        url = urlsplit(value)
        hostname = url.hostname
        port = url.port
        if not hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError
    except ValueError:
        raise ValueError(
            "OLLAMA_BASE_URL must use a local loopback address or the devcontainer Ollama service."
        ) from None
    if hostname.lower() == "ollama":
        if url.scheme == "http" and port == 11434:
            return
        raise ValueError(
            "OLLAMA_BASE_URL must use a local loopback address or the devcontainer Ollama service."
        )
    try:
        local = hostname.lower() == "localhost" or ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        local = False
    if not local or url.scheme not in ("http", "https"):
        raise ValueError(
            "OLLAMA_BASE_URL must use a local loopback address or the devcontainer Ollama service."
        )


def create_app(config=None, *, ollama_client=None):
    load_dotenv()
    trusted_hosts = ["localhost", "127.0.0.1", "[::1]"]
    if os.getenv("CODESPACES", "").lower() == "true":
        trusted_hosts.append(".app.github.dev")
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATABASE=str(Path(app.instance_path) / "chats.sqlite3"),
        OLLAMA_BASE_URL=os.getenv("OLLAMA_BASE_URL"),
        OLLAMA_MODEL_NAME=os.getenv("OLLAMA_MODEL_NAME"),
        OLLAMA_ZEN_MODEL_NAME=os.getenv("OLLAMA_ZEN_MODEL_NAME", "qwen-zen"),
        OLLAMA_API_KEY=os.getenv("OLLAMA_API_KEY"),
        APP_HOST=os.getenv("APP_HOST", "127.0.0.1"),
        MAX_CONTENT_LENGTH=1024 * 1024,
        TRUSTED_HOSTS=trusted_hosts,
    )
    if config:
        app.config.update(config)
    for name in ("OLLAMA_BASE_URL", "OLLAMA_MODEL_NAME", "OLLAMA_API_KEY"):
        if not app.config[name]:
            raise RuntimeError(f"Missing required environment variable '{name}'.")
    validate_local_url(app.config["OLLAMA_BASE_URL"])

    if ollama_client is None:
        base_url = urlsplit(app.config["OLLAMA_BASE_URL"])
        if base_url.hostname.lower() == "localhost":
            port = f":{base_url.port}" if base_url.port is not None else ""
            base_url = base_url._replace(netloc=f"127.0.0.1{port}")
        ollama_client = openai.OpenAI(
            base_url=base_url.geturl(),
            api_key=app.config["OLLAMA_API_KEY"],
            timeout=120.0,
            max_retries=0,
            http_client=httpx.Client(trust_env=False, follow_redirects=False),
        )
    app.extensions["ollama_client"] = ollama_client

    database_path = Path(app.config["DATABASE"])
    database_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(database_path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    with sqlite3.connect(database_path) as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                model_name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL
            );
            """
        )
        db.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in db.execute("PRAGMA table_info(conversations)")}
        if "model_name" not in columns:
            db.execute("ALTER TABLE conversations ADD COLUMN model_name TEXT")
            db.execute(
                "UPDATE conversations SET model_name = ?",
                (app.config["OLLAMA_MODEL_NAME"],),
            )

    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.after_request
    def secure_response(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.before_request
    def reject_cross_origin_posts():
        if request.method == "POST":
            origin = request.headers.get("Origin")
            if origin and origin != request.host_url.rstrip("/"):
                abort(403)

    @app.errorhandler(sqlite3.Error)
    def database_error(error):
        app.logger.error("Chat database error: %s", error)
        return "Unable to access the local chat database. Check its permissions and available space.", 500

    def render_chat(conversation_id=None, *, error="", prompt="", status=200):
        db = get_db()
        conversations = db.execute(
            "SELECT id, title FROM conversations ORDER BY id DESC"
        ).fetchall()
        history = []
        model_name = None
        if conversation_id is not None:
            conversation = db.execute(
                "SELECT model_name FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            if conversation is None:
                abort(404)
            model_name = conversation["model_name"]
            history = db.execute(
                "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id",
                (conversation_id,),
            ).fetchall()
        return render_template(
            "index.html",
            conversations=conversations,
            conversation_id=conversation_id,
            chat_history=history,
            error=error,
            prompt=prompt,
            model_name=model_name,
            base_model_name=app.config["OLLAMA_MODEL_NAME"],
            zen_model_name=app.config["OLLAMA_ZEN_MODEL_NAME"],
            model_choice=request.form.get("model", "base"),
            base_url=app.config["OLLAMA_BASE_URL"],
        ), status

    @app.route("/", methods=["GET", "POST"])
    @app.route("/chat/<int:conversation_id>", methods=["GET", "POST"])
    def index(conversation_id=None):
        if request.method == "GET":
            return render_chat(conversation_id)
        if conversation_id is None:
            model_choices = {
                "base": app.config["OLLAMA_MODEL_NAME"],
                "zen": app.config["OLLAMA_ZEN_MODEL_NAME"],
            }
            model_choice = request.form.get("model", "base")
            if model_choice not in model_choices:
                abort(400, "Invalid model selection.")
            model_name = model_choices[model_choice]
        message = request.form.get("message", "").strip()
        if not message:
            return render_chat(conversation_id, error="Please enter a message before sending.")
        db = get_db()
        if conversation_id is not None:
            conversation = db.execute(
                "SELECT model_name FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            if conversation is None:
                abort(404)
            model_name = conversation["model_name"]
            history = [dict(row) for row in db.execute(
                "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id",
                (conversation_id,),
            )]
        else:
            history = []
        try:
            response = ollama_client.chat.completions.create(
                model=model_name,
                messages=history + [{"role": "user", "content": message}],
            )
            choices = getattr(response, "choices", None)
            first_message = getattr(choices[0], "message", None) if isinstance(choices, list) and choices else None
            response_text = getattr(first_message, "content", None)
            if not isinstance(response_text, str) or not response_text.strip():
                raise ValueError("Ollama returned an empty or malformed response.")
        except openai.APITimeoutError:
            app.logger.warning("Ollama request timed out")
            return render_chat(conversation_id, error="Ollama timed out. Please retry.", prompt=message, status=504)
        except openai.APIConnectionError:
            app.logger.warning("Ollama is unreachable")
            return render_chat(conversation_id, error="Could not connect to Ollama. Check that it is running.", prompt=message, status=503)
        except openai.APIStatusError as error:
            app.logger.warning("Ollama returned HTTP %s", error.status_code)
            return render_chat(conversation_id, error="Ollama could not generate a response. Check the selected model.", prompt=message, status=502)
        except openai.APIError:
            app.logger.exception("Ollama returned an invalid response")
            return render_chat(conversation_id, error="Ollama returned an invalid response. Please retry.", prompt=message, status=502)
        except ValueError:
            app.logger.warning("Ollama returned an empty or malformed response")
            return render_chat(conversation_id, error="Ollama returned an empty or invalid response. Please retry.", prompt=message, status=502)

        with db:
            db.execute("BEGIN IMMEDIATE")
            if conversation_id is None:
                conversation_id = db.execute(
                    "INSERT INTO conversations (title, model_name) VALUES (?, ?)",
                    (message[:80], model_name),
                ).lastrowid
            else:
                current = [dict(row) for row in db.execute(
                    "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id",
                    (conversation_id,),
                )]
                if current != history or not db.execute(
                    "SELECT id FROM conversations WHERE id = ?", (conversation_id,)
                ).fetchone():
                    return render_chat(None, error="Conversation changed while generating. Please retry.", prompt=message, status=409)
            db.executemany(
                "INSERT INTO messages (conversation_id, role, content) VALUES (?, ?, ?)",
                [(conversation_id, "user", message), (conversation_id, "assistant", response_text)],
            )
        return redirect(url_for("index", conversation_id=conversation_id))

    @app.post("/chat/<int:conversation_id>/delete")
    def delete_conversation(conversation_id):
        db = get_db()
        with db:
            cursor = db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        if not cursor.rowcount:
            abort(404)
        return redirect(url_for("index"))

    return app


if __name__ == "__main__":
    app = create_app()
    try:
        models = app.extensions["ollama_client"].models.list()
    except openai.APIError as error:
        raise SystemExit(f"Could not connect to Ollama: {error}") from error
    if app.config["OLLAMA_MODEL_NAME"] not in {model.id for model in models.data}:
        raise SystemExit(f"Model '{app.config['OLLAMA_MODEL_NAME']}' is not available in Ollama.")
    app.run(host=app.config["APP_HOST"], debug=False)
