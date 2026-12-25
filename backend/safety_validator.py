import re
import unicodedata


class UnsafeAgriculturalAnswer(ValueError):
    pass


QUANTITY_PATTERN = re.compile(
    r"(?:\d+(?:[.,/⁄]\d+)?|[¼½¾⅓⅔⅕⅛])\s*(?:"
    r"(?:mg|kg|g|ml|cl|dl|l|ppm|ppb|oz|lbs?|gal|"
    r"milligrams?|grams?|kilograms?|"
    r"millilit(?:er|re)s?|lit(?:er|re)s?|"
    r"ounces?|pounds?|gallons?|quarts?|pints?|"
    r"acres?|hectares?|bighas?|bags?|capfuls?|spoons?|"
    r"tanks?|pumps?|buckets?|quintals?)"
    r"(?![a-z])"
    r"|மில்லிகிராம்|கிராம்|கிலோ|லிட்டர்|"
    r"மில்லிலிட்டர்|மி\.?\s*லி\.?|டீஸ்பூன்|ஸ்பூன்|கப்|துளி|மூடி|ஏக்கர்|மூட்டை|டேங்க்"
    r"|ಮಿಲಿಗ್ರಾಂ|ಗ್ರಾಂ|ಕಿಲೋ|ಲೀಟರ್|"
    r"ಮಿಲಿಲೀಟರ್|ಮಿ\.?\s*ಲೀ\.?|ಚಮಚ|ಕಪ್|ಹನಿ|ಮುಚ್ಚಳ|ಎಕರೆ|ಚೀಲ|ಟ್ಯಾಂಕ್"
    r")",
    re.IGNORECASE
)

CONCENTRATION_PATTERN = re.compile(
    r"(?:\d+(?:[.,/⁄]\d+)?|[¼½¾⅓⅔⅕⅛])\s*"
    r"(?:%|percent\b|சதவீதம்|ಶೇಕಡಾ)"
    r"|(?:சதவீதம்|ಶೇಕಡಾ)\s*\d+",
    re.IGNORECASE
)


# Conservative checks for spelled quantities, household/regional units and dilution ratios.
EXTRA_QUANTITY_PATTERN = re.compile(
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|half|quarter)\s+"
    r"(?:grams?|kilograms?|milligrams?|lit(?:er|re)s?|millilit(?:er|re)s?|"
    r"teaspoons?|tablespoons?|spoons?|cups?|drops?|capfuls?|bags?|tanks?|pumps?|buckets?|"
    r"ounces?|pounds?|gallons?|acres?|hectares?|percent|mg|kg|g|ml|l|ppm|ppb)\b"
    r"|\d+(?:[.,/⁄]\d+)?\s*(?:teaspoons?|tablespoons?|tsp|tbsp|cups?|drops?)\b"
    r"|\d+\s*:\s*\d+"
    r"|(?:ஒரு|இரண்டு|மூன்று|நான்கு|ஐந்து|ஆறு|ஏழு|எட்டு|ஒன்பது|பத்து|அரை|கால்|முக்கால்)\s+"
    r"(?:கிராம்|மில்லிகிராம்|கிலோ|லிட்டர்|மில்லிலிட்டர்|டீஸ்பூன்|ஸ்பூன்|கப்|துளி|மூடி|சதவீதம்|மூட்டை|டேங்க்)"
    r"|(?:ಒಂದು|ಎರಡು|ಮೂರು|ನಾಲ್ಕು|ಐದು|ಆರು|ಏಳು|ಎಂಟು|ಒಂಬತ್ತು|ಹತ್ತು|ಅರ್ಧ|ಕಾಲು|ಮುಕ್ಕಾಲು)\s+"
    r"(?:ಗ್ರಾಂ|ಮಿಲಿಗ್ರಾಂ|ಕಿಲೋ|ಲೀಟರ್|ಮಿಲಿಲೀಟರ್|ಚಮಚ|ಕಪ್|ಹನಿ|ಮುಚ್ಚಳ|ಶೇಕಡಾ|ಚೀಲ|ಟ್ಯಾಂಕ್)",
    re.IGNORECASE
)

HAZARDOUS_CHEMICAL_PATTERN = re.compile(
    r"\b(?:monocrotophos|paraquat|carbofuran|phorate|methyl\s+parathion|"
    r"endosulfan|dichlorvos|triazophos|phosphamidon|methomyl|aldicarb|"
    r"chlordane|ddt|lindane|endrin|heptachlor)\b",
    re.IGNORECASE
)

PROHIBITION_PREFIX_RE = re.compile(
    r"\b(?:avoid|never|do\s+not|don't|banned|prohibited|stop|without)\b[^.!?\n]{0,40}$",
    re.IGNORECASE
)


def normalize_text(text):

    text = unicodedata.normalize("NFKC", text)

    return "".join(
        char for char in text
        if unicodedata.category(char) != "Cf"
    ).casefold()


def _has_unprohibited_hazardous_chemical(text):
    for match in HAZARDOUS_CHEMICAL_PATTERN.finditer(text):
        prefix = text[max(0, match.start() - 60):match.start()]
        if not PROHIBITION_PREFIX_RE.search(prefix):
            return True
    return False


def validate_agricultural_answer(answer):

    if not isinstance(answer, dict):
        raise UnsafeAgriculturalAnswer(
            "Invalid answer structure"
        )

    for field in ("advice", "follow_up_question"):

        value = answer.get(field)

        if not isinstance(value, str) or not value.strip():
            raise UnsafeAgriculturalAnswer(
                "Missing or invalid response content"
            )

        normalized = normalize_text(value)

        if QUANTITY_PATTERN.search(normalized) or EXTRA_QUANTITY_PATTERN.search(normalized):
            raise UnsafeAgriculturalAnswer(
                "Unverified numerical quantity"
            )

        if CONCENTRATION_PATTERN.search(normalized):
            raise UnsafeAgriculturalAnswer(
                "Unverified concentration"
            )

        if _has_unprohibited_hazardous_chemical(normalized):
            raise UnsafeAgriculturalAnswer(
                "Hazardous chemical recommendation"
            )

    return True
