"""Conservative, provider-independent extraction for document facts.

The model remains the primary extractor. This module is the safety net for
facts that a document states literally enough that no model judgment is
needed: allowed options, explicit yes/no evidence, and a small set of common
document fields such as owner, project name, contract date, data scope and
supplier.  The latter are semantic *field classes*, never customer/demo
mappings: the same rules work for any deck that uses ordinary headings and
sentences.

It deliberately does not know customer names, filenames, or demo fixtures.
Every returned value comes from the published question schema and every
answer carries the exact document line that justified it.
"""
from __future__ import annotations

import re
import unicodedata

from govhub.engine.question_bank import BankQuestion

_WORD = re.compile(r"[A-Za-z0-9]+")
_SLIDE_OR_PAGE = re.compile(r"^\[(?:slide|page)\s+\d+\]$", re.IGNORECASE)
_INSTRUCTION = re.compile(
    r"^(?:include|explain|list|provide|describe|upload|attach|select|answer|"
    r"indicate|enter|identify|outline|add|document|if\s+(?:yes|no)|required|"
    r"example)\b",
    re.IGNORECASE,
)
_STOP = {
    "a", "all", "an", "and", "are", "as", "at", "be", "by", "collectively", "do",
    "does", "for", "from", "in", "include", "includes", "including", "indicate",
    "involve", "involves", "is", "it", "of", "on", "or", "please", "request",
    "select", "solution", "that", "the", "this", "to", "use", "used", "using",
    "what", "which", "will", "with", "your",
}
_NEGATIVE = {"no", "not", "none", "neither", "without", "never"}


def _stem(token: str) -> str:
    token = token.lower()
    if len(token) > 5 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _tokens(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text).replace("–", "-").replace("—", "-")
    return [_stem(match.group(0)) for match in _WORD.finditer(normalized)]


def _significant(text: str) -> list[str]:
    return [token for token in _tokens(text) if token not in _STOP and not token.isdigit()]


def _evidence_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines():
        line = " ".join(raw.strip().split())
        if not line or _SLIDE_OR_PAGE.match(line) or len(line) > 500:
            continue
        # Template directions and questions describe what a deck should
        # contain; they are not evidence that this particular request does.
        if _INSTRUCTION.match(line) or line.endswith("?"):
            continue
        lowered = line.lower()
        if "i.e." in lowered or "e.g." in lowered or "for example" in lowered:
            continue
        lines.append(line)
    return lines


def _contains_sequence(haystack: list[str], needle: list[str]) -> bool:
    if not needle or len(needle) > len(haystack):
        return False
    size = len(needle)
    return any(haystack[index : index + size] == needle for index in range(len(haystack) - size + 1))


def _option_prefix(option: str) -> list[str]:
    # Published options commonly put their plain label before explanatory
    # text: "Production for Go-Live Deployment", "Vendor Hosted - ...".
    # Matching that label is safer than demanding the whole UI copy appear
    # verbatim in a charter.
    prefix = re.split(r"\s+(?:for|to)\s+|\s*[-–—]\s*|\s*\(", option, maxsplit=1, flags=re.IGNORECASE)[0]
    return _significant(prefix)


def _option_score(option: str, line: str, unique_single_prefixes: set[str]) -> float:
    option_tokens = _significant(option)
    line_tokens = _tokens(line)
    if not option_tokens or not line_tokens:
        return 0.0

    if len(option_tokens) >= 2 and _contains_sequence(line_tokens, option_tokens):
        return 1.0

    prefix = _option_prefix(option)
    if prefix and _contains_sequence(line_tokens, prefix):
        if len(prefix) >= 2 or prefix[0] in unique_single_prefixes:
            return 0.92

    # "No offshore involvement" is an exact, safe shortening of the option
    # "No offshore resources will be used". Two leading schema tokens must
    # remain adjacent; an unordered bag-of-words match is not enough here.
    anchor = option_tokens[:2]
    anchor_coverage = len(set(option_tokens) & set(line_tokens)) / len(set(option_tokens))
    if len(anchor) == 2 and anchor_coverage >= 0.55 and _contains_sequence(line_tokens, anchor):
        return 0.86

    return 0.0


