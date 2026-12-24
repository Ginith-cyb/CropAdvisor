
import torch
import soundfile as sf
from transformers import AutoModel
import sys
import json

model = AutoModel.from_pretrained(
    "ai4bharat/indic-conformer-600m-multilingual",
    trust_remote_code=True,
    local_files_only=True
)


def transcribe_indic(audio_path, language):
    if language not in ["ta", "kn"]:
        raise ValueError("Unsupported language")

    audio, sr = sf.read(audio_path, dtype="float32")

    if sr != 16000 or audio.ndim != 1:
        raise ValueError("Audio must be 16 kHz mono")

    waveform = torch.from_numpy(audio).unsqueeze(0)

    text = model(waveform, language, "ctc")

    return {
        "language": language,
        "engine": "indic-conformer",
        "text": str(text)
    }


if __name__ == "__main__":
    result = transcribe_indic(sys.argv[1], sys.argv[2])
    print(json.dumps(result, indent=4, ensure_ascii=True))
