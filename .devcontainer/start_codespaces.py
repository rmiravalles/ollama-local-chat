import json
import os
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener


api_url = os.environ["OLLAMA_API_URL"].rstrip("/")
model_name = os.environ["OLLAMA_MODEL_NAME"]
zen_model_name = os.environ["OLLAMA_ZEN_MODEL_NAME"]
http = build_opener(ProxyHandler({}))


def request_json(path, payload=None, *, timeout=30):
    data = None if payload is None else json.dumps(payload).encode()
    request = Request(
        f"{api_url}{path}",
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    with http.open(request, timeout=timeout) as response:
        return json.load(response)


def wait_for_ollama():
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        try:
            request_json("/api/version", timeout=5)
            return
        except (URLError, TimeoutError) as error:
            print(f"Waiting for Ollama: {error}", flush=True)
            time.sleep(5)
    raise TimeoutError("Ollama did not become ready within 10 minutes.")


def installed_models():
    return {entry["name"] for entry in request_json("/api/tags").get("models", [])}


def has_model(name, models):
    return name in models or f"{name}:latest" in models


def ensure_models():
    models = installed_models()
    if not has_model(model_name, models):
        print(f"Downloading Ollama model {model_name}...", flush=True)
        request_json("/api/pull", {"model": model_name, "stream": False}, timeout=3600)
        models = installed_models()
        if not has_model(model_name, models):
            raise RuntimeError(f"Ollama did not install model '{model_name}'.")

    if zen_model_name != model_name and not has_model(zen_model_name, models):
        modelfile = Path("Modelfile").read_text(encoding="utf-8")
        print(f"Creating Ollama model {zen_model_name} from Modelfile...", flush=True)
        request_json(
            "/api/create",
            {"model": zen_model_name, "modelfile": modelfile, "stream": False},
            timeout=1800,
        )
        models = installed_models()
        if not has_model(zen_model_name, models):
            raise RuntimeError(f"Ollama did not create model '{zen_model_name}'.")


def warm_load_model():
    print(f"Loading {model_name} into memory...", flush=True)
    request_json(
        "/api/generate",
        {"model": model_name, "prompt": "", "keep_alive": -1, "stream": False},
        timeout=600,
    )
    print(f"Ollama model {model_name} is ready.", flush=True)


if __name__ == "__main__":
    wait_for_ollama()
    ensure_models()
    warm_load_model()
    os.execv(sys.executable, [sys.executable, "app.py"])
