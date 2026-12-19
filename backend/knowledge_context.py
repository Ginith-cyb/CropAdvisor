import json

def build_context(records):
    fields = (
        "id",
        "crop_id",
        "category",
        "symptoms",
        "possible_causes",
        "verified_facts",
        "recommended_actions",
        "precautions",
        "region",
        "review_status"
    )

    context = [
        {key: record[key] for key in fields if key in record}
        for record in records
    ]

    sources = [
        {
            "entry_id": record["id"],
            "source_name": record.get("source_name"),
            "source_url": record.get("source_url"),
            "source_attribution": record.get("source_attribution"),
            "review_status": record.get("review_status"),
            "last_verified": record.get("last_verified")
        }
        for record in records
    ]

    return {
        "context": json.dumps(
            context,
            ensure_ascii=False,
            separators=(",", ":")
        ),
        "sources": sources
    }
