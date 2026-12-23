"""A stand-in for the Gemini HTTP API, for testing the real SDK path without credentials. It is not a model.

    python tests/ai/stub_gemini.py 9999
Then start a second API with GEMINI_API_KEY=stub, GOOGLE_GENAI_USE_VERTEXAI=false and GOOGLE_GEMINI_BASE_URL=http://127.0.0.1:9999
Write one of ok, invalid, unknown_ref, claims_action, limited, slow, denied to /mode to choose the behaviour.
"""
import json
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

state = {"mode": "ok", "calls": []}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.answer(200, state)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/mode":
            state.update(mode=body["mode"], calls=[])
            return self.answer(200, state)
        mode, text = state["mode"], json.dumps(body)
        state["calls"].append({"path": self.path, "schema": "responseSchema" in text or "responseJsonSchema" in text, "tools": bool(body.get("tools")), "patient_name": bool(re.search(r"first_name|last_name", text))})
        if mode == "limited":
            return self.answer(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}})
        if mode == "denied":
            return self.answer(403, {"error": {"code": 403, "message": "denied", "status": "PERMISSION_DENIED"}})
        if mode == "slow":
            time.sleep(12)
        if body.get("tools"):
            done = "functionResponse" in text
            names = re.findall(r'"name": "(agent_M3|agent_C5)"', text)
            part = {"text": "Stub answer built from the M3 agent result."} if done else {"functionCall": {"id": "call-1", "name": names[0] if names else "agent_C5", "args": {}}}
        else:
            reply = {"summary": "Stub summary of the supplied evidence.", "key_factors": [{"evidence_ref": "E99" if mode == "unknown_ref" else "E1", "why_it_matters": "It is the first item."}], "considerations": [], "suggested_next_step": "Review the evidence.", "confidence": "medium"}
            if mode == "claims_action":
                reply["summary"] = "The repair has been approved."
            part = {"text": "not json" if mode == "invalid" else json.dumps(reply)}
        self.answer(200, {"candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 321, "candidatesTokenCount": 45, "totalTokenCount": 366}})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 9999), Handler).serve_forever()
