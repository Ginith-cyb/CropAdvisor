import unittest

from unittest.mock import patch

from weather_certainty import (
    validate_weather_uncertainty,
    WeatherCertaintyError
)

from answer_generator import generate_answer
from report_generator import generate_english_report
from report_service import validate_report_content

from test_language_recovery import response, prepared, TA, KN


BAD = {
    "en": "There is no chance of rain tomorrow.",
    "ta": "நாளைக்கு மழை பெய்ய வாய்ப்பில்லை.",
    "kn": "ನಾಳೆ ಮಳೆಯಾಗುವ ಸಾಧ್ಯತೆ ಇಲ್ಲ."
}

GOOD = {
    "en": {
        "advice": "Rain is unlikely according to the forecast.",
        "follow_up_question": "Which crop are you growing?"
    },
    "ta": {
        "advice": "மழை பெய்யும் வாய்ப்பு குறைவாக உள்ளது.",
        "follow_up_question": TA["follow_up_question"]
    },
    "kn": {
        "advice": "ಮಳೆಯಾಗುವ ಸಾಧ್ಯತೆ ಕಡಿಮೆ.",
        "follow_up_question": KN["follow_up_question"]
    }
}


def report(advice):

    return {
        "crop": "tomato",
        "problem_description": "The farmer asks about tomorrow's weather.",
        "possible_causes": [],
        "recommended_solutions": [advice],
        "maintenance_and_prevention": [],
        "precautions": [
            "Forecasts are estimates and may change."
        ],
        "follow_up_question": "Which crop are you growing?"
    }


class WeatherCertaintyTests(unittest.TestCase):

    def test_categorical_forecasts_rejected(self):

        for language, advice in BAD.items():
            with self.subTest(language=language):
                with self.assertRaises(WeatherCertaintyError):
                    validate_weather_uncertainty(
                        advice, language
                    )

    def test_cautious_forecasts_accepted(self):

        for language, answer in GOOD.items():
            with self.subTest(language=language):
                self.assertTrue(
                    validate_weather_uncertainty(
                        answer["advice"], language
                    )
                )

    def test_weather_answer_recovery(self):

        for language, answer in GOOD.items():

            with self.subTest(language=language):

                context = prepared(language)
                context["intent"] = "weather"
                context["guidance_mode"] = "weather_grounded"
                context["weather_facts"] = {
                    "tomorrow": {
                        "maximum_hourly_precipitation_probability": 0
                    }
                }

                bad_answer = {
                    **answer,
                    "advice": BAD[language]
                }

                with patch.dict(
                    "os.environ",
                    {"GEMINI_API_KEY": "synthetic-test-key"}
                ), patch(
                    "answer_generator.httpx.post",
                    side_effect=[
                        response(bad_answer),
                        response(answer)
                    ]
                ) as request:

                    result = generate_answer(context)

                    self.assertEqual(request.call_count, 2)
                    self.assertEqual(result["status"], "success")
                    self.assertEqual(
                        result["advice"], answer["advice"]
                    )

    def test_unsafe_report_not_approved(self):

        with self.assertRaises(WeatherCertaintyError):
            validate_report_content(report(BAD["en"]))

    def test_safe_report_accepted(self):

        result = validate_report_content(
            report(GOOD["en"]["advice"])
        )

        self.assertEqual(
            result["recommended_solutions"],
            [GOOD["en"]["advice"]]
        )

    def test_report_correction(self):

        with patch.dict(
            "os.environ",
            {"GEMINI_API_KEY": "synthetic-test-key"}
        ), patch(
            "report_generator.httpx.post",
            side_effect=[
                response(report(BAD["en"])),
                response(report(GOOD["en"]["advice"]))
            ]
        ) as request:

            result = generate_english_report(
                "Will it rain tomorrow?",
                GOOD["kn"]["advice"],
                "kn"
            )

            self.assertEqual(request.call_count, 2)
            self.assertEqual(result["status"], "success")
            self.assertEqual(result["report_language"], "en")
            self.assertEqual(
                result["report"]["recommended_solutions"],
                [GOOD["en"]["advice"]]
            )

    def test_report_attempt_limit(self):

        with patch.dict(
            "os.environ",
            {"GEMINI_API_KEY": "synthetic-test-key"}
        ), patch(
            "report_generator.httpx.post",
            side_effect=[
                response(status=503),
                response(report(BAD["en"]))
            ]
        ) as request, patch("gemini_client.time.sleep"):

            result = generate_english_report(
                "Will it rain tomorrow?",
                GOOD["kn"]["advice"],
                "kn"
            )

            self.assertEqual(request.call_count, 2)
            self.assertEqual(result["status"], "failed")
            self.assertNotIn("report", result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
