import json
from pathlib import Path
from pydantic import ValidationError

from pdf_renderer import render_pdf
from report_context import (
    WeatherSnapshot,
    weather_lines,
    source_lines
)

base = Path(__file__).resolve().parent

benchmark = json.loads(
    (base / "benchmarks" / "english_report_benchmark.json")
    .read_text(encoding="utf-8-sig")
)

report = benchmark["results"][0]["result"]["report"]

weather = {
    "location": "Demonstration location - synthetic data",
    "timezone": "Asia/Kolkata",
    "retrieved_at": "2026-12-17T10:00:00+05:30",
    "forecast_date": "2026-12-18",
    "minimum_temperature": 18,
    "maximum_temperature": 29,
    "max_hourly_rain_probability": 30,
    "forecast_rainfall_mm": 2.5,
    "past_7_day_rainfall_mm": 0,
    "past_7_day_average_max_temperature": 27.5
}

sources = [
    {
        "source_name": "Demonstration reference - test only",
        "source_url": "https://example.org/",
        "review_status": "test_only"
    }
]

snapshot = WeatherSnapshot.model_validate(weather)
lines = weather_lines(snapshot)

assert any("29 C" in line for line in lines)
print("Temperature information: PASS")

assert any("30 %" in line for line in lines)
print("Rainfall probability: PASS")

assert any(
    "Previous seven-day estimated rainfall: 0 mm" in line
    for line in lines
)
print("Historical rainfall and zero-value handling: PASS")

assert any("not a guarantee" in line for line in lines)
print("Forecast uncertainty: PASS")

assert len(source_lines(sources)) == 1
print("Agricultural reference formatting: PASS")

assert len(source_lines(sources + sources)) == 1
print("Duplicate reference handling: PASS")

assert "not available" in weather_lines()[0]
assert "No agricultural" in source_lines()[0]
print("Missing information handling: PASS")

try:
    WeatherSnapshot.model_validate({
        **weather,
        "max_hourly_rain_probability": 150
    })
except ValidationError:
    print("Invalid rainfall probability rejected: PASS")
else:
    raise AssertionError("Invalid probability accepted")

try:
    WeatherSnapshot.model_validate({
        **weather,
        "minimum_temperature": 40
    })
except ValidationError:
    print("Invalid temperature range rejected: PASS")
else:
    raise AssertionError("Invalid temperature accepted")

pdf = render_pdf(
    report,
    original_language="en",
    weather=weather,
    sources=sources
)

assert pdf.startswith(b"%PDF-")
assert pdf.rstrip().endswith(b"%%EOF")

output = (
    base / "benchmarks" / "sample_reports"
    / "weather_reference_test.pdf"
)

output.parent.mkdir(parents=True, exist_ok=True)
output.write_bytes(pdf)

print("Integrated PDF generation: PASS")
print("File size:", len(pdf), "bytes")
print("\nTotal passed: 10/10")
