
from faster_whisper import WhisperModel
import sys
import json

model = WhisperModel(
    "small",
    device="cpu",
    compute_type="int8",
    local_files_only=True
)


def transcribe_english(audio_path):
    segments, info = model.transcribe(
        audio_path,
        language="en"
    )

    text = " ".join(
        segment.text.strip()
        for segment in segments
    )

    return {
        "language": "en",
        "engine": "whisper-small",
        "text": text
    }


if __name__ == "__main__":
    result = transcribe_english(sys.argv[1])
    print(json.dumps(result, indent=4))
