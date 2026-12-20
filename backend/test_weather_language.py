from weather_language import spoken_date, temperature_change
from weather_advisory import weather_speech
from weather_gateway import weather_facts
from test_weather_advisory import fixture


assert spoken_date(
    "2026-12-19", "en"
) == "19 December 2026"

assert spoken_date(
    "2026-12-19", "ta"
) == "19 டிசம்பர் 2026"

assert spoken_date(
    "2026-12-19", "kn"
) == "19 ಡಿಸೆಂಬರ್ 2026"

print("Localized weather dates: PASS")


for language, expected in [
    ("en", "decreased"),
    ("ta", "குறைந்துள்ளது"),
    ("kn", "ಇಳಿದಿದೆ")
]:

    result = temperature_change(-1.2, language)

    assert expected in result
    assert "-1.2" not in result
    assert "1.2" in result

print("Negative temperature changes verbalized: PASS")


for language in ("en", "ta", "kn"):

    assert temperature_change(1.2, language)
    assert temperature_change(0, language)
    assert temperature_change(None, language)

print("Positive, zero and missing temperature changes: PASS")


facts = weather_facts(fixture())

assert facts is not None

for language, zero_text in [
    ("en", "0 percent"),
    ("ta", "0 சதவீதம்"),
    ("kn", "0 ಶೇಕಡಾ")
]:

    speech = weather_speech(facts, language)

    assert zero_text in speech
    assert facts["today"]["date"] not in speech
    assert facts["tomorrow"]["date"] not in speech

print("Multilingual complete weather responses: PASS")


for language in ("en", "ta", "kn"):

    assert weather_speech(None, language)

print("Weather unavailable responses: PASS")


print("\nTotal passed: 5/5")
