from pathlib import Path
from pdf_renderer import render_pdf
from report_schema import AgriculturalReport

report = AgriculturalReport(
    crop="Tomato",
    problem_description=(
        "The farmer reports yellowing leaves "
        "and reduced crop growth."
    ),
    possible_causes=[
        f"Possible cause {i}: "
        + "Further field inspection is required. " * 15
        for i in range(1, 11)
    ],
    recommended_solutions=[
        f"Recommended action {i}: "
        + "Check plant health and soil conditions. " * 15
        for i in range(1, 11)
    ],
    maintenance_and_prevention=[
        f"Maintenance step {i}: "
        + "Monitor crop conditions regularly. " * 15
        for i in range(1, 11)
    ],
    precautions=[
        "Avoid treatments without identifying the cause.",
        "Consult a qualified agricultural expert."
    ],
    follow_up_question="When did the symptoms begin?"
)

pdf = render_pdf(report, original_language="kn")

assert pdf.startswith(b"%PDF-")
assert pdf.rstrip().endswith(b"%%EOF")

output = (
    Path(__file__).resolve().parent
    / "benchmarks"
    / "sample_reports"
    / "pagination_test.pdf"
)

output.parent.mkdir(parents=True, exist_ok=True)
output.write_bytes(pdf)

print("Long report generation: PASS")
print("PDF header validation: PASS")
print("PDF ending validation: PASS")
print("File size:", len(pdf), "bytes")
print("Saved:", output.name)
print("Visual pagination inspection required.")