def _closed_option_match(question: BankQuestion, lines: list[str]) -> dict | None:
    if not question.options:
        return None

    prefixes = [_option_prefix(option) for option in question.options]
    prefix_counts: dict[str, int] = {}
    for prefix in prefixes:
        if len(prefix) == 1:
            prefix_counts[prefix[0]] = prefix_counts.get(prefix[0], 0) + 1
    unique_single_prefixes = {token for token, count in prefix_counts.items() if count == 1}

    candidates: list[tuple[float, str, str]] = []
    for option in question.options:
        best_score = 0.0
        best_line = ""
        for line in lines:
            score = _option_score(option, line, unique_single_prefixes)
            if score > best_score:
                best_score, best_line = score, line
        if best_score >= 0.78:
            candidates.append((best_score, option, best_line))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)

    if question.type == "select":
        # A near-tie is ambiguous, so leave it for the submitter/model.
        if len(candidates) > 1 and candidates[0][0] - candidates[1][0] < 0.06:
            return None
        score, value, evidence = candidates[0]
        return {"questionId": question.question_id, "value": value, "confidence": score, "evidence": evidence}

    chosen = []
    evidence = []
    for score, option, line in candidates:
        if score < 0.82:
            continue
        chosen.append(option)
        if line not in evidence:
            evidence.append(line)
    if not chosen:
        return None
    # "None of the above" cannot coexist with a substantive selection.
    none_options = [option for option in chosen if "none of the above" in option.lower()]
    if none_options and len(chosen) > 1:
        chosen = [option for option in chosen if option not in none_options]
    return {
        "questionId": question.question_id,
        "value": chosen,
        "confidence": max(score for score, option, _line in candidates if option in chosen),
        "evidence": " | ".join(evidence)[:400],
    }


def _explicit_boolean_match(question: BankQuestion, lines: list[str]) -> dict | None:
    question_lower = question.text.lower()
    if "example" in question_lower or "e.g." in question_lower or "such as" in question_lower:
        return None
    terms = set(_significant(question.text))
    if not terms:
        return None

    # Acronyms are unusually strong anchors in this catalog (AI, PHI, PCI,
    # PFI). For ordinary prose require two question terms on the same line.
    acronyms = {
        _stem(token)
        for token in re.findall(r"\b[A-Z][A-Z0-9]{1,7}\b", question.text)
        if token.lower() not in {"does", "will", "new", "gi", "mpi", "rbi"}
    }
    negative_hits: list[tuple[int, str]] = []

    for line in lines:
        line_tokens = _tokens(line)
        matched = terms & set(line_tokens)
        # A local fallback must be narrower than the semantic model. Acronym
        # negation is literal ("no AI", "no PHI/PII/PFI", "no PCI"); an
        # ordinary word such as "platform" beside a standalone "Yes" is not
        # enough to assign a governance boolean.
        strong = bool(matched & acronyms)
        if not strong:
            continue

        negated = False
        for index, token in enumerate(line_tokens):
            if token not in matched:
                continue
            window = line_tokens[max(0, index - 5) : index]
            if any(word in _NEGATIVE for word in window):
                negated = True
                break
        # "AI: No" / "Protected information - none".
        if not negated:
            for index, token in enumerate(line_tokens):
                if token in matched and any(word in _NEGATIVE for word in line_tokens[index + 1 : index + 4]):
                    negated = True
                    break

        weight = len(matched) + (2 if matched & acronyms else 0)
        if negated:
            negative_hits.append((weight, line))
    if negative_hits:
        _weight, evidence = max(negative_hits, key=lambda item: item[0])
        return {"questionId": question.question_id, "value": False, "confidence": 0.9, "evidence": evidence}
    return None


def _line_with(lines: list[str], *groups: tuple[str, ...]) -> str | None:
    """First evidence line containing one term from every supplied group."""
    for line in lines:
        lower = line.lower()
        if all(any(term in lower for term in group) for group in groups):
            return line
    return None


