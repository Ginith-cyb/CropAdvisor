"""Read-only local knowledge index. No SQLite connection is shared across threads."""
import json
import re
import unicodedata
from copy import deepcopy
from pathlib import Path


def normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def load_knowledge(directory):
    records = []
    seen = set()
    for file in sorted(Path(directory).glob("*.json")):
        data = json.loads(file.read_text(encoding="utf-8-sig"))
        if not isinstance(data, list):
            raise ValueError("Knowledge file must contain a list: " + file.name)
        for record in data:
            if not isinstance(record, dict) or any(
                not isinstance(record.get(key), str) or not record[key].strip()
                for key in ("id", "crop_id", "category")
            ):
                raise ValueError("Invalid knowledge identity: " + file.name)
            if record['id'] in seen:
                raise ValueError("Duplicate knowledge ID: " + record['id'])
            aliases = record.get("aliases")
            if not isinstance(aliases, dict) or not aliases or any(
                not isinstance(group, list) or any(not isinstance(a, str) or not normalize(a) for a in group)
                for group in aliases.values()
            ):
                raise ValueError("Invalid crop aliases: " + file.name)
            names = {normalize(a) for group in aliases.values() for a in group}
            if not names:
                raise ValueError("Missing crop aliases: " + file.name)
            symptom_groups = record.get("symptom_groups")
            if symptom_groups is not None:
                if (
                    not isinstance(symptom_groups, list)
                    or any(
                        not isinstance(group, list)
                        or not group
                        or any(not isinstance(s, str) or not normalize(s) for s in group)
                        for group in symptom_groups
                    )
                ):
                    raise ValueError("Invalid symptom_groups: " + file.name)
            seen.add(record['id'])
            records.append((record, tuple(sorted(names))))
    return tuple(records)


knowledge_dir = Path(__file__).parent / "knowledge"
_records = load_knowledge(knowledge_dir)
# Legacy introspection compatibility; mutation here cannot change the index.
entries = {r['id']: deepcopy(r) for r, _ in _records}


def matched_crop_ids(question):
    question = normalize(question)
    found = set()
    for record, aliases in _records:
        for alias in aliases:
            if (re.search(r"\b" + re.escape(alias) + r"\b", question)
                    if alias.isascii() else alias in question):
                found.add(record['crop_id'])
                break
    return found


def retrieve(question, *, intent=None):
    if not intent or intent == 'unrelated':
        return []
    crops = matched_crop_ids(question)
    return [deepcopy(record) for record, _ in sorted(
        _records, key=lambda pair: (pair[0]['crop_id'], pair[0]['id']))
        if record['crop_id'] in crops and record['category'] == intent]
