from response_validator import (
    validate_generated_answer,
    InvalidGeneratedAnswer
)

tests = [
    ("Valid English", "en",
     "Check the soil moisture.", True),

    ("Valid Tamil", "ta",
     "மண்ணின் ஈரப்பதத்தை சரிபார்க்கவும்.", True),

    ("Valid Kannada", "kn",
     "ಮಣ್ಣಿನ ತೇವಾಂಶವನ್ನು ಪರಿಶೀಲಿಸಿ.", True),

    ("English instead of Tamil", "ta",
     "Check the soil moisture.", False),

    ("English instead of Kannada", "kn",
     "Check the soil moisture.", False),

    ("Tamil instead of Kannada", "kn",
     "மண்ணின் ஈரப்பதத்தை சரிபார்க்கவும்.", False),

    ("Kannada instead of English", "en",
     "ಮಣ್ಣಿನ ತೇವಾಂಶವನ್ನು ಪರಿಶೀಲಿಸಿ.", False),

    ("Tamil with English terminology", "ta",
     "NPK உரத்தை பயன்படுத்துவதற்கு முன் மண்ணை பரிசோதிக்கவும்.", True),

    ("Unexpected foreign script", "en",
     "Check the soil. 中文", False),

    ("Empty response", "en",
     "", False),

    ("Excessive response length", "en",
     "a" * 2001, False),

    ("Invalid control character", "en",
     "Check\x00the soil.", False),

    ("Unsupported language", "fr",
     "Check the soil.", False)
]

questions = {
    "en": "When did the problem begin?",
    "ta": "பிரச்சனை எப்போது தொடங்கியது?",
    "kn": "ಸಮಸ್ಯೆ ಯಾವಾಗ ಪ್ರಾರಂಭವಾಯಿತು?"
}

passed = 0

for label, language, advice, expected in tests:

    answer = {
        "advice": advice,
        "follow_up_question": questions.get(
            language, questions["en"]
        )
    }

    try:
        validate_generated_answer(answer, language)
        accepted = True

    except InvalidGeneratedAnswer:
        accepted = False

    assert accepted == expected, label

    passed += 1
    print(label + ": PASS")


invalid_answers = [
    (
        "Missing required field",
        {"advice": "Check the soil."}
    ),
    (
        "Unexpected additional field",
        {
            "advice": "Check the soil.",
            "follow_up_question": "When did it begin?",
            "extra": "Unexpected content"
        }
    ),
    (
        "Invalid field type",
        {
            "advice": 123,
            "follow_up_question": "When did it begin?"
        }
    ),
    (
        "Wrong follow-up language",
        {
            "advice": "Check the soil.",
            "follow_up_question":
                "பிரச்சனை எப்போது தொடங்கியது?"
        }
    )
]

for label, answer in invalid_answers:

    try:
        validate_generated_answer(answer, "en")

    except InvalidGeneratedAnswer:
        passed += 1
        print(label + ": PASS")

    else:
        raise AssertionError(label)

print(f"\nTotal passed: {passed}/17")
