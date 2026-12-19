from safe_fallback import get_safe_fallback
from safety_validator import validate_agricultural_answer

for language in ("en", "ta", "kn"):

    response = get_safe_fallback(language)

    assert response["language"] == language
    assert response["advice"].strip()
    assert response["follow_up_question"].strip()

    validate_agricultural_answer(response)

    print(f"{language.upper()} safe fallback: PASS")

    response["advice"] = "Modified test response"

    assert get_safe_fallback(language)["advice"] != (
        "Modified test response"
    )

print("Fallback response isolation: PASS")

try:
    get_safe_fallback("unsupported")
except ValueError:
    print("Unsupported language rejected: PASS")
else:
    raise AssertionError("Unsupported language accepted")

print("\nTotal passed: 5/5")
