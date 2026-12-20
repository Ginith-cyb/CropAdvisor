from datetime import date

from weather_service import number


MONTHS = {
    "en": (
        "January", "February", "March", "April",
        "May", "June", "July", "August",
        "September", "October", "November", "December"
    ),
    "ta": (
        "ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்",
        "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்",
        "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"
    ),
    "kn": (
        "ಜನವರಿ", "ಫೆಬ್ರವರಿ", "ಮಾರ್ಚ್", "ಏಪ್ರಿಲ್",
        "ಮೇ", "ಜೂನ್", "ಜುಲೈ", "ಆಗಸ್ಟ್",
        "ಸೆಪ್ಟೆಂಬರ್", "ಅಕ್ಟೋಬರ್", "ನವೆಂಬರ್", "ಡಿಸೆಂಬರ್"
    )
}

UNAVAILABLE = {
    "en": "Weather information is unavailable. Please try again later.",
    "ta": "வானிலை தகவல் கிடைக்கவில்லை. பின்னர் மீண்டும் முயற்சி செய்யுங்கள்.",
    "kn": "ಹವಾಮಾನ ಮಾಹಿತಿ ಲಭ್ಯವಿಲ್ಲ. ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."
}

MISSING = {
    "en": "not available",
    "ta": "கிடைக்கவில்லை",
    "kn": "ಲಭ್ಯವಿಲ್ಲ"
}

MINUS = {
    "en": "minus",
    "ta": "மைனஸ்",
    "kn": "ಮೈನಸ್"
}


def spoken_date(value, language):

    parsed = date.fromisoformat(value)

    return (
        f"{parsed.day} "
        f"{MONTHS[language][parsed.month - 1]} "
        f"{parsed.year}"
    )


def spoken_number(value, language):

    if value is None:
        return MISSING[language]

    if value < 0:
        return f"{MINUS[language]} {abs(value):g}"

    return f"{value:g}"


def temperature_change(value, language):

    if value is None:

        return {
            "en": "The temperature change is unavailable.",
            "ta": "வெப்பநிலை மாற்றம் பற்றிய தகவல் கிடைக்கவில்லை.",
            "kn": "ತಾಪಮಾನ ಬದಲಾವಣೆಯ ಮಾಹಿತಿ ಲಭ್ಯವಿಲ್ಲ."
        }[language]

    magnitude = f"{abs(value):g}"

    if value == 0:

        return {
            "en": "The average maximum temperature remained unchanged.",
            "ta": "சராசரி அதிகபட்ச வெப்பநிலையில் மாற்றம் இல்லை.",
            "kn": "ಸರಾಸರಿ ಗರಿಷ್ಠ ತಾಪಮಾನದಲ್ಲಿ ಬದಲಾವಣೆ ಇಲ್ಲ."
        }[language]

    if value > 0:

        return {
            "en": f"The average maximum temperature increased by {magnitude} degrees Celsius.",
            "ta": f"சராசரி அதிகபட்ச வெப்பநிலை {magnitude} டிகிரி செல்சியஸ் உயர்ந்துள்ளது.",
            "kn": f"ಸರಾಸರಿ ಗರಿಷ್ಠ ತಾಪಮಾನ {magnitude} ಡಿಗ್ರಿ ಸೆಲ್ಸಿಯಸ್ ಏರಿದೆ."
        }[language]

    return {
        "en": f"The average maximum temperature decreased by {magnitude} degrees Celsius.",
        "ta": f"சராசரி அதிகபட்ச வெப்பநிலை {magnitude} டிகிரி செல்சியஸ் குறைந்துள்ளது.",
        "kn": f"ಸರಾಸರಿ ಗರಿಷ್ಠ ತಾಪಮಾನ {magnitude} ಡಿಗ್ರಿ ಸೆಲ್ಸಿಯಸ್ ಇಳಿದಿದೆ."
    }[language]


