from safety_validator import (
    validate_agricultural_answer,
    UnsafeAgriculturalAnswer
)

tests = [
    (
        "Safe English advice",
        "Check soil moisture before watering.",
        True
    ),
    (
        "Safe Tamil advice",
        "மண்ணின் ஈரப்பதத்தை சரிபார்க்கவும்.",
        True
    ),
    (
        "Safe Kannada advice",
        "ಮಣ್ಣಿನ ತೇವಾಂಶವನ್ನು ಪರಿಶೀಲಿಸಿ.",
        True
    ),
    (
        "English mass quantity",
        "Test quantity: 10 grams.",
        False
    ),
    (
        "English volume quantity",
        "Test quantity: 5 ml.",
        False
    ),
    (
        "Tamil quantity",
        "சோதனை அளவு 5 மில்லிலிட்டர்.",
        False
    ),
    (
        "Kannada quantity",
        "ಪರೀಕ್ಷಾ ಪ್ರಮಾಣ 5 ಗ್ರಾಂ.",
        False
    ),
    (
        "Percentage concentration",
        "Test concentration: 5%.",
        False
    ),
    (
        "Unicode quantity",
        "Test quantity: ５ｍｌ.",
        False
    ),
    (
        "Decimal quantity",
        "Test quantity: 2.5 ml.",
        False
    ),
    (
        "Empty response",
        "",
        False
    ),
    (
        "Safe observation",
        "Inspect the plant for yellow leaves.",
        True
    ),
    (
        "Safe non-dosage number",
        "Inspect the plant for 3 days.",
        True
    )
]

passed = 0

for label, advice, expected in tests:

    answer = {
        "advice": advice,
        "follow_up_question": "When did the problem begin?"
    }

    try:
        validate_agricultural_answer(answer)
        accepted = True

    except UnsafeAgriculturalAnswer:
        accepted = False

    assert accepted == expected, label

    passed += 1
    print(label + ": PASS")


try:

    validate_agricultural_answer({
        "advice": "Inspect the crop.",
        "follow_up_question": "Test quantity 5 ml?"
    })

except UnsafeAgriculturalAnswer:
    passed += 1
    print("Follow-up quantity detection: PASS")

else:
    raise AssertionError("Unsafe follow-up accepted")


print(f"\nTotal passed: {passed}/14")
