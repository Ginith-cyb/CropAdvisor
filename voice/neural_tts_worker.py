"""Persistent offline neural TTS worker running inside voice/.venv-indic.

Uses Meta MMS-TTS Safetensors models (facebook/mms-tts-eng, tam, kan) with
lazy loading, configurable LRU caching, model.eval(), and torch.inference_mode().

Protocol: newline-delimited UTF-8 JSON on stdin/stdout.
All third-party logs/stdout are redirected to stderr so stdout carries only JSON protocol lines.
"""

from __future__ import annotations

from collections import OrderedDict
import gc
import json
import os
import sys
import time
import traceback

# Duplicate OS stdout fd for JSON protocol messages and route fd 1 -> fd 2 (stderr).
_PROTO_FD = os.dup(1)
os.dup2(2, 1)
sys.stdout = sys.stderr
_PROTOCOL_OUT = os.fdopen(_PROTO_FD, "w", encoding="utf-8", buffering=1)

MODEL_REPOS = {
    "en": "facebook/mms-tts-eng",
    "ta": "facebook/mms-tts-tam",
    "kn": "facebook/mms-tts-kan",
}


def _send(payload: dict) -> None:
    _PROTOCOL_OUT.write(json.dumps(payload, ensure_ascii=False) + "\n")
    _PROTOCOL_OUT.flush()


def _parse_int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return min(maximum, max(minimum, int(raw)))
    except ValueError:
        return default


def main() -> int:
    load_start = time.perf_counter()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    logical_cpus = os.cpu_count() or 4
    default_threads = min(6, max(4, logical_cpus // 2))
    num_threads = _parse_int_env("NEURAL_TTS_THREADS", default_threads, 1, 16)
    cache_size = _parse_int_env("NEURAL_TTS_CACHE_SIZE", 2, 1, 3)

    try:
        import soundfile as sf
        import torch
        from transformers import AutoTokenizer, VitsModel

        torch.set_num_threads(num_threads)
        try:
            torch.set_num_interop_threads(1)
        except RuntimeError:
            pass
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

    # OrderedDict maps language -> (tokenizer, model, repo_id)
    lru_cache: OrderedDict[str, tuple] = OrderedDict()
    kernel_warmed = False

    def _get_model_pair(language: str) -> tuple:
        nonlocal kernel_warmed
        if language in lru_cache:
            lru_cache.move_to_end(language)
            return lru_cache[language]

        repo_id = MODEL_REPOS[language]
        tokenizer = AutoTokenizer.from_pretrained(repo_id, local_files_only=True)
        model = VitsModel.from_pretrained(repo_id, local_files_only=True)
        model.eval()

        # Warm up PyTorch/OMP kernels once per worker process to avoid redundant overhead on later loads.
        if not kernel_warmed:
            warmup_text = {"en": "Hello.", "ta": "வணக்கம்.", "kn": "ನಮಸ್ಕಾರ."}[language]
            with torch.inference_mode():
                _ = model(**tokenizer(warmup_text, return_tensors="pt")).waveform
            kernel_warmed = True

        lru_cache[language] = (tokenizer, model, repo_id)
        while len(lru_cache) > cache_size:
            evicted_lang, evicted_pair = lru_cache.popitem(last=False)
            del evicted_pair
            gc.collect()
            sys.stderr.write(f"Evicted LRU neural TTS model: {evicted_lang}\n")
            sys.stderr.flush()

        return lru_cache[language]

    load_seconds = round(time.perf_counter() - load_start, 3)
    _send(
        {
            "type": "ready",
            "model": "mms-tts",
            "pid": os.getpid(),
            "load_seconds": load_seconds,
            "threads": num_threads,
            "cache_size": cache_size,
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
                _send(
                    {
                        "id": req_id,
                        "ok": True,
                        "status": "ready",
                        "pid": os.getpid(),
                        "loaded_languages": list(lru_cache.keys()),
                    }
                )
            elif cmd == "shutdown":
                _send({"id": req_id, "ok": True, "status": "shutting_down"})
                return 0
            elif cmd == "synthesize":
                text = request.get("text")
                language = request.get("language")
                wav_path = request.get("wav_path")

                if language not in MODEL_REPOS:
                    raise ValueError(f"Unsupported language: {language}")
                if not isinstance(text, str) or not text.strip():
                    raise ValueError("Text must not be empty.")
                if not wav_path:
                    raise ValueError("Missing wav_path")

                tokenizer, model, repo_id = _get_model_pair(language)
                inputs = tokenizer(text.strip(), return_tensors="pt")
                with torch.inference_mode():
                    waveform = model(**inputs).waveform
                waveform_np = waveform.reshape(-1).cpu().numpy()
                sample_rate = int(model.config.sampling_rate)
                sf.write(wav_path, waveform_np, sample_rate, subtype="PCM_16")

                _send(
                    {
                        "id": req_id,
                        "ok": True,
                        "result": {
                            "language": language,
                            "engine": "mms-tts",
                            "model": repo_id,
                            "sample_rate": sample_rate,
                            "loaded_languages": list(lru_cache.keys()),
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
