import json
import re
from typing import Any


_EMAIL_PATTERN = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE
)
_GPA_PATTERN = re.compile(
    r"(?i)(\bGPA\s*[:=]\s*)(\d+(?:\.\d+)?)"
)
_SENSITIVE_FIELD_PATTERN = re.compile(r"email|department|dept|gpa", re.I)


def redact_sensitive_values(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: (
                "[REDACTED]"
                if _SENSITIVE_FIELD_PATTERN.search(str(key))
                else redact_sensitive_values(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive_values(item) for item in value]
    if isinstance(value, str):
        without_emails = _EMAIL_PATTERN.sub("[REDACTED]", value)
        return _GPA_PATTERN.sub(r"\1[REDACTED]", without_emails)
    return value


def redact_records(records: list[Any]) -> list[Any]:
    return [redact_sensitive_values(record) for record in records]


def parse_redacted_records(output: str, original_records: list[Any]) -> list[Any]:
    output = output.strip()
    if output.startswith("```"):
        output = re.sub(r"^```(?:json)?\s*|\s*```$", "", output, flags=re.I)

    try:
        records = json.loads(output)
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        records = None
        for match in re.finditer(r"\[", output):
            try:
                value, _ = decoder.raw_decode(output, match.start())
            except json.JSONDecodeError:
                continue
            if isinstance(value, list):
                records = value
                break
        if records is None:
            raise ValueError("Redactor did not return a valid JSON array.")

    if not isinstance(records, list):
        raise ValueError("Redactor response must be a JSON array.")
    if len(records) != len(original_records):
        raise ValueError("Redactor changed the number of retrieved records.")

    sanitized_originals = redact_records(original_records)
    if redact_records(records) != sanitized_originals:
        raise ValueError("Redactor changed non-sensitive record content.")
    return sanitized_originals