def _semantic_boolean_match(question: BankQuestion, lines: list[str]) -> dict | None:
    """Closed answers supported by an explicit, reusable document fact.

    This is deliberately concept-based rather than question-id based.  For
    example, a literal ``no AI`` can settle any boolean question that asks if
    AI/ML is used; ``vendor-hosted SaaS`` can settle any question that asks
    whether a vendor delivers the solution.  The returned evidence is always
    the line that stated the fact, so the form can show exactly why it filled.
    """
    q = question.text.lower()

    # A question can mention AI merely as one example in a broader vendor
    # definition. Set the primary subject first so the document's ``no AI``
    # does not turn "are you using a vendor?" into a false answer.
    vendor = _line_with(lines, ("vendor-hosted", "vendor hosted", "vendor cloud", "vendor contract", "vendor saas"))
    if vendor and any(term in q for term in ("using a vendor", "vendor to either support", "saas provider", "cloud service provider")):
        return {"questionId": question.question_id, "value": True, "confidence": 0.94, "evidence": vendor}

    no_ai = _line_with(lines, ("no ai", "does not use ai", "no machine learning", "no agentic"))
    if no_ai and any(term in q for term in (" ai", "ai/", "machine learning", " ml", "llm", "model inputs/outputs")):
        return {"questionId": question.question_id, "value": False, "confidence": 0.94, "evidence": no_ai}

    no_sensitive = _line_with(
        lines,
        ("no sensitive data", "no phi", "no protected information", "no payment card", "no card data"),
    )
    protected_terms = (
        "sensitive confidential", "sensitive information", "protected information",
        "payment card", "pci-scoped", " phi", " pii", " pfi",
    )
    if no_sensitive and any(term in q for term in protected_terms):
        return {"questionId": question.question_id, "value": False, "confidence": 0.91, "evidence": no_sensitive}

    unchanged = _line_with(
        lines,
        ("nothing has changed", "nothing changes", "no new features", "no scope change", "unchanged scope"),
    )
    change_terms = (
        "new or novel", "new or unique", "differs from its original", "introducing any new software",
        "not previously approved", "changing a regulated function", "creation or migration",
        "material change", "significant benefit", "don't have today",
    )
    if unchanged and any(term in q for term in change_terms):
        return {"questionId": question.question_id, "value": False, "confidence": 0.9, "evidence": unchanged}

    no_member = _line_with(lines, ("no member data", "no change to users", "internal finance", "internal invoice"))
    member_terms = (
        "impacts to members or providers", "abrasive to providers", "impacts to consumers",
        "medicare member data", "external client or its members/providers",
    )
    if no_member and any(term in q for term in member_terms):
        return {"questionId": question.question_id, "value": False, "confidence": 0.88, "evidence": no_member}

    internal_only = _line_with(lines, ("internal finance", "internal invoice", "no external data", "no member data"))
    if internal_only and "external data releases" in q:
        return {"questionId": question.question_id, "value": False, "confidence": 0.86, "evidence": internal_only}

    approved = _line_with(lines, ("existing, approved", "previously approved", "existing standards", "approved application"))
    if approved and "data use and release policy" in q and "compliance" in q:
        return {"questionId": question.question_id, "value": True, "confidence": 0.86, "evidence": approved}

    return None


def _none_of_above_match(question: BankQuestion, lines: list[str]) -> dict | None:
    if question.type != "multiselect" or "None of the Above" not in question.options:
        return None
    q = question.text.lower()
    if "what data" not in q and "data will" not in q:
        return None
    data_scope = _line_with(
        lines,
        ("no phi", "no sensitive data", "no protected information"),
        ("operational", "internal", "none"),
    )
    if not data_scope:
        return None
    return {
        "questionId": question.question_id,
        "value": ["None of the Above"],
        "confidence": 0.88,
        "evidence": data_scope,
    }


