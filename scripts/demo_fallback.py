"""Force the Ollama -> Anthropic fallback and show which backend answered.

The timeout is pinned to 1 second, far below Ollama's measured 78s floor, so
the fallback is guaranteed to fire. With ANTHROPIC_API_KEY set this calls the
real API; without one it routes to a local stub so the request shape is still
visible.

    python scripts/demo_fallback.py
"""

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import django

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.test import override_settings  # noqa: E402

from apps.core.llm import complete_json  # noqa: E402
from apps.rag.classification import CLASSIFICATION_PROMPT, CLASSIFICATION_SCHEMA  # noqa: E402

CAPTURED = {}


class StubAnthropic(BaseHTTPRequestHandler):
    """Speaks just enough of POST /v1/messages to inspect the real request."""

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        CAPTURED["path"] = self.path
        CAPTURED["auth_header_present"] = "x-api-key" in {k.lower() for k in self.headers}
        CAPTURED["body"] = json.loads(body)

        payload = json.dumps({
            "id": "msg_stub",
            "type": "message",
            "role": "assistant",
            "model": CAPTURED["body"]["model"],
            "content": [{
                "type": "text",
                "text": json.dumps({
                    "status": "supported",
                    "explanation": "Data Center revenue rose sharply year over year.",
                    "quote": "Data Center revenue was $30.8 billion, up 112% from a year ago",
                }),
            }],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 100, "output_tokens": 50},
        }).encode()

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


def main():
    live = bool(os.environ.get("ANTHROPIC_API_KEY"))
    server = None

    if not live:
        server = HTTPServer(("127.0.0.1", 8931), StubAnthropic)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        os.environ["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:8931"
        api_key = "sk-ant-stub"
        print("No ANTHROPIC_API_KEY set — routing the fallback to a local stub.\n")
    else:
        api_key = os.environ["ANTHROPIC_API_KEY"]
        print("ANTHROPIC_API_KEY found — calling the real Anthropic API.\n")

    rendered = CLASSIFICATION_PROMPT.invoke({
        "claim": "NVIDIA Data Center revenue grew year over year.",
        "company": "NVDA",
        "evidence": "Passage 1 [Item 7]:\nData Center revenue was $30.8 billion, "
                    "up 112% from a year ago, driven by demand for Hopper GPUs.",
    })

    # 1 second is far below Ollama's measured 78s floor, so the timeout is certain.
    with override_settings(LLM_TIMEOUT_SECONDS=1, ANTHROPIC_API_KEY=api_key):
        start = time.time()
        raw, backend = complete_json(rendered, schema=CLASSIFICATION_SCHEMA)
        elapsed = time.time() - start

    print(f"backend  : {backend}")
    print(f"elapsed  : {elapsed:.2f}s")
    print(f"answer   : {raw}\n")

    if CAPTURED:
        body = CAPTURED["body"]
        print("--- what actually went over the wire ---")
        print(f"POST {CAPTURED['path']}  (x-api-key sent: {CAPTURED['auth_header_present']})")
        print(f"model        : {body['model']}")
        print(f"output_config: {json.dumps(body.get('output_config'))[:120]}")
        print(f"system       : {str(body.get('system'))[:70]}...")
        print(f"messages     : {len(body['messages'])} × {body['messages'][0]['role']}")

    if server:
        server.shutdown()

    assert backend == "anthropic", f"expected anthropic, got {backend}"
    print("\nOK — Ollama timed out and Anthropic answered.")


if __name__ == "__main__":
    main()
