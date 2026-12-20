from response_validator import validate_generated_answer
from safety_validator import (
    validate_agricultural_answer,
    UnsafeAgriculturalAnswer
)


# Each translation is tied to an exact existing reference action.

OBSERVATIONS = {

    "brinjal_pest_001": (
        "Inspect affected shoots and fruits for signs of larvae.",
        "பாதிக்கப்பட்ட தளிர்களிலும் காய்களிலும் புழுக்கள் உள்ளனவா என்று பாருங்கள்.",
        "ಹಾನಿಯಾದ ಚಿಗುರುಗಳು ಮತ್ತು ಕಾಯಿಗಳಲ್ಲಿ ಹುಳುಗಳ ಗುರುತುಗಳಿವೆಯೇ ನೋಡಿ."
    ),

    "brinjal_yield_001": (
        "Check soil moisture before adjusting irrigation.",
        "நீர் பாய்ச்சும் முறையை மாற்றுவதற்கு முன் மண்ணின் ஈரப்பதத்தைச் சரிபாருங்கள்.",
        "ನೀರಾವರಿ ವಿಧಾನವನ್ನು ಬದಲಿಸುವ ಮೊದಲು ಮಣ್ಣಿನ ತೇವಾಂಶವನ್ನು ಪರಿಶೀಲಿಸಿ."
    ),

    "chilli_disease_001": (
        "Inspect leaf undersides for whiteflies and check plants for stunted bushy growth.",
        "இலைகளின் அடிப்பகுதியில் வெள்ளை ஈக்கள் உள்ளனவா, செடிகளின் வளர்ச்சி குன்றியுள்ளதா என்று பாருங்கள்.",
        "ಎಲೆಗಳ ಕೆಳಭಾಗದಲ್ಲಿ ಬಿಳಿ ನೊಣಗಳಿವೆಯೇ ಮತ್ತು ಗಿಡಗಳ ಬೆಳವಣಿಗೆ ಕುಂಠಿತವಾಗಿದೆಯೇ ನೋಡಿ."
    ),

    "chilli_pest_001": (
        "Inspect tender leaves and flower buds with a hand lens for tiny thrips or mites.",
        "இளம் இலைகளையும் பூ மொட்டுகளையும் பூதக்கண்ணாடி மூலம் பார்த்து சிறிய இலைப்பேன்கள் அல்லது சிலந்திப்பூச்சிகள் உள்ளனவா என்று கவனியுங்கள்.",
        "ಕೋಮಲ ಎಲೆಗಳು ಮತ್ತು ಹೂಮೊಗ್ಗುಗಳನ್ನು ಭೂತಗನ್ನಡಿಯಿಂದ ನೋಡಿ ಸಣ್ಣ ಥ್ರಿಪ್ಸ್ ಅಥವಾ ಮೈಟ್ ಕೀಟಗಳಿವೆಯೇ ಪರಿಶೀಲಿಸಿ."
    ),

    "groundnut_disease_001": (
        "Inspect lower and upper leaves for brown spots with yellow halos or dark coalescing patches.",
        "கீழ் மற்றும் மேல் இலைகளில் மஞ்சள் வளையத்துடன் கூடிய பழுப்பு நிறப் புள்ளிகள் அல்லது ஒன்றாக இணையும் கரும்புள்ளிகள் உள்ளனவா என்று பாருங்கள்.",
        "ಕೆಳಗಿನ ಮತ್ತು ಮೇಲಿನ ಎಲೆಗಳಲ್ಲಿ ಹಳದಿ ವಲಯವಿರುವ ಕಂದು ಚುಕ್ಕೆಗಳು ಅಥವಾ ಒಂದಕ್ಕೊಂದು ಸೇರುವ ಕಪ್ಪು ಚುಕ್ಕೆಗಳಿವೆಯೇ ನೋಡಿ."
    ),

    "groundnut_yield_001": (
        "Check topsoil looseness and moisture around the root zone during pegging.",
        "காய்கள் உருவாகத் தொடங்கும் காலத்தில் வேரைச் சுற்றிய மேல் மண் தளர்வாகவும் ஈரமாகவும் உள்ளதா என்று பாருங்கள்.",
        "ಕಾಯಿ ಹಿಡಿಯುವ ಹಂತದಲ್ಲಿ ಬೇರುಗಳ ಸುತ್ತ ಮೇಲ್ಮಣ್ಣು ಸಡಿಲವಾಗಿದೆಯೇ ಮತ್ತು ತೇವವಿದೆಯೇ ನೋಡಿ."
    ),

    "maize_pest_001": (
        "Inspect the central whorl carefully for larvae, egg masses, or fresh sawdust-like frass.",
        "செடியின் நடுவில் சுருண்டுள்ள இலைகளில் புழுக்கள், முட்டைக் கூட்டங்கள் அல்லது மரத்தூள் போன்ற புதிய கழிவுகள் உள்ளனவா என்று பாருங்கள்.",
        "ಗಿಡದ ಮಧ್ಯದ ಸುರುಳಿಯಾದ ಎಲೆಗಳಲ್ಲಿ ಹುಳುಗಳು, ಮೊಟ್ಟೆಗಳ ಗುಂಪುಗಳು ಅಥವಾ ಮರದ ಪುಡಿಯಂತಹ ಹೊಸ ಕೀಟ ತ್ಯಾಜ್ಯವಿದೆಯೇ ನೋಡಿ."
    ),

    "maize_yield_001": (
        "Inspect cobs and whorls for hidden borer or armyworm damage.",
        "மக்காச்சோளக் கதிர்களிலும் நடுவில் சுருண்ட இலைகளிலும் தண்டுத்துளைப்பான் அல்லது படைப்புழு சேதம் உள்ளதா என்று பாருங்கள்.",
        "ಮೆಕ್ಕೆಜೋಳದ ತೆನೆಗಳು ಮತ್ತು ಸುರುಳಿಯಾದ ಎಲೆಗಳಲ್ಲಿ ಕಾಂಡ ಕೊರೆಯುವ ಹುಳು ಅಥವಾ ಸೈನಿಕ ಹುಳುವಿನ ಹಾನಿಯಿದೆಯೇ ನೋಡಿ."
    ),

    "pigeon_pea_pest_001": (
        "Inspect flower clusters for webbing and developing pods for round boreholes.",
        "பூங்கொத்துகளில் வலை போன்ற அமைப்புகளும் வளரும் காய்களில் வட்டத் துளைகளும் உள்ளனவா என்று பாருங்கள்.",
        "ಹೂವಿನ ಗೊಂಚಲುಗಳಲ್ಲಿ ಜಾಲಗಳು ಮತ್ತು ಬೆಳೆಯುತ್ತಿರುವ ಕಾಯಿಗಳಲ್ಲಿ ದುಂಡಗಿನ ರಂಧ್ರಗಳಿವೆಯೇ ನೋಡಿ."
    ),

    "pigeon_pea_yield_001": (
        "Inspect dropped buds and flowers for insect feeding or webbing.",
        "உதிர்ந்த மொட்டுகளிலும் பூக்களிலும் பூச்சிகள் தின்ற அடையாளங்கள் அல்லது வலைகள் உள்ளனவா என்று பாருங்கள்.",
        "ಉದುರಿದ ಮೊಗ್ಗುಗಳು ಮತ್ತು ಹೂವುಗಳಲ್ಲಿ ಕೀಟಗಳು ತಿಂದ ಗುರುತುಗಳು ಅಥವಾ ಜಾಲಗಳಿವೆಯೇ ನೋಡಿ."
    ),

    "ragi_disease_001": (
        "Inspect leaves, neck below the earhead, and fingers for dark brown lesions.",
        "ராகி இலைகளிலும் கதிருக்குக் கீழுள்ள பகுதியிலும் கதிரின் விரல் போன்ற பகுதிகளிலும் கரும்பழுப்பு நிறத் தழும்புகள் உள்ளனவா என்று பாருங்கள்.",
        "ರಾಗಿ ಎಲೆಗಳು, ತೆನೆಯ ಕೆಳಗಿನ ಕುತ್ತಿಗೆ ಭಾಗ ಮತ್ತು ತೆನೆಯ ಬೆರಳುಗಳಂತಹ ಭಾಗಗಳಲ್ಲಿ ಗಾಢ ಕಂದು ಕಲೆಗಳಿವೆಯೇ ನೋಡಿ."
    ),

    "ragi_pest_001": (
        "Inspect central shoots for dead hearts and check leaf undersides for caterpillars or egg masses.",
        "நடுத் தளிர்கள் வாடி இறந்துள்ளனவா, இலைகளின் கீழ்ப்பகுதியில் புழுக்கள் அல்லது முட்டைக் கூட்டங்கள் உள்ளனவா என்று பாருங்கள்.",
        "ಮಧ್ಯದ ಚಿಗುರುಗಳು ಒಣಗಿದೆಯೇ ಮತ್ತು ಎಲೆಗಳ ಕೆಳಭಾಗದಲ್ಲಿ ಮರಿಹುಳುಗಳು ಅಥವಾ ಮೊಟ್ಟೆಗಳ ಗುಂಪುಗಳಿವೆಯೇ ನೋಡಿ."
    ),

    "ragi_yield_001": (
        "Check soil moisture and weeding status, especially during early establishment and flowering.",
        "குறிப்பாக ஆரம்ப வளர்ச்சியிலும் பூக்கும் காலத்திலும் மண்ணின் ஈரப்பதத்தையும் களைகளின் நிலையையும் பாருங்கள்.",
        "ವಿಶೇಷವಾಗಿ ಆರಂಭಿಕ ಬೆಳವಣಿಗೆ ಮತ್ತು ಹೂ ಬಿಡುವ ಹಂತದಲ್ಲಿ ಮಣ್ಣಿನ ತೇವಾಂಶ ಹಾಗೂ ಕಳೆಗಳ ಸ್ಥಿತಿಯನ್ನು ಪರಿಶೀಲಿಸಿ."
    ),

    "rice_disease_001": (
        "Inspect leaves, nodes, and panicle necks for spindle-shaped lesions.",
        "நெல் இலைகளிலும் தண்டுக் கணுக்களிலும் கதிரின் கழுத்துப் பகுதியிலும் நடுவில் அகன்ற நீள்வடிவத் தழும்புகள் உள்ளனவா என்று பாருங்கள்.",
        "ಭತ್ತದ ಎಲೆಗಳು, ಕಾಂಡದ ಗಂಟುಗಳು ಮತ್ತು ತೆನೆಯ ಕುತ್ತಿಗೆ ಭಾಗದಲ್ಲಿ ಮಧ್ಯದಲ್ಲಿ ಅಗಲವಾದ ಉದ್ದನೆಯ ಕಲೆಗಳಿವೆಯೇ ನೋಡಿ."
    ),

    "rice_irrigation_001": (
        "Check actual field water depth and soil wetness before irrigating.",
        "நீர் பாய்ச்சுவதற்கு முன் வயலில் தேங்கியுள்ள நீரின் ஆழத்தையும் மண்ணின் ஈரத்தையும் நேரடியாகச் சரிபாருங்கள்.",
        "ನೀರು ಹಾಯಿಸುವ ಮೊದಲು ಹೊಲದಲ್ಲಿರುವ ನೀರಿನ ಆಳ ಮತ್ತು ಮಣ್ಣಿನ ತೇವಾಂಶವನ್ನು ನೇರವಾಗಿ ಪರಿಶೀಲಿಸಿ."
    ),

    "rice_pest_001": (
        "Inspect the base and leaves of plants for green leafhoppers and check whether yellowing starts at leaf tips.",
        "செடியின் அடிப்பகுதியிலும் இலைகளிலும் பச்சை தத்துப்பூச்சிகள் உள்ளனவா, இலை நுனியிலிருந்து மஞ்சள் நிறம் தொடங்குகிறதா என்று பாருங்கள்.",
        "ಗಿಡದ ಬುಡ ಮತ್ತು ಎಲೆಗಳಲ್ಲಿ ಹಸಿರು ಜಿಗಿಹುಳುಗಳಿವೆಯೇ ಹಾಗೂ ಎಲೆಯ ತುದಿಯಿಂದ ಹಳದಿಯಾಗಲು ಆರಂಭವಾಗಿದೆಯೇ ನೋಡಿ."
    ),

    "tomato_disease_001": (
        "Inspect lower and upper leaves for concentric ring spots or water-soaked lesions.",
        "கீழ் மற்றும் மேல் இலைகளில் ஒன்றுக்குள் ஒன்றாக வளையங்கள் போன்ற புள்ளிகள் அல்லது நீரில் நனைந்தது போன்ற தழும்புகள் உள்ளனவா என்று பாருங்கள்.",
        "ಕೆಳಗಿನ ಮತ್ತು ಮೇಲಿನ ಎಲೆಗಳಲ್ಲಿ ಒಂದರೊಳಗೊಂದು ವೃತ್ತಾಕಾರದ ಚುಕ್ಕೆಗಳು ಅಥವಾ ನೀರು ನೆನೆದಂತಹ ಕಲೆಗಳಿವೆಯೇ ನೋಡಿ."
    ),

    "tomato_symptom_001": (
        "Identify whether older or newer leaves are affected first.",
        "பழைய இலைகளா அல்லது புதிய இலைகளா முதலில் பாதிக்கப்பட்டுள்ளன என்று கவனியுங்கள்.",
        "ಹಳೆಯ ಎಲೆಗಳು ಅಥವಾ ಹೊಸ ಎಲೆಗಳು ಮೊದಲು ಬಾಧಿತವಾಗಿವೆಯೇ ಎಂದು ಗಮನಿಸಿ."
    )
}


