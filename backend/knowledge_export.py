import hashlib
import json

from pathlib import Path
from urllib.parse import urlsplit

from report_context import SourceReference


KNOWLEDGE_DIR = Path(__file__).resolve().parent / "knowledge"

SCHEMA_VERSION = 2

EXPORTABLE_REVIEW_STATES = {
    "source_checked_expert_review_pending",
    "expert_reviewed"
}

LANGUAGES = ("en", "ta", "kn")

LIST_FIELDS = (
    "symptoms",
    "possible_causes",
    "verified_facts",
    "recommended_actions",
    "precautions"
)


def required_text(record, key, max_length=2000):

    value = record.get(key)

    if not isinstance(value, str):
        raise ValueError("Invalid knowledge text")

    value = value.strip()

    if not 1 <= len(value) <= max_length:
        raise ValueError("Invalid knowledge text length")

    return value


def text_list(values):

    if not isinstance(values, list) or len(values) > 100:
        raise ValueError("Invalid knowledge list")

    result = []

    for value in values:

        if not isinstance(value, str):
            raise ValueError("Invalid knowledge item")

        value = value.strip()

        if not 1 <= len(value) <= 2000:
            raise ValueError("Invalid knowledge item length")

        result.append(value)

    return result


def export_entry(record):

    if not isinstance(record, dict):
        raise ValueError("Invalid knowledge entry")

    review = required_text(record, "review_status", 200)

    if review not in EXPORTABLE_REVIEW_STATES:
        return None

    source_url = required_text(record, "source_url")

    parsed = urlsplit(source_url)

    if parsed.username is not None:
        raise ValueError("Invalid source URL")

    source = SourceReference.model_validate({
        "source_name": required_text(record, "source_name", 200),
        "source_url": source_url,
        "review_status": review,
        "last_verified": required_text(record, "last_verified", 30)
    })

    aliases = record.get("aliases", {})

    if not isinstance(aliases, dict):
        raise ValueError("Invalid crop aliases")

    entry = {
        "id": required_text(record, "id", 128),
        "crop_id": required_text(record, "crop_id", 128),
        "category": required_text(record, "category", 128),

        "aliases": {
            lang: text_list(aliases.get(lang, []))
            for lang in LANGUAGES
        },

        "source_name": source.source_name,
        "source_url": source_url,
        "review_status": source.review_status,
        "last_verified": source.last_verified.isoformat()
    }

    for key in LIST_FIELDS:

        entry[key] = text_list(record.get(key, []))

    if not entry["recommended_actions"] and not entry["verified_facts"]:
        raise ValueError("Empty agricultural guidance")

    groups = record.get("symptom_groups", [])

    if not isinstance(groups, list) or len(groups) > 100:
        raise ValueError("Invalid symptom groups")

    entry["symptom_groups"] = [
        text_list(group) for group in groups
    ]

    for field in ("region", "source_attribution"):

        if record.get(field) is not None:
            entry[field] = required_text(record, field)

    from offline_localizations import localized_guidance

    localized = localized_guidance(entry)

    if localized:

        entry['offline_guidance'] = localized
        entry['localization_review_status'] = "expert_review_pending"

    return entry


def build_knowledge_bundle(root=None):

    directory = Path(root) if root is not None else KNOWLEDGE_DIR

    entries = []
    seen = set()
    omitted = 0

    files = sorted(directory.glob("*.json"))

    if not files or len(files) > 100:
        raise ValueError("Invalid knowledge directory")

    total_bytes = 0

    for file in files:

        raw = file.read_bytes()

        total_bytes += len(raw)

        if total_bytes > 4 * 1024 * 1024:
            raise ValueError("Knowledge bundle exceeds size limit")

        records = json.loads(raw.decode("utf-8-sig"))

        if not isinstance(records, list):
            raise ValueError("Expected knowledge entry list")

        for record in records:

            try:

                entry = export_entry(record)

            except (ValueError, TypeError, KeyError):

                omitted += 1
                continue

            if entry is None:
                omitted += 1
                continue

            if entry["id"] in seen:
                raise ValueError("Duplicate knowledge entry ID")

            seen.add(entry["id"])
            entries.append(entry)

    if not entries:
        raise ValueError("No exportable knowledge entries")

    if len(entries) > 2000:
        raise ValueError("Knowledge entry limit exceeded")

    entries.sort(key=lambda item: item["id"])

    bundle = {
        "schema_version": SCHEMA_VERSION,
        "guidance_language": "en",
        "alias_languages": list(LANGUAGES),
        "offline_guidance_languages": list(LANGUAGES),
        "entry_count": len(entries),
        "omitted_entries": omitted,
        "review_notice": (
            "Source-checked records may still require agricultural "
            "expert review. Use diagnostic uncertainty and safety "
            "checks before presenting offline advice."
        ),
        "entries": entries
    }

    canonical = json.dumps(
        bundle,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False
    ).encode("utf-8")

    bundle["bundle_version"] = hashlib.sha256(
        canonical
    ).hexdigest()

    return bundle
