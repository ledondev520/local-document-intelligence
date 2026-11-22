"""Only ordinary inference; no administrative endpoints or configuration changes."""

import json
import time
import urllib.request

base = "http://127.0.0.1:9931/v1"
models = json.load(urllib.request.urlopen(base + "/models", timeout=10))
print(json.dumps({"models": [m["id"] for m in models["data"]]}))
model = "ggml-org/gemma-4-12B-it-GGUF:Q8_0"
payload = {
    "model": model,
    "messages": [{"role": "user", "content": "Return JSON with ok equal to true."}],
    "temperature": 0,
    "max_tokens": 256,
    "chat_template_kwargs": {"enable_thinking": False},
    "stream": False,
    "response_format": {
        "type": "json_schema",
        "json_schema": {
            "name": "probe",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
                "additionalProperties": False,
            },
        },
    },
}
t = time.monotonic()
try:
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as response:
        result = json.load(response)
    print(
        json.dumps(
            {
                "model": model,
                "seconds": round(time.monotonic() - t, 3),
                "response": result["choices"][0]["message"],
                "usage": result.get("usage"),
                "streaming_tested": False,
            }
        )
    )
except Exception as error:
    print(
        json.dumps({"error_type": type(error).__name__, "seconds": round(time.monotonic() - t, 3)})
    )
