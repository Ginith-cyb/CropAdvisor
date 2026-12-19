"""Reject ambiguous model JSON; no execution of model-generated content."""
import json
import os


INTERNAL_PROMPT_MARKERS = (
    "IDENTITY AND SCOPE",
    "INSTRUCTION SECURITY",
    "OUTPUT CONTRACT",
    "SYSTEMINSTRUCTION",
)


def strict_object(text, *, required=None, allowed=None):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError('Duplicate model JSON key')
            out[key] = value
        return out
    def invalid_constant(value):
        raise ValueError('Non-finite model JSON number')
    result = json.loads(text, object_pairs_hook=unique, parse_constant=invalid_constant)
    if not isinstance(result, dict):
        raise ValueError('Expected model JSON object')
    if required is not None and not set(required).issubset(result):
        raise ValueError('Missing model fields')
    if allowed is not None and not set(result).issubset(allowed):
        raise ValueError('Unexpected model fields')
    serialized = json.dumps(result, ensure_ascii=False)
    ensure_no_key(serialized)
    ensure_no_prompt_leak(serialized)
    return result


def ensure_no_key(text):
    for env_name in ('GEMINI_API_KEY', 'GOOGLE_CLIENT_ID'):
        secret = os.environ.get(env_name, '').strip()
        if len(secret) >= 8 and secret in text:
            raise ValueError('Credential must not appear in model content')


def ensure_no_prompt_leak(text):
    upper = text.upper()
    if sum(marker in upper for marker in INTERNAL_PROMPT_MARKERS) >= 2:
        raise ValueError('Internal prompt must not appear in model content')
