from __future__ import annotations

import base64
import binascii
import logging
from typing import Any

from fhir_mcp.backend.base import FhirBackend

logger = logging.getLogger(__name__)

# Clinical notes can be long. Each note is truncated to keep a multi-document
# response inside an agent's context budget.
_MAX_NOTE_CHARS = 4000


def _decode_note(attachment: dict[str, Any]) -> str | None:
    """Decode a DocumentReference attachment to text.

    Synthea stores note bodies as base64 in `attachment.data`. Returning the raw
    base64 to an agent is useless, so it is decoded here when it is text.
    """
    data = attachment.get("data")
    if not isinstance(data, str) or not data:
        return None
    content_type = str(attachment.get("contentType", "")).lower()
    if content_type and not content_type.startswith(("text/", "application/xml")):
        return None
    try:
        decoded = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        return None
    try:
        text = decoded.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if len(text) > _MAX_NOTE_CHARS:
        return text[:_MAX_NOTE_CHARS] + f"\n[truncated at {_MAX_NOTE_CHARS} characters]"
    return text


def collect_narrative_resources(
    backend: FhirBackend,
    patient_id: str,
    limit: int = 20,
) -> dict[str, Any]:
    """Collect a patient's clinical notes as decoded text for an agent to read."""
    docs = backend.search("DocumentReference", {"patient": patient_id})

    notes: list[dict[str, Any]] = []
    for doc in docs[:limit]:
        text: str | None = None
        for content in doc.get("content", []) or []:
            if isinstance(content, dict) and isinstance(content.get("attachment"), dict):
                text = _decode_note(content["attachment"])
                if text:
                    break
        raw_type = doc.get("type")
        type_concept: dict[str, Any] = raw_type if isinstance(raw_type, dict) else {}
        notes.append(
            {
                "id": doc.get("id"),
                "date": doc.get("date"),
                "type": type_concept.get("text"),
                "text": text,
                "text_available": text is not None,
            }
        )

    n_undecodable = sum(1 for n in notes if not n["text_available"])
    logger.info("narrative patient=%s documents=%d returned=%d", patient_id, len(docs), len(notes))
    return {
        "source": "narrative",
        "patient_id": patient_id,
        "total": len(docs),
        "returned": len(notes),
        "truncated": len(docs) > len(notes),
        "documents": notes,
        "note": (
            "Clinical note text for the agent to read and summarise. Notes are decoded "
            "from the FHIR attachment and truncated per document."
            + (f" {n_undecodable} document(s) had no decodable text body." if n_undecodable else "")
        ),
    }
