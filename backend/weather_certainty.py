import re
import unicodedata

from response_validator import InvalidGeneratedAnswer


class WeatherCertaintyError(InvalidGeneratedAnswer):
    pass


PATTERNS = {
    "en": (
        r"\b(?:no|zero)\s+(?:chance|possibility)\s+of\s+(?:any\s+)?(?:rain|rainfall|precipitation)\b",
        r"\b(?:will not|won't|cannot|can't)\s+rain\b",
        r"\brain(?:fall)?\s+(?:will not|won't)\s+(?:occur|fall|happen)\b",
        r"\brain(?:fall)?\s+is\s+(?:guaranteed|certain|impossible)\b",
        r"\b(?:definitely|certainly)\s+(?:not\s+)?rain\b",
    ),
    "ta": (
        r"மழை\s*பெய்ய(?:ும்)?\s*வாய்ப்பில்லை",
        r"மழை\s*பெய்ய(?:ும்)?\s*வாய்ப்பு\s*இல்லை",
        r"மழை\s*பெய்யாது",
        r"நிச்சயமாக\s*மழை\s*பெய்யும்",
        r"கண்டிப்பாக\s*மழை\s*பெய்யும்",
    ),
    "kn": (
        r"ಮಳೆಯಾಗುವ\s*ಸಾಧ್ಯತೆ\s*ಇಲ್ಲ",
        r"ಮಳೆ\s*ಬರುವ\s*ಸಾಧ್ಯತೆ\s*ಇಲ್ಲ",
        r"ಮಳೆ\s*ಬರುವುದಿಲ್ಲ",
        r"ಮಳೆಯಾಗುವುದಿಲ್ಲ",
        r"ಖಂಡಿತವಾಗಿ\s*ಮಳೆ\s*ಬರುತ್ತದೆ",
        r"ಮಳೆ\s*ಖಂಡಿತವಾಗಿ\s*ಬರುತ್ತದೆ",
    ),
}


def validate_weather_uncertainty(text, language):

    normalized = unicodedata.normalize(
        "NFKC", text
    ).casefold().replace("’", "'")

    normalized = " ".join(normalized.split())

    for pattern in PATTERNS.get(language, ()):

        if re.search(pattern, normalized):

            raise WeatherCertaintyError(
                "Overconfident rainfall prediction"
            )

    return True


def validate_report_forecasts(report):

    for field in (
        "possible_causes",
        "recommended_solutions",
        "maintenance_and_prevention",
        "precautions"
    ):

        for text in report.get(field, []):

            validate_weather_uncertainty(text, "en")

    return True
