"""Persistent IndicConformer worker process running inside voice/.venv-indic.

Protocol: newline-delimited UTF-8 JSON on stdin/stdout.
All third-party library output and warnings are redirected to stderr so stdout
contains only valid JSON protocol messages.
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback

# Duplicate OS stdout fd for protocol messages, then route fd 1 -> fd 2 (stderr)
# so neither Python print() nor native C++/ONNXRuntime stdout logs corrupt the pipe.
_PROTO_FD = os.dup(1)
os.dup2(2, 1)
sys.stdout = sys.stderr
_PROTOCOL_OUT = os.fdopen(_PROTO_FD, "w", encoding="utf-8", buffering=1)


def _send(payload: dict) -> None:
    _PROTOCOL_OUT.write(json.dumps(payload, ensure_ascii=False) + "\n")
    _PROTOCOL_OUT.flush()


def main() -> int:
    load_start = time.perf_counter()
    try:
        import soundfile as sf
        import torch
        from transformers import AutoModel

        model = AutoModel.from_pretrained(
            "ai4bharat/indic-conformer-600m-multilingual",
            trust_remote_code=True,
            local_files_only=True,
        )
    except Exception as exc:
        _send(
            {
                "type": "startup_error",
                "error": str(exc),
                "error_type": type(exc).__name__,
                "traceback": traceback.format_exc(),
            }
        )
        return 1

    load_seconds = round(time.perf_counter() - load_start, 3)
    _send(
        {
            "type": "ready",
            "model": "indic-conformer",
            "pid": os.getpid(),
            "load_seconds": load_seconds,
        }
    )

    while True:
        raw_line = sys.stdin.readline()
        if not raw_line:
            break
        line = raw_line.strip()
        if not line:
            continue

        req_id = None
        try:
            request = json.loads(line)
            req_id = request.get("id")
            cmd = request.get("cmd")

            if cmd == "ping":
                _send({"id": req_id, "ok": True, "status": "ready", "pid": os.getpid()})
            elif cmd == "shutdown":
                _send({"id": req_id, "ok": True, "status": "shutting_down"})
                return 0
            elif cmd == "transcribe":
                wav_path = request.get("wav_path")
                language = request.get("language")
                if language not in ("ta", "kn"):
                    raise ValueError(f"Unsupported language: {language}")
                if not wav_path or not os.path.isfile(wav_path):
                    raise FileNotFoundError(f"Audio file not found: {wav_path}")

                audio, sr = sf.read(wav_path, dtype="float32")
                if sr != 16000 or audio.ndim != 1:
                    raise ValueError("Audio must be 16 kHz mono")

                waveform = torch.from_numpy(audio).unsqueeze(0)
                text = model(waveform, language, "ctc")
                _send(
                    {
                        "id": req_id,
                        "ok": True,
                        "result": {
                            "language": language,
                            "engine": "indic-conformer",
                            "text": str(text),
                        },
                    }
                )
            else:
                raise ValueError(f"Unknown worker command: {cmd}")
        except Exception as exc:
            _send(
                {
                    "id": req_id,
                    "ok": False,
                    "error": str(exc),
                    "error_type": type(exc).__name__,
                }
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
