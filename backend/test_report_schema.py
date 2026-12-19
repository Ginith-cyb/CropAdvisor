from pydantic import ValidationError
from report_schema import AgriculturalReport

report = AgriculturalReport(
    crop="Tomato",
    problem_description="Older tomato leaves are turning yellow.",
    possible_causes=[
        "Natural leaf ageing",
        "Possible nutrient imbalance"
    ],
    recommended_solutions=[
        "Inspect affected leaves.",
        "Check soil moisture before watering."
    ],
    maintenance_and_prevention=[
        "Monitor symptom progression."
    ],
    precautions=[
        "Do not diagnose a disease from yellowing alone."
    ],
    follow_up_question="Are there spots on the leaves?"
)

assert report.crop == "Tomato"
print("Valid agricultural report: PASS")

assert len(report.possible_causes) == 2
print("Multiple possible causes: PASS")

assert len(report.recommended_solutions) == 2
print("Multiple recommended solutions: PASS")

assert len(report.precautions) == 1
print("Safety precautions preserved: PASS")

minimal = AgriculturalReport(
    problem_description="Crop problem requires clarification."
)

assert minimal.crop is None
assert minimal.possible_causes == []
print("Missing information handled safely: PASS")

tests = [
    (
        "Empty problem rejected",
        {"problem_description": "   "}
    ),
    (
        "Excessive content rejected",
        {"problem_description": "x" * 2001}
    ),
    (
        "Unknown field rejected",
        {
            "problem_description": "Crop problem",
            "weather_temperature": 35
        }
    ),
    (
        "Excessive list length rejected",
        {
            "problem_description": "Crop problem",
            "possible_causes": ["Unknown"] * 11
        }
    )
]

for label, data in tests:
    try:
        AgriculturalReport(**data)
        raise AssertionError(label)
    except ValidationError:
        print(label + ": PASS")

restored = AgriculturalReport.model_validate_json(
    report.model_dump_json()
)

assert restored == report
print("JSON serialization: PASS")

print("\nTotal passed: 10/10")
