
from faster_whisper import WhisperModel
import sys
import json

model = WhisperModel(
    "small",
    device="cpu",
    compute_type="int8",
    local_files_only=True
)

SUPPORTED = ["en", "ta", "kn"]


def detect_language(audio_path):
    segments, info = model.transcribe(audio_path)

    scores = sorted(
        [(lang, prob) for lang, prob in info.all_language_probs
         if lang in SUPPORTED],
        key=lambda x: x[1],
        reverse=True
    )

    language, confidence = scores[0]
    margin = confidence - scores[1][1]

    needs_confirmation = (
        confidence < 0.60
        or margin < 0.15
        or info.language not in SUPPORTED
    )

    return {
        "language": language,
        "confidence": round(confidence * 100, 2),
        "margin": round(margin * 100, 2),
        "needs_confirmation": needs_confirmation
    }


if __name__ == "__main__":
    result = detect_language(sys.argv[1])
    print(json.dumps(result, indent=4))
