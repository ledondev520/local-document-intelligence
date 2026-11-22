"""Privater kurzlebiger MLX-Dienst; nur durch den Laboradapter starten."""

import base64
import io
import json
import re
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any


def repeated(text):
    words = re.sub(r"<[^>]*>", " ", text).split()
    for width in range(3, min(48, len(words) // 8) + 1):
        block = words[-width:]
        if len(" ".join(block)) >= 12 and words[-width * 8 :] == block * 8:
            return True
    return False


def checked_chunks(chunks, limit, seconds=300, eos_token_ids=()):
    started, text = time.monotonic(), ""
    tokens = []
    last_count = 0
    for chunk in chunks:
        text += chunk.text
        if chunk.generation_tokens > last_count and hasattr(chunk, "token"):
            tokens.append(chunk.token)
            tokens = tokens[-1024:]
            last_count = chunk.generation_tokens
            for width in range(1, min(32, len(tokens) // 16) + 1):
                count = max(16, 64 // width)
                if (
                    len(tokens) >= width * count
                    and tokens[-width * count :] == tokens[-width:] * count
                ):
                    raise ValueError("paddle_repetition_loop")
        if time.monotonic() - started > seconds:
            raise ValueError("paddle_block_timeout")
        if chunk.generation_tokens >= limit and getattr(chunk, "token", None) not in eos_token_ids:
            raise ValueError("paddle_output_truncated")
        if repeated(text[-16000:]):
            raise ValueError("paddle_repetition_loop")
    return text


def main():
    from mlx_vlm import load, stream_generate
    from mlx_vlm.prompt_utils import apply_chat_template
    from PIL import Image, ImageOps

    cfg = json.loads(sys.stdin.readline())
    model, processor = load(cfg["model"])

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if not secrets.compare_digest(self.path, "/" + cfg["token"] + "/chat/completions"):
                self.send_error(403)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 32 * 1024 * 1024:
                    raise ValueError("request_size")
                body = json.loads(self.rfile.read(size))
                content = body["messages"][0]["content"]
                url = next(x["image_url"]["url"] for x in content if x["type"] == "image_url")
                if not url.startswith(("data:image/png;base64,", "data:image/jpeg;base64,")):
                    raise ValueError("local_images_only")
                query = next(x["text"] for x in content if x["type"] == "text")
                limit = min(int(body.get("max_tokens", 8192)), 8192)
                with Image.open(
                    io.BytesIO(base64.b64decode(url.split(",", 1)[1], validate=True))
                ) as image:
                    prompt = apply_chat_template(
                        processor, model.config, [{"role": "user", "content": query}], num_images=1
                    )
                    deadline = time.monotonic() + 300
                    for attempt in range(2):
                        candidate = image.convert("RGB")
                        if attempt:
                            candidate = ImageOps.expand(candidate, border=32, fill="white")
                        chunks = stream_generate(
                            model,
                            processor,
                            prompt,
                            image=[candidate],
                            max_tokens=limit,
                            temperature=0,
                        )
                        try:
                            eos = model.config.eos_token_id
                            text = checked_chunks(
                                chunks,
                                limit,
                                seconds=max(0, deadline - time.monotonic()),
                                eos_token_ids=(eos,) if isinstance(eos, int) else eos,
                            )
                            if attempt:
                                from pathlib import Path

                                marker = Path(cfg["ready"] + ".recovered")
                                count = int(marker.read_text()) if marker.exists() else 0
                                marker.write_text(str(count + 1))
                            break
                        except ValueError as error:
                            if str(error) != "paddle_repetition_loop" or attempt:
                                raise
                        finally:
                            chunks.close()
                            candidate.close()
                result: dict[str, Any] = {
                    "id": "local-mlx",
                    "object": "chat.completion",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": text},
                            "finish_reason": "stop",
                        }
                    ],
                }
                status = 200
            except Exception as error:
                # Keine Dokumentinhalte oder Modellpfade in Fehlermeldungen.
                reason = str(error)
                if reason not in {
                    "paddle_block_timeout",
                    "paddle_output_truncated",
                    "paddle_repetition_loop",
                }:
                    reason = "paddle_failed_or_incomplete"
                from pathlib import Path

                Path(cfg["error"]).write_text(reason)
                result, status = {"error": {"message": reason}}, 400
            payload = json.dumps(result).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    from pathlib import Path

    Path(cfg["ready"]).write_text(str(server.server_port))
    server.serve_forever()


if __name__ == "__main__":
    main()
