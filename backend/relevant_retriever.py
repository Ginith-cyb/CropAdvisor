from knowledge_retriever import retrieve, matched_crop_ids
from symptom_ranker import rank_symptoms

# Prototype multilingual search phrases.
SYMPTOM_GROUPS = {
    "brinjal_pest_001": [
        [
            "holes in fruits",
            "fruit holes",
            "holes in the fruits",
            "காய்களில் துளைகள்",
            "ಕಾಯಿಗಳಲ್ಲಿ ರಂಧ್ರಗಳು"
        ],
        [
            "damaged shoots",
            "wilting shoots",
            "தளிர்கள் சேதம்",
            "ಚಿಗುರುಗಳ ಹಾನಿ"
        ],
        [
            "caterpillars inside fruits",
            "காய்களில் புழுக்கள்",
            "ಕಾಯಿಗಳಲ್ಲಿ ಹುಳುಗಳು"
        ]
    ]
}

def retrieve_relevant(question, intent):
    records = retrieve(question, intent=intent)

    if intent == "unrelated":
        return {
            "status": "unrelated",
            "records": []
        }

    if len(matched_crop_ids(question)) > 1:
        return {"status": "ambiguous", "records": []}

    if not records:
        return {
            "status": "no_knowledge",
            "records": []
        }

    if intent not in ("pest_control", "crop_disease"):
        return {
            "status": "matched",
            "records": records
        }

    candidates = [
        {
            "id": record["id"],
            "symptom_groups": record.get("symptom_groups", SYMPTOM_GROUPS.get(record["id"], []))
        }
        for record in records
    ]

    ranking = rank_symptoms(question, candidates)

    if ranking["status"] != "matched":
        return {
            "status": ranking["status"],
            "records": []
        }

    selected_ids = {
        match["id"] for match in ranking["matches"]
    }

    return {
        "status": "matched",
        "records": [
            record for record in records
            if record["id"] in selected_ids
        ]
    }


if __name__ == "__main__":
    tests = [
        (
            "English pest",
            "My brinjal has holes in fruits",
            "pest_control",
            "matched",
            ["brinjal_pest_001"]
        ),
        (
            "Tamil pest",
            "கத்தரிக்காய் காய்களில் துளைகள் உள்ளன",
            "pest_control",
            "matched",
            ["brinjal_pest_001"]
        ),
        (
            "Kannada pest",
            "ಬದನೆಕಾಯಿ ಕಾಯಿಗಳಲ್ಲಿ ರಂಧ್ರಗಳು ಇವೆ",
            "pest_control",
            "matched",
            ["brinjal_pest_001"]
        ),
        (
            "Unknown pest",
            "My brinjal has white insects",
            "pest_control",
            "clarification_required",
            []
        ),
        (
            "Vague pest question",
            "My brinjal has pests",
            "pest_control",
            "clarification_required",
            []
        ),
        (
            "Yield problem",
            "Why are my brinjal fruits small?",
            "crop_yield",
            "matched",
            ["brinjal_yield_001"]
        ),
        (
            "Unknown crop",
            "My okra has pests",
            "pest_control",
            "no_knowledge",
            []
        ),
        (
            "Unrelated question",
            "Write a Java program about brinjal",
            "unrelated",
            "unrelated",
            []
        )
    ]

    passed = 0

    for name, question, intent, status, expected in tests:
        result = retrieve_relevant(question, intent)
        ids = sorted(r["id"] for r in result["records"])

        success = (
            result["status"] == status
            and ids == sorted(expected)
        )

        passed += int(success)

        print(f"{name}: {'PASS' if success else 'FAIL'}")
        print("Status:", result["status"])
        print("Retrieved:", ids)

    print(f"\nTotal passed: {passed}/{len(tests)}")
    assert passed == len(tests), "Retrieval regression failed"