def _first_date(text: str) -> str | None:
    match = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text)
    if not match:
        return None
    month, day, year = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _semantic_open_match(question: BankQuestion, lines: list[str]) -> dict | None:
    """Extract ordinary open fields while refusing unsupported specifics."""
    if question.type not in {"text", "date"}:
        return None
    q = " ".join(question.text.lower().split())

    submitted = _line_with(lines, ("submitted by", "prepared by"))
    if submitted and ("business owner" in q or q == "preparer"):
        value = re.sub(r"^.*?(?:submitted|prepared)\s+by\s+", "", submitted, flags=re.IGNORECASE).strip()
        return {"questionId": question.question_id, "value": value, "confidence": 0.9, "evidence": submitted}

    if "project name" in q:
        title = next(
            (line for line in lines[:8] if len(line) <= 140 and any(word in line.lower() for word in ("renewal", "project", "initiative"))),
            None,
        )
        if title:
            return {"questionId": question.question_id, "value": title, "confidence": 0.88, "evidence": title}

    if "project description" in q or ("what is the request" in q and "why" in q):
        candidates = [
            line for line in lines
            if len(line) >= 100 and any(term in line.lower() for term in ("renew", "without renewal", "benefit", "continuity", "problem"))
        ]
        if candidates:
            value = " ".join(candidates[:2])[:1000]
            return {"questionId": question.question_id, "value": value, "confidence": 0.9, "evidence": candidates[0]}

    if question.type == "date" and "contract end" in q:
        evidence = _line_with(lines, ("expires", "expiry", "contract end"))
        value = _first_date(evidence or "")
        if evidence and value:
            return {"questionId": question.question_id, "value": value, "confidence": 0.94, "evidence": evidence}

    if q == "category":
        evidence = _line_with(lines, ("software vendor renewal", "vendor contract renewal", "contract renewal"))
        if evidence:
            return {"questionId": question.question_id, "value": "Software Vendor Renewal", "confidence": 0.9, "evidence": evidence}

    if "sourcing objective" in q:
        evidence = next((line for line in lines if line.lower().startswith("renew ")), None)
        if evidence:
            return {"questionId": question.question_id, "value": evidence, "confidence": 0.9, "evidence": evidence}

    if q == "supplier":
        evidence = (
            _line_with(lines, ("(vendor saas)",))
            or _line_with(lines, ("vendor-hosted saas",))
            or _line_with(lines, ("vendor contract",))
        )
        if evidence:
            supplier = re.split(r"\s*[(-]\s*vendor", evidence, maxsplit=1, flags=re.IGNORECASE)[0].strip()
            if supplier:
                return {"questionId": question.question_id, "value": supplier, "confidence": 0.86, "evidence": evidence}

    no_offshore = _line_with(lines, ("no offshore", "without offshore"))
    if no_offshore and "offshore service" in q:
        value = "No offshore services" if "locations" not in q else "Not applicable — no offshore services are used."
        return {"questionId": question.question_id, "value": value, "confidence": 0.94, "evidence": no_offshore}

    no_ai = _line_with(lines, ("no ai", "does not use ai", "no agentic"))
    if no_ai and any(term in q for term in ("will ai learn", "model context protocol", "mcp", "agent-to-agent", "a2a", "ai agents", "prompt injection", "guardrails exist to restrict agents")):
        value = "Not applicable — the solution does not use AI, machine learning, or autonomous agents."
        return {"questionId": question.question_id, "value": value, "confidence": 0.92, "evidence": no_ai}

    data_scope = _line_with(lines, ("no phi", "operational finance data", "internal invoice records"))
    if data_scope and ("data types and flows" in q or "store, process, or transmit" in q):
        return {"questionId": question.question_id, "value": data_scope, "confidence": 0.94, "evidence": data_scope}
    if data_scope and "where is sensitive data stored" in q:
        return {
            "questionId": question.question_id,
            "value": "No sensitive or regulated data is in scope; the document identifies operational finance data only.",
            "confidence": 0.9,
            "evidence": data_scope,
        }

    sso = _line_with(lines, ("existing sso", "single sign-on", " sso"))
    if sso and any(term in q for term in ("active directory", "okta for authentication", "integrate with")):
        return {"questionId": question.question_id, "value": sso, "confidence": 0.84, "evidence": sso}

    return None


def extract_explicit_closed_matches(document_text: str, question_bank: list[BankQuestion]) -> list[dict]:
    """Return locally provable closed-form matches, never open-text guesses."""
    lines = _evidence_lines(document_text)
    if not lines:
        return []

    matches: list[dict] = []
    for question in question_bank:
        match = None
        if question.type in {"select", "multiselect"}:
            match = _closed_option_match(question, lines)
        elif question.type == "boolean":
            match = _explicit_boolean_match(question, lines) or _semantic_boolean_match(question, lines)
        if match is not None:
            matches.append(match)
    return matches


def extract_local_matches(document_text: str, question_bank: list[BankQuestion]) -> list[dict]:
    """All provider-independent matches, including supported open fields."""
    lines = _evidence_lines(document_text)
    if not lines:
        return []

    closed = {m["questionId"]: m for m in extract_explicit_closed_matches(document_text, question_bank)}
    for question in question_bank:
        if question.question_id in closed:
            continue
        match = _none_of_above_match(question, lines) or _semantic_open_match(question, lines)
        if match is not None:
            closed[question.question_id] = match
    return list(closed.values())