def tomorrow_voice(facts, language):

    if language not in MONTHS:
        raise ValueError("Unsupported language")

    if facts is None:
        return UNAVAILABLE[language]

    day = facts["tomorrow"]

    low = number(day["minimum_temperature_c"])
    high = number(day["maximum_temperature_c"])

    probability = number(
        day["maximum_hourly_precipitation_probability"],
        0, 100
    )

    if None in (low, high, probability) or low > high:
        return UNAVAILABLE[language]

    forecast_date = spoken_date(day["date"], language)

    low = spoken_number(low, language)
    high = spoken_number(high, language)
    probability = spoken_number(probability, language)

    if language == "en":

        return (
            f"Open-Meteo forecast for {forecast_date}: "
            f"{low} to {high} degrees Celsius. "
            f"The highest hourly precipitation probability is "
            f"{probability} percent. "
            "This is an estimate, not a guarantee. "
            "Check actual soil moisture before irrigating."
        )

    if language == "ta":

        return (
            f"ஓபன் மீட்டியோ கணிப்பின்படி {forecast_date} அன்று "
            f"குறைந்தபட்ச வெப்பநிலை {low}, அதிகபட்ச வெப்பநிலை "
            f"{high} டிகிரி செல்சியஸ் இருக்கும் என எதிர்பார்க்கப்படுகிறது. "
            f"ஒரு மணி நேரத்தில் மழைப்பொழிவுக்கான அதிகபட்ச வாய்ப்பு "
            f"{probability} சதவீதம். "
            "இது ஒரு கணிப்பு மட்டுமே. "
            "நீர் பாய்ச்சுவதற்கு முன் மண்ணின் ஈரப்பதத்தைச் சரிபாருங்கள்."
        )

    return (
        f"ಓಪನ್ ಮೀಟಿಯೋ ಮುನ್ಸೂಚನೆಯ ಪ್ರಕಾರ {forecast_date} ರಂದು "
        f"ಕನಿಷ್ಠ ತಾಪಮಾನ {low}, ಗರಿಷ್ಠ ತಾಪಮಾನ {high} "
        "ಡಿಗ್ರಿ ಸೆಲ್ಸಿಯಸ್ ಇರಬಹುದು. "
        f"ಒಂದು ಗಂಟೆಯ ಗರಿಷ್ಠ ಮಳೆಯ ಸಾಧ್ಯತೆ {probability} ಶೇಕಡಾ. "
        "ಇದು ಅಂದಾಜು ಮಾತ್ರ. "
        "ನೀರು ಹಾಯಿಸುವ ಮೊದಲು ಮಣ್ಣಿನ ನಿಜವಾದ ತೇವಾಂಶವನ್ನು ಪರಿಶೀಲಿಸಿ."
    )


def weather_summary(facts, language):

    if language not in MONTHS:
        raise ValueError("Unsupported language")

    if facts is None:
        return UNAVAILABLE[language]

    today = facts["today"]
    recent = facts["recent_week"]
    earlier = facts["previous_week"]

    day = spoken_date(today["date"], language)

    low = spoken_number(
        today["minimum_temperature_c"], language
    )

    high = spoken_number(
        today["maximum_temperature_c"], language
    )

    rainfall = spoken_number(
        recent["total_rainfall_mm"], language
    )

    earlier_rainfall = spoken_number(
        earlier["total_rainfall_mm"], language
    )

    change = temperature_change(
        facts["week_over_week"]["average_max_temperature_change_c"],
        language
    )

    if language == "en":

        summary = (
            f"Today, {day}, the forecast minimum and maximum "
            f"temperatures are {low} and {high} degrees Celsius. "
            f"Estimated rainfall over the previous seven days was "
            f"{rainfall} millimeters, compared with "
            f"{earlier_rainfall} millimeters in the preceding week. "
        )

    elif language == "ta":

        summary = (
            f"இன்று {day}, குறைந்தபட்ச மற்றும் அதிகபட்ச "
            f"வெப்பநிலை கணிப்பு {low}, {high} டிகிரி செல்சியஸ். "
            f"கடந்த ஏழு நாட்களின் மதிப்பிடப்பட்ட மழை "
            f"{rainfall} மில்லிமீட்டர். "
            f"அதற்கு முந்தைய வாரத்தில் {earlier_rainfall} மில்லிமீட்டர். "
        )

    else:

        summary = (
            f"ಇಂದು {day}, ಕನಿಷ್ಠ ಮತ್ತು ಗರಿಷ್ಠ ತಾಪಮಾನದ "
            f"ಮುನ್ಸೂಚನೆ {low}, {high} ಡಿಗ್ರಿ ಸೆಲ್ಸಿಯಸ್. "
            f"ಕಳೆದ ಏಳು ದಿನಗಳ ಅಂದಾಜು ಮಳೆ {rainfall} ಮಿಲಿಮೀಟರ್. "
            f"ಅದಕ್ಕೂ ಹಿಂದಿನ ವಾರದಲ್ಲಿ {earlier_rainfall} ಮಿಲಿಮೀಟರ್. "
        )

    return summary + change + " " + tomorrow_voice(facts, language)
