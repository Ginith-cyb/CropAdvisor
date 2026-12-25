import json
from pathlib import Path
from pdf_renderer import render_pdf

base = Path(__file__).resolve().parent

benchmark = json.loads(
    (base / "test_fixtures" / "english_reports.json")
    .read_text(encoding="utf-8-sig")
)

output = base / "benchmarks" / "sample_reports"
output.mkdir(parents=True, exist_ok=True)

passed = 0
languages = set()

for entry in benchmark["results"]:

    result = entry["result"]

    if result["status"] != "success":
        continue

    language = result["original_language"]

    pdf = render_pdf(
        result["report"],
        original_language=language
    )

    assert pdf.startswith(b"%PDF-")
    assert pdf.rstrip().endswith(b"%%EOF")

    filename = output / f"cropadvisor_{language}.pdf"

    filename.write_bytes(pdf)

    passed += 1
    languages.add(language)

    print(f"\nLanguage: {language}")
    print("PDF generation: PASS")
    print("File size:", len(pdf), "bytes")
    print("Saved:", filename.name)

print(f"\nTotal PDFs generated: {passed}/3")

assert passed == 3, "Expected three PDFs"
assert languages == {"en", "ta", "kn"}
