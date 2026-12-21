import unicodedata


class InvalidGeneratedAnswer(ValueError):
    pass


class RecoverableLanguageError(InvalidGeneratedAnswer):
    pass


def validate_script_integrity(text, expected_script):

    if "\ufffd" in text:
        raise RecoverableLanguageError(
            "Corrupted Unicode replacement character"
        )

    if expected_script not in ("TAMIL", "KANNADA"):
        return

    scripts = set()

    for char in text:

        category = unicodedata.category(char)

        if not (
            char.isalpha() or category.startswith("M")
        ):
            scripts.clear()
            continue

        name = unicodedata.name(char, "")

        if expected_script in name:
            scripts.add(expected_script)

        elif "LATIN" in name:
            scripts.add("LATIN")

        if len(scripts) > 1:
            raise RecoverableLanguageError(
                "Corrupted mixed-script word"
            )


SUPPORTED_LANGUAGES = {
    "en": "LATIN",
    "ta": "TAMIL",
    "kn": "KANNADA"
}

FIELD_LIMITS = {
    "advice": 2000,
    "follow_up_question": 300
}


def validate_language(text, language):

    if language not in SUPPORTED_LANGUAGES:
        raise InvalidGeneratedAnswer(
            "Unsupported response language"
        )

    expected_script = SUPPORTED_LANGUAGES[language]

    validate_script_integrity(text, expected_script)

    letters = [
        char for char in text
        if char.isalpha()
    ]

    if not letters:
        raise InvalidGeneratedAnswer(
            "No readable language content"
        )

    matched = 0

    for char in letters:

        name = unicodedata.name(char, "")

        if expected_script in name:
            matched += 1

        elif language in ("ta", "kn") and "LATIN" in name:
            continue

        else:
            raise RecoverableLanguageError(
                "Unexpected writing script"
            )

    ratio = matched / len(letters)

    if ratio < 0.5:
        raise RecoverableLanguageError(
            "Response language mismatch"
        )

    return True


def validate_generated_answer(answer, language):

    if not isinstance(answer, dict):
        raise InvalidGeneratedAnswer(
            "Invalid response structure"
        )

    if set(answer) != set(FIELD_LIMITS):
        raise InvalidGeneratedAnswer(
            "Invalid response fields"
        )

    for field, limit in FIELD_LIMITS.items():

        value = answer[field]

        if not isinstance(value, str) or not value.strip():
            raise InvalidGeneratedAnswer(
                "Empty or invalid response"
            )

        if len(value) > limit:
            raise InvalidGeneratedAnswer(
                "Response exceeds length limit"
            )

        if any(
            unicodedata.category(char) == "Cc"
            and char not in "\n\r\t"
            for char in value
        ):
            raise InvalidGeneratedAnswer(
                "Invalid control character"
            )

        validate_language(value, language)

    return True
