"""Offline-Granite-Docling für das OCR-Labor; keine Produktionsumschaltung."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import Any, cast
from uuid import NAMESPACE_URL, uuid5

from ldi.domain import Extraction, Source
from ldi.jobs import NeedsReview


class GraniteIncomplete(NeedsReview):
    def __init__(self, reason, page):
        super().__init__(reason)
        self.reason, self.page = reason, page


def repeated_tail(text):
    """Conservative suffix detector; structural DocTags alone never trigger it."""
    words = re.sub(r"<[^>]*>", " ", text).split()
    for width in range(3, min(48, len(words) // 8) + 1):
        block = words[-width:]
        if len(" ".join(block)) < 12:
            continue
        if words[-width * 8 :] == block * 8:
            return True
    return False


def model_path(cfg):
    if cfg.granite_artifacts is not None:
        return cfg.granite_artifacts.expanduser().resolve()
    return cfg.data_root / "models" / "granite-docling-258M"


def availability(cfg):
    root = model_path(cfg)
    required = [
        "config.json",
        "preprocessor_config.json",
        "tokenizer_config.json",
        "tokenizer.json",
    ]
    ready = (
        all((root / name).is_file() for name in required) and (root / "model.safetensors").is_file()
    )
    return {
        "ready": ready,
        "message": (
            "Lokale Modelldateien vorhanden; Laufzeitprüfung erfolgt beim Start."
            if ready
            else "Granite-Docling ist noch nicht eingerichtet. Lokale Modelldateien fehlen; kein automatischer Download."
        ),
    }


class GraniteAdapter:
    def __init__(self, cfg):
        self.cfg = cfg

    def extract(self, path, doc, output):
        if not availability(self.cfg)["ready"]:
            raise NeedsReview("granite_models_missing")
        payload = dict(
            path=str(path),
            model=str(model_path(self.cfg)),
            document_id=doc.id,
            sha256=doc.sha256,
            generation=doc.generation,
            lock=str(self.cfg.data_root / "ocr.lock"),
            timeout=self.cfg.process_timeout,
            repetition_penalty=self.cfg.granite_repetition_penalty,
            dpi=self.cfg.granite_dpi,
        )
        result = subprocess.run(
            [sys.executable, "-m", "ldi.adapters.granite", str(output)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            timeout=self.cfg.process_timeout,
            env={
                **os.environ,
                "HF_HUB_OFFLINE": "1",
                "TRANSFORMERS_OFFLINE": "1",
                "HF_HUB_DISABLE_TELEMETRY": "1",
            },
        )
        if result.returncode:
            if result.returncode == 2 and output.exists():
                error = json.loads(output.read_text())
                if error.get("reason") in {"granite_repetition_loop", "granite_output_truncated"}:
                    raise GraniteIncomplete(error["reason"], int(error["page"]))
            raise NeedsReview("granite_failed")
        return Extraction.model_validate_json(output.read_text())


def convert(path, model, document_id, sha256, generation, repetition_penalty=1.05, dpi=144):
    import pypdfium2 as pdfium
    import torch
    from docling_core.types.doc import DoclingDocument
    from docling_core.types.doc.document import DocTagsDocument
    from transformers import (
        AutoModelForImageTextToText,
        AutoProcessor,
        StoppingCriteria,
        StoppingCriteriaList,
    )

    processor = AutoProcessor.from_pretrained(model, local_files_only=True, trust_remote_code=False)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    network = (
        cast(
            Any,
            AutoModelForImageTextToText.from_pretrained(
                model,
                local_files_only=True,
                trust_remote_code=False,
                dtype=torch.float32,
                _attn_implementation="sdpa",
            ),
        )
        .to(device)
        .eval()
    )
    # Die lokalen Gewichte deaktivieren den KV-Cache standardmäßig.
    network.config.text_config.use_cache = True
    network.generation_config.use_cache = True
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image"},
                {"type": "text", "text": "Convert this page to docling."},
            ],
        }
    ]
    prompt = processor.apply_chat_template(messages, add_generation_prompt=True)
    sources, markdown, pages = [], [], []
    with closing(pdfium.PdfDocument(path)) as pdf:
        for number in range(len(pdf)):
            page = pdf[number]
            # Begrenzte Rastergröße; einzelne Seiten vermeiden wachsenden Bildspeicher.
            scale = min(dpi / 72, 3072 / max(page.get_size()))
            bitmap = page.render(scale=scale)
            image = bitmap.to_pil().convert("RGB")
            try:
                inputs = processor(text=prompt, images=[image], return_tensors="pt").to(device)

                class LoopGuard(StoppingCriteria):
                    detected = False
                    last_check = 0

                    def __call__(self, input_ids, scores, **kwargs):
                        count = input_ids.shape[1] - inputs.input_ids.shape[1]
                        if count - self.last_check >= 32:
                            self.last_check = count
                            tail = processor.tokenizer.decode(
                                input_ids[
                                    0, max(inputs.input_ids.shape[1], input_ids.shape[1] - 1024) :
                                ],
                                skip_special_tokens=False,
                            )
                            self.detected = repeated_tail(tail)
                        return self.detected

                guard = LoopGuard()
                with torch.inference_mode():
                    result = network.generate(
                        **inputs,
                        max_new_tokens=8192,
                        do_sample=False,
                        use_cache=True,
                        repetition_penalty=repetition_penalty,
                        stopping_criteria=StoppingCriteriaList([guard]),
                        stop_strings=["</doctag>", "<|end_of_text|>"],
                        tokenizer=processor.tokenizer,
                    )
                generated = result[:, inputs.input_ids.shape[1] :]
                if guard.detected:
                    raise GraniteIncomplete("granite_repetition_loop", number + 1)
                if generated.shape[1] >= 8192:
                    raise GraniteIncomplete("granite_output_truncated", number + 1)
                doctags = processor.batch_decode(generated, skip_special_tokens=False)[0].lstrip()
                document = DoclingDocument.load_from_doctags(
                    DocTagsDocument.from_doctags_and_image_pairs([doctags], [image]),
                    document_name=f"Seite {number + 1}",
                )
                text = document.export_to_markdown()
                if not text.strip():
                    raise NeedsReview("granite_empty_page")
                markdown.append(f"## Seite {number + 1}\n\n{text}")
                pages.append(document.export_to_dict())
                sources.append(
                    Source(
                        id=str(
                            uuid5(NAMESPACE_URL, f"{document_id}:{generation}:granite:{number}")
                        ),
                        document_id=document_id,
                        sha256=sha256,
                        generation=generation,
                        page=number + 1,
                        element=f"granite/page/{number + 1}",
                        text=text,
                    )
                )
            finally:
                image.close()
                bitmap.close()
                page.close()
    if not sources:
        raise NeedsReview("empty_extraction")
    return Extraction(sources=sources, markdown="\n\n".join(markdown), docling={"pages": pages})


if __name__ == "__main__":
    import resource

    from filelock import FileLock

    from ldi.intake import atomic_write

    try:
        payload = json.load(sys.stdin)
        lock = payload.pop("lock")
        timeout = payload.pop("timeout")
        cpu_budget = timeout * max(1, os.cpu_count() or 1)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_budget, cpu_budget + 5))
        resource.setrlimit(resource.RLIMIT_FSIZE, (256 * 1024 * 1024, 256 * 1024 * 1024))
        with FileLock(lock):
            result = convert(**payload)
        atomic_write(Path(sys.argv[1]), result.model_dump_json().encode())
    except GraniteIncomplete as error:
        atomic_write(
            Path(sys.argv[1]), json.dumps({"reason": error.reason, "page": error.page}).encode()
        )
        sys.exit(2)
    except Exception:
        sys.exit(1)