NOTICE = {
    "en": "This is stored observation guidance, not a confirmed diagnosis.",
    "ta": "இது சேமிக்கப்பட்ட கண்காணிப்பு வழிகாட்டுதல் மட்டுமே. நோய் உறுதி செய்யப்படவில்லை.",
    "kn": "ಇದು ಸಂಗ್ರಹಿಸಿದ ಪರಿಶೀಲನಾ ಮಾರ್ಗದರ್ಶನ ಮಾತ್ರ. ರೋಗವನ್ನು ಖಚಿತಪಡಿಸಿಲ್ಲ."
}

PRECAUTION = {
    "en": "Seek local agricultural guidance before choosing treatment.",
    "ta": "சிகிச்சை முறையைத் தேர்ந்தெடுக்கும் முன் உள்ளூர் வேளாண் நிபுணரின் ஆலோசனையைப் பெறுங்கள்.",
    "kn": "ಚಿಕಿತ್ಸಾ ಕ್ರಮ ಆಯ್ಕೆ ಮಾಡುವ ಮೊದಲು ಸ್ಥಳೀಯ ಕೃಷಿ ತಜ್ಞರ ಸಲಹೆ ಪಡೆಯಿರಿ."
}

FOLLOW_UP = {
    "en": "What did you notice when checking your field?",
    "ta": "வயலைப் பரிசோதித்தபோது என்ன கவனித்தீர்கள்?",
    "kn": "ಹೊಲವನ್ನು ಪರಿಶೀಲಿಸಿದಾಗ ಏನು ಗಮನಿಸಿದಿರಿ?"
}


def localized_guidance(entry):

    observations = OBSERVATIONS.get(entry["id"])

    if observations is None:
        return {}

    # Do not use an old translation if its reference action changed.

    if observations[0] not in entry["recommended_actions"]:
        return {}

    result = {}

    for language, observation in zip(
        ("en", "ta", "kn"), observations
    ):

        answer = {
            "advice": (
                NOTICE[language] + " " +
                observation + " " +
                PRECAUTION[language]
            ),
            "follow_up_question": FOLLOW_UP[language]
        }

        try:

            validate_generated_answer(answer, language)
            validate_agricultural_answer(answer)

        except (ValueError, UnsafeAgriculturalAnswer):
            return {}

        result[language] = answer

    return result
