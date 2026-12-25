import re
import unicodedata

ASCII_NEGATION_RE = re.compile(r"\b(?:no|not|without|never|neither|none)\b")
NON_ASCII_NEGATIONS = ("இல்லை", "அல்ல", "இல்லாமல்", "ಇಲ್ಲ", "ಅಲ್ಲ", "ಇಲ್ಲದೆ")
CLAUSE_SPLIT_RE = re.compile(r"[,;.\n?!]+|\b(?:but|however|though|although|yet|while)\b")
SAFE_NEGATION_CONTEXT_RE = re.compile(
    r"\b(?:not|never)\s+(?:sprayed|applied|used|watered|irrigated|fertilized|treated)\b"
)


def normalize(text):
    text = unicodedata.normalize("NFC", text).casefold()
    return " ".join(text.split())


def _clause_has_negation(clause):
    cleaned = SAFE_NEGATION_CONTEXT_RE.sub(" ", clause)
    return bool(
        ASCII_NEGATION_RE.search(cleaned)
        or any(marker in cleaned for marker in NON_ASCII_NEGATIONS)
    )


def matches(question, keyword):
    keyword = normalize(keyword)

    if keyword.isascii():
        if re.search(r"\b" + re.escape(keyword) + r"\b", question):
            return True
        # Match simple plural/singular variants for English phrases (e.g. hole/holes, spot/spots).
        if len(keyword) >= 4:
            if keyword.endswith("s"):
                singular = keyword[:-1]
                if re.search(r"\b" + re.escape(singular) + r"s?\b", question):
                    return True
            else:
                if re.search(r"\b" + re.escape(keyword) + r"s\b", question):
                    return True
        return False

    return keyword in question


def _matches_positive(question, clauses, keyword):
    for clause in clauses:
        if matches(clause, keyword):
            if _clause_has_negation(clause):
                return "negated"
            return "matched"
    if matches(question, keyword):
        return "negated" if _clause_has_negation(question) else "matched"
    return "none"


def rank_symptoms(question, records):
    question = normalize(question)
    clauses = [c.strip() for c in CLAUSE_SPLIT_RE.split(question) if c.strip()]
    if not clauses:
        clauses = [question]

    ranked = []
    saw_negated = False

    for record in records:
        score = 0
        for group in record.get("symptom_groups", []):
            group_matched = False
            for alias in group:
                outcome = _matches_positive(question, clauses, alias)
                if outcome == "matched":
                    group_matched = True
                    break
                if outcome == "negated":
                    saw_negated = True
            if group_matched:
                score += 1

        if score > 0:
            ranked.append({
                "id": record["id"],
                "score": score
            })

    if saw_negated and not ranked:
        return {"status": "clarification_required", "matches": []}

    ranked.sort(key=lambda r: r["score"], reverse=True)

    if not ranked:
        return {
            "status": "clarification_required",
            "matches": []
        }

    best_score = ranked[0]["score"]

    best = [
        r for r in ranked
        if r["score"] == best_score
    ]

    return {
        "status": (
            "matched" if len(best) == 1
            else "ambiguous"
        ),
        "matches": best
    }

if __name__ == "__main__":

    # Synthetic test records only.
    # Not agricultural treatment recommendations.

    records = [
        {
            "id": "test_fruit_damage",
            "symptom_groups": [
                [
                    "holes in fruits",
                    "fruit holes",
                    "காய்களில் துளைகள்",
                    "ಕಾಯಿಗಳಲ್ಲಿ ರಂಧ್ರಗಳು"
                ],
                [
                    "damaged shoots",
                    "தளிர்கள் சேதம்",
                    "ಚಿಗುರುಗಳ ಹಾನಿ"
                ]
            ]
        },
        {
            "id": "test_white_insects",
            "symptom_groups": [
                [
                    "white insects",
                    "white bugs",
                    "வெள்ளை பூச்சிகள்",
                    "ಬಿಳಿ ಕೀಟಗಳು"
                ]
            ]
        }
    ]

    tests = [
        (
            "English fruit damage",
            "My brinjal has holes in fruits",
            "matched",
            ["test_fruit_damage"]
        ),
        (
            "Tamil fruit damage",
            "கத்தரிக்காய் காய்களில் துளைகள் உள்ளன",
            "matched",
            ["test_fruit_damage"]
        ),
        (
            "Kannada fruit damage",
            "ಬದನೆಕಾಯಿ ಕಾಯಿಗಳಲ್ಲಿ ರಂಧ್ರಗಳು ಇವೆ",
            "matched",
            ["test_fruit_damage"]
        ),
        (
            "English insects",
            "My brinjal has white insects",
            "matched",
            ["test_white_insects"]
        ),
        (
            "Tamil insects",
            "கத்தரிக்காய் செடியில் வெள்ளை பூச்சிகள்",
            "matched",
            ["test_white_insects"]
        ),
        (
            "Kannada insects",
            "ಬದನೆಕಾಯಿ ಗಿಡದಲ್ಲಿ ಬಿಳಿ ಕೀಟಗಳು",
            "matched",
            ["test_white_insects"]
        ),
        (
            "Ambiguous symptoms",
            "White insects and holes in fruits",
            "ambiguous",
            ["test_fruit_damage", "test_white_insects"]
        ),
        (
            "Unknown symptoms",
            "Something is wrong with my brinjal",
            "clarification_required",
            []
        )
    ]

    passed = 0

    for name, question, status, expected in tests:
        result = rank_symptoms(question, records)
        ids = sorted(r["id"] for r in result["matches"])

        success = (
            result["status"] == status
            and ids == sorted(expected)
        )

        passed += int(success)

        print(f"{name}: {'PASS' if success else 'FAIL'}")
        print("Status:", result["status"])
        print("Retrieved:", ids)

    print(f"\nTotal passed: {passed}/{len(tests)}")
    assert passed == len(tests), "Symptom regression failed"
