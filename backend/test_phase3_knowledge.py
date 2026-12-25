import unittest
from urllib.parse import urlsplit

import knowledge_retriever as kr
from relevant_retriever import retrieve_relevant
from symptom_ranker import rank_symptoms


class Phase3KnowledgeTests(unittest.TestCase):
    def test_all_eight_required_crops_covered_with_verified_metadata(self):
        records = [r for r, _ in kr._records]
        crops = {r["crop_id"] for r in records}
        expected_crops = {
            "rice", "ragi", "maize", "tomato",
            "brinjal", "chilli", "groundnut", "pigeon_pea",
        }
        self.assertTrue(expected_crops.issubset(crops), crops)
        for rec in records:
            self.assertEqual(rec["review_status"], "source_checked_expert_review_pending")
            parsed = urlsplit(rec["source_url"])
            self.assertEqual(parsed.scheme, "https", rec["id"])
            self.assertTrue(parsed.netloc, rec["id"])
            self.assertTrue(rec["last_verified"], rec["id"])
            self.assertEqual(set(rec["aliases"].keys()), {"en", "ta", "kn"})

    def test_multilingual_and_transliterated_retrieval_across_crops(self):
        cases = [
            ("My rice has spindle spots and blast", "crop_disease", "rice_disease_001"),
            ("நெல் பயிரில் பச்சை தத்துப்பூச்சி உள்ளது", "pest_control", "rice_pest_001"),
            ("ಭತ್ತದ ಬೆಳೆಗೆ ನೀರಾವರಿ ಹೇಗೆ ಕೊಡಬೇಕು", "irrigation", "rice_irrigation_001"),
            ("My ragi has neck blast and chaffy grains", "crop_disease", "ragi_disease_001"),
            ("ರಾಗಿಯಲ್ಲಿ ಕಾಂಡ ಕೊರಕ ಕಾಣಿಸಿದೆ", "pest_control", "ragi_pest_001"),
            ("Fall armyworm whorl damage in maize", "pest_control", "maize_pest_001"),
            ("Tomato leaves have dark brown concentric rings", "crop_disease", "tomato_disease_001"),
            ("thakkali leaves are yellow", "crop_symptom", "tomato_symptom_001"),
            ("My brinjal has wilting tender shoots", "pest_control", "brinjal_pest_001"),
            ("There is a hole in fruit of my brinjal", "pest_control", "brinjal_pest_001"),
            ("மிளகாய் இலை சுருட்டல் மற்றும் இலைப்பேன் உள்ளது", "pest_control", "chilli_pest_001"),
            ("ಶೇಂಗಾ ಎಲೆಯಲ್ಲಿ ಟಿಕ್ಕಾ ಎಲೆ ಚುಕ್ಕೆ ಕಾಣಿಸಿದೆ", "crop_disease", "groundnut_disease_001"),
            ("Pigeon pea has pod borer boreholes in pods", "pest_control", "pigeon_pea_pest_001"),
            ("துவரை செடியில் பூக்கள் உதிர்வது ஏன்?", "crop_yield", "pigeon_pea_yield_001"),
        ]
        for query, intent, expected_id in cases:
            res = retrieve_relevant(query, intent)
            self.assertEqual(res["status"], "matched", (query, res))
            self.assertEqual([r["id"] for r in res["records"]], [expected_id], query)

    def test_clause_scoped_negation_and_benign_negation(self):
        # Benign negation in a separate clause must not block a clear positive symptom.
        res = retrieve_relevant(
            "My brinjal has holes in fruits, I have not sprayed any pesticide yet",
            "pest_control",
        )
        self.assertEqual(res["status"], "matched")
        self.assertEqual([r["id"] for r in res["records"]], ["brinjal_pest_001"])

        # Negated symptom itself still requires clarification.
        neg = retrieve_relevant("My brinjal has no holes in fruits", "pest_control")
        self.assertEqual(neg["status"], "clarification_required")
        self.assertEqual(neg["records"], [])

    def test_ambiguity_detection_across_crops(self):
        res = retrieve_relevant("Rice and maize both have leaf spots", "crop_disease")
        self.assertEqual(res["status"], "ambiguous")
        self.assertEqual(res["records"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
