"""Conservative product-fact validation before storyboard generation.

This is source-grounding, not a guarantee that a publisher's claims are true.
It rejects mismatched product pages and contradictory numeric specifications.
"""
from __future__ import annotations

import re
from collections import defaultdict


def _tokens(value: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", str(value or "").lower()) if len(t) > 1}


def product_identity_matches(candidate: str, requested: str) -> bool:
    wanted = _tokens(requested)
    found = _tokens(candidate)
    if not wanted or not found:
        return False
    return len(wanted & found) / len(wanted) >= 0.75


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\s*[•|]\s*", str(text or ""))
    return [re.sub(r"\s+", " ", part).strip(" -•") for part in parts if len(part.strip()) >= 25]


def _numeric_signature(claim: str):
    numbers = re.findall(r"\b\d+(?:\.\d+)?\s*(?:%|mah|mah|hours?|hrs?|minutes?|mins?|gb|tb|mm|cm|kg|g|w|kw|hz|khz|mhz|ghz|mp|megapixels?)?\b", claim.lower())
    words = _tokens(re.sub(r"\b\d+(?:\.\d+)?\b", " ", claim))
    return numbers, words


def validate_product_research(product_name: str, research: dict, manual_description: str = "", manual_features=None) -> dict:
    """Return only product-matched source-grounded claims plus user input."""
    evidence = research.get("evidence") or []
    accepted_sources = []
    claims = []
    rejected_sources = []

    for item in evidence:
        source_name = item.get("product_name") or ""
        source = item.get("source") or {}
        if not product_identity_matches(source_name, product_name):
            rejected_sources.append(source)
            continue
        if source.get("url") and source not in accepted_sources:
            accepted_sources.append(source)
        for fact in _sentences(item.get("description", "")):
            claims.append({"text": fact, "source": source, "status": "source_supported"})
        for fact in item.get("features") or []:
            fact = re.sub(r"\s+", " ", str(fact)).strip()
            if len(fact) >= 3:
                claims.append({"text": fact, "source": source, "status": "source_supported"})

    # Deduplicate claims without changing source provenance.
    unique_claims = []
    seen = set()
    for claim in claims:
        key = claim["text"].lower()
        if key not in seen:
            unique_claims.append(claim)
            seen.add(key)

    # Detect conflicting numeric claims about substantially the same attribute.
    attribute_values = defaultdict(list)
    for claim in unique_claims:
        numbers, words = _numeric_signature(claim["text"])
        if not numbers:
            continue
        key_words = tuple(sorted(w for w in words if w not in {"the", "and", "with", "for", "from", "up", "to"}))
        if key_words:
            attribute_values[key_words].append((numbers, claim))

    conflicts = set()
    for entries in attribute_values.values():
        distinct = {tuple(numbers) for numbers, _ in entries}
        if len(distinct) > 1:
            conflicts.update(id(claim) for _, claim in entries)

    safe_claims = [claim for claim in unique_claims if id(claim) not in conflicts]
    conflicted_claims = [claim["text"] for claim in unique_claims if id(claim) in conflicts]

    manual_description = str(manual_description or "").strip()
    manual_features = [str(x).strip() for x in (manual_features or []) if str(x).strip()]
    # User-entered content is retained, but explicitly distinguished from sourced claims.
    description_parts = [manual_description] if manual_description else []
    description_parts.extend(claim["text"] for claim in safe_claims if claim["text"] not in description_parts)
    features = manual_features + [
        claim["text"] for claim in safe_claims
        if claim["text"] not in description_parts and claim["text"] not in manual_features
    ]

    return {
        "description": " ".join(description_parts)[:3500],
        "features": list(dict.fromkeys(features))[:20],
        "validated_claims": safe_claims[:40],
        "validated_sources": accepted_sources[:10],
        "rejected_sources": rejected_sources[:10],
        "conflicting_claims": conflicted_claims[:20],
        "validation_summary": {
            "accepted_claim_count": len(safe_claims),
            "conflicting_claim_count": len(conflicted_claims),
            "rejected_source_count": len(rejected_sources),
            "manual_content_present": bool(manual_description or manual_features),
            "method": "product identity matching, source attribution, duplicate removal and numeric conflict screening",
            "limitation": "Source-grounded claims are not independently proven true; publisher claims may still be inaccurate.",
        },
    }
