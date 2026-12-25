
import subprocess
import json
import argparse
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent

WHISPER_PYTHON = BASE / ".venv" / "Scripts" / "python.exe"
INDIC_PYTHON = BASE / ".venv-indic" / "Scripts" / "python.exe"

def run_module(python, script, *args):
    result = subprocess.run(
        [str(python), str(BASE / script), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )

    if result.returncode != 0:
        raise RuntimeError(result.stderr)

    decoder = json.JSONDecoder()

    for index, char in enumerate(result.stdout):
        if char == "{":
            try:
                data, _ = decoder.raw_decode(
                    result.stdout[index:]
                )
                if isinstance(data, dict) and "language" in data:
                    return data
            except json.JSONDecodeError:
                continue

    raise RuntimeError("No valid JSON output found")

def process_audio(audio_path, language=None):
    audio_path = Path(audio_path).resolve()

    if not audio_path.is_file():
        raise FileNotFoundError(str(audio_path))

    if language is None:
        detection = run_module(
            WHISPER_PYTHON,
            "language_detector.py",
            audio_path
        )

        if detection["needs_confirmation"]:
            return {
                "status": "confirmation_required",
                **detection
            }

        language = detection["language"]

    if language == "en":
        result = run_module(
            WHISPER_PYTHON,
            "whisper_stt.py",
            audio_path
        )

    elif language in ["ta", "kn"]:
        with tempfile.TemporaryDirectory() as folder:
            wav_path = Path(folder) / "audio.wav"

            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-i", str(audio_path),
                    "-ac", "1",
                    "-ar", "16000",
                    "-c:a", "pcm_s16le",
                    str(wav_path)
                ],
                check=True,
                capture_output=True
            )

            result = run_module(
                INDIC_PYTHON,
                "indic_stt.py",
                wav_path,
                language
            )
    else:
        raise ValueError("Unsupported language")

    return {"status": "success", **result}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("audio")
    parser.add_argument(
        "--language",
        choices=["en", "ta", "kn"]
    )

    args = parser.parse_args()

    result = process_audio(args.audio, args.language)
    print(json.dumps(result, indent=4, ensure_ascii=True))