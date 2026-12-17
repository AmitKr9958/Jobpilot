"""Screening-question engine (spec section 6, steps D–F).

Rules enforced here (do not weaken):
* only VERIFIED / USER_APPROVED facts may back an approved answer;
* unresolved or contradictory facts produce NEEDS_USER_INPUT, never a guess;
* generated text is validated (facts present, no invented dates/numbers,
  character limits respected) before it can be approved.

The engine is deterministic-first. AI (local Ollama through
``agent_ai_call``) is only allowed to *phrase* a verified fact set; its draft is
re-validated against the same rules and rejected on any inconsistency. Every AI
call is injected as a plain ``Callable[[str], str]`` so the whole module is
testable offline.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from .contracts import (
    ANSWER_APPROVED,
    ANSWER_NEEDS_INPUT,
    BrowserField,
    ScreenedAnswer,
)

__all__ = [
    "CATEGORIES",
    "classify_question",
    "deterministic_answer",
    "draft_answer",
    "screen_form",
    "validate_answer_text",
]

CATEGORIES = [
    "technical_experience",
    "power_bi_experience",
    "fabric_experience",
    "sql_experience",
    "dax_experience",
    "project_experience",
    "leadership",
    "certifications",
    "education",
    "employment_history",
    "salary",
    "notice_period",
    "location",
    "work_authorization",
    "legal_declaration",
    "personal_details",
    "other",
]

# A callable that sends a prompt to the configured AI provider and returns text.
AICall = Callable[[str], str]


# ---------------------------------------------------------------------------
# Classification (deterministic; ordered, first match wins)
# ---------------------------------------------------------------------------

_CLASSIFIERS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    (
        "legal_declaration",
        (
            r"\bi\s+(?:confirm|certify|declare|acknowledge|agree|consent|understand)\b",
            r"\bbackground\s+check\b",
            r"\bterms\s+(?:and|&)\s+conditions\b",
            r"\bprivacy\s+policy\b",
            r"\bconsent\b",
            r"\b(?:drug|alcohol)\s+(?:test|screening)\b",
            r"\bright\s+to\s+represent\b",
            r"\bnon[\s\-]?compete\b",
            r"\bi\s+authori[sz]e\s+(?:the\s+)?(?:verification|background)\b",
        ),
    ),
    (
        "work_authorization",
        (
            r"\bauthori[sz]ed\s+to\s+work\b",
            r"\bwork\s+authori[sz]ation\b",
            r"\bwork\s+permit\b",
            r"\bright\s+to\s+work\b",
            r"\blegally\s+(?:authori[sz]ed|eligible|entitled)\b",
            r"\bvisa\b",
            r"\bsponsor(?:ship|ed)?\b",
            r"\bimmigration\s+status\b",
            r"\bcitizen(?:ship)?\s+of\b",
        ),
    ),
    (
        "salary",
        (
            r"\bexpected\s+(?:ctc|salary|compensation|pay|package)\b",
            r"\bcurrent\s+(?:ctc|salary|compensation|package)\b",
            r"\bsalary\s+expectation",
            r"\bdesired\s+(?:salary|compensation|ctc)\b",
            r"\bcompensation\s+expectation",
            r"\bannual\s+(?:salary|compensation|ctc)\b",
            r"\bctc\b",
            r"\bremuneration\b",
            r"\bexpected\s+pay\b",
            r"\bsalary\s+(?:range|requirement)\b",
        ),
    ),
    (
        "notice_period",
        (
            r"\bnotice\s+period\b",
            r"\bhow\s+soon\s+can\s+you\s+(?:join|start)\b",
            r"\b(?:earliest\s+)?(?:joining|start|availability)\s+(?:date|time)\b",
            r"\bdate\s+of\s+joining\b",
            r"\bavailable\s+to\s+(?:join|start)\b",
            r"\bavailability\b",
            r"\bwhen\s+can\s+you\s+(?:join|start)\b",
            r"\bare\s+you\s+available\b",
            r"\bnotice\b",
        ),
    ),
    (
        "certifications",
        (
            r"\bpl[\s\-]?300\b",
            r"\bdp[\s\-]?700\b",
            r"\bcertif(?:ied|icate|ication)s?\b",
            r"\bpower\s+bi\s+(?:data\s+analyst|certification)\b",
            r"\bfabric\s+(?:analytics\s+engineer|certification)\b",
            r"\b(?:azure|microsoft)\s+certification\b",
            r"\bhave\s+you\s+passed\b",
            r"\bexam\b",
        ),
    ),
    (
        "location",
        (
            r"\brelocat",
            r"\bwilling\s+to\s+(?:relocate|move|travel)\b",
            r"\bcurrent\s+(?:location|city|country)\b",
            r"\bwhere\s+are\s+you\s+(?:currently\s+)?(?:based|located)\b",
            r"\bpreferred\s+(?:location|city)s?\b",
            r"\bwhich\s+(?:city|location)\b",
            r"\byour\s+(?:location|city)\b",
            r"\bopen\s+to\s+(?:relocation|moving)\b",
        ),
    ),
    (
        "power_bi_experience",
        (
            r"\bpower\s*bi\b",
            r"\bpowerbi\b",
            r"\bpbi\b",
        ),
    ),
    (
        "fabric_experience",
        (
            r"\bmicrosoft\s+fabric\b",
            r"\bfabric\b",
            r"\blakehouse\b",
            r"\bdirect\s+lake\b",
            r"\bone\s*lake\b",
        ),
    ),
    (
        "dax_experience",
        (
            r"\bdax\b",
            r"\bdata\s+analysis\s+expressions\b",
        ),
    ),
    (
        "sql_experience",
        (
            r"\bsql\b",
            r"\bt[\s\-]?sql\b",
            r"\btsql\b",
            r"\bstored\s+procedures?\b",
            r"\bquery\s+(?:tuning|optimization)\b",
        ),
    ),
    (
        "leadership",
        (
            r"\bleadership\b",
            r"\b(?:team|people)\s+(?:size|management)\b",
            r"\bhow\s+many\s+(?:people|analysts|members|direct\s+reports)\b",
            r"\bmanage(?:d|ment)?\b",
            r"\bsupervis(?:e|ed|ing|or)\b",
            r"\bmentor(?:ed|ing|ship)?\b",
            r"\bdirect\s+reports?\b",
            r"\bstakeholders?\b",
            r"\bteam\s+lead\b",
        ),
    ),
    (
        "education",
        (
            r"\beducation\b",
            r"\bdegree\b",
            r"\bqualification",
            r"\bbachelor",
            r"\bmaster'?s?\b",
            r"\bgraduate\b",
            r"\bgraduation\b",
            r"\buniversity\b",
            r"\bcollege\b",
            r"\bacademic",
            r"\bb\.?\s?tech\b",
            r"\bmba\b",
        ),
    ),
    (
        "employment_history",
        (
            r"\bemployment\s+(?:history|record|gap)\b",
            r"\bwork\s+(?:history|experience\s+history)\b",
            r"\bprevious\s+(?:company|employer|role)\b",
            r"\bcurrent\s+(?:company|employer|designation|job\s+title|role)\b",
            r"\b(?:current|present)\s+employee\b",
            r"\bwhy\s+(?:are|did)\s+you\s+(?:leaving|leave)\b",
            r"\breason\s+for\s+leaving\b",
            r"\bjob\s+title\b",
            r"\bdesignation\b",
            r"\bnotice\s+period\b",
        ),
    ),
    (
        "personal_details",
        (
            r"\bfull\s+name\b",
            r"\bfirst\s+name\b",
            r"\blast\s+name\b",
            r"\bemail\b",
            r"\be[\s\-]?mail\b",
            r"\bphone\b",
            r"\bmobile\b",
            r"\bcontact\s+(?:number|no)\b",
            r"\baddress\b",
            r"\bdate\s+of\s+birth\b",
            r"\bdob\b",
            r"\bgender\b",
            r"\bnationality\b",
            r"\blinkedin\b",
            r"\bportfolio\b",
            r"\bwebsite\b",
        ),
    ),
    (
        "project_experience",
        (
            r"\bprojects?\b",
            r"\bdashboards?\b",
            r"\bportfolio\s+of\s+work\b",
            r"\bcase\s+stud(?:y|ies)\b",
            r"\bachievements?\b",
            r"\bdeliverables?\b",
        ),
    ),
    (
        "technical_experience",
        (
            r"\btechnical\s+experience\b",
            r"\bprofessional\s+experience\b",
            r"\btotal\s+(?:work\s+)?experience\b",
            r"\byears?\s+of\s+(?:relevant\s+|professional\s+)?experience\b",
            r"\bhow\s+many\s+years?\b",
            r"\bhow\s+long\s+have\s+you\b",
            r"\bexperience\s+with\b",
            r"\bexperience\s+in\b",
            r"\bdata\s+(?:analytics|analysis|warehousing)\b",
            r"\bbusiness\s+intelligence\b",
            r"\betl\b",
            r"\bpower\s+query\b",
            r"\bexcel\b",
            r"\bpython\b",
            r"\btableau\b",
            r"\bazure\b",
            r"\bdata\s+model(?:ing|ling)?\b",
        ),
    ),
)

_COMPILED_CLASSIFIERS: Tuple[Tuple[str, Tuple[re.Pattern[str], ...]], ...] = tuple(
    (category, tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns))
    for category, patterns in _CLASSIFIERS
)

_YESNO_START = re.compile(
    r"^\s*(?:do|does|did|are|is|was|were|have|has|had|can|could|will|would|should|"
    r"may|might|shall)\b",
    re.IGNORECASE,
)
_OPEN_START = re.compile(
    r"^\s*(?:describe|explain|tell\s+(?:us|me)|why|how\s+do\s+you|how\s+would\s+you|"
    r"what\s+(?:is|are)\s+your\s+(?:career|professional|leadership|management)|"
    r"summari[sz]e|share|provide|walk\s+(?:us|me)\s+through|give\s+(?:us|me)\s+an?\s+example)",
    re.IGNORECASE,
)
_ASKS_YEARS = re.compile(
    r"\b(?:how\s+many|number\s+of|total)\s+(?:years?|yrs?)\b"
    r"|\b(?:years?|yrs?)\s+of\b"
    r"|\bexperience\s+(?:of\s+)?(?:over\s+)?\d"
    r"|\bhow\s+long\b"
    r"|\b\d+\+?\s*(?:years?|yrs?)\b",
    re.IGNORECASE,
)
_THRESHOLD_YEARS = re.compile(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)", re.IGNORECASE)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def classify_question(question_text: str, *, label: str = "") -> str:
    """Map a natural-language form question onto one CATEGORIES value."""
    combined = f"{question_text or ''} {label or ''}".strip()
    if not combined:
        return "other"
    for category, patterns in _COMPILED_CLASSIFIERS:
        for pattern in patterns:
            if pattern.search(combined):
                return category
    return "other"


# ---------------------------------------------------------------------------
# Fact lookup helpers
# ---------------------------------------------------------------------------


def _get_fact(facts: Dict[str, str], *keys: str) -> Tuple[Optional[str], Optional[str]]:
    """Return ``(key, display_value)`` for the first matching approved fact."""
    for key in keys:
        value = facts.get(key)
        if value is not None and str(value).strip():
            return key, str(value).strip()
    # Tolerate callers that pass bare keys (``total_experience``) or a different
    # category prefix for the same suffix.
    for key in keys:
        suffix = key.split(".")[-1]
        for fact_key, fact_value in facts.items():
            if fact_key.split(".")[-1] == suffix and str(fact_value).strip():
                return fact_key, str(fact_value).strip()
    return None, None


_TOTAL_EXPERIENCE_KEYS = (
    "employment.total_experience",
    "experience.total_experience",
    "total_experience",
)

_SKILL_YEARS: Dict[str, Tuple[str, Tuple[str, ...], Tuple[str, ...]]] = {
    "power_bi_experience": (
        "Power BI",
        ("skills.power_bi_years", "employment.power_bi_years", "power_bi_years"),
        ("power bi", "powerbi", "pbi"),
    ),
    "fabric_experience": (
        "Microsoft Fabric",
        ("skills.fabric_years", "employment.fabric_years", "fabric_years"),
        ("microsoft fabric", "fabric", "lakehouse", "direct lake"),
    ),
    "dax_experience": (
        "DAX",
        ("skills.dax_years", "employment.dax_years", "dax_years"),
        ("dax", "data analysis expressions"),
    ),
    "sql_experience": (
        "SQL",
        ("skills.sql_years", "employment.sql_years", "sql_years"),
        ("sql", "t-sql", "tsql"),
    ),
}

_SKILL_LIST_KEYS = (
    "skills.list",
    "skills.mentioned_in_resume",
    "skills",
    "skills.skills",
)

_CERT_ALIASES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("pl_300", ("pl-300", "pl 300", "pl300")),
    ("dp_700", ("dp-700", "dp 700", "dp700")),
)

_CERT_PENDING = re.compile(
    r"(not\s+(?:yet\s+)?passed|pursuing|pursue|in[\s\-]?progress|preparing"
    r"|scheduled|yet\s+to|not\s+certified|not\s+yet)",
    re.IGNORECASE,
)
_CERT_PASSED = re.compile(
    r"(?<!not\s)(\bpassed\b|\bcertified\b|\bcompleted\b|\bobtained\b|\bcleared\b)",
    re.IGNORECASE,
)


def _cert_code(question: str) -> Optional[str]:
    lowered = (question or "").lower()
    for code, aliases in _CERT_ALIASES:
        if any(alias in lowered for alias in aliases):
            return code
    return None


def _cert_truth(text: str) -> Optional[bool]:
    lowered = str(text or "").lower()
    if _CERT_PENDING.search(lowered):
        return False
    if _CERT_PASSED.search(lowered):
        return True
    return None


def _num(text: Any) -> Optional[float]:
    match = re.search(r"\d+(?:\.\d+)?", str(text or ""))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:  # pragma: no cover - defensive
        return None


def _fmt_num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _candidates_from_skills(facts: Dict[str, str]) -> List[str]:
    for key in _SKILL_LIST_KEYS:
        value = facts.get(key)
        if value is None or not str(value).strip():
            continue
        return [item.strip() for item in re.split(r"[,;|]", str(value)) if item.strip()]
    return []


def _inline_skill_match(question: str, facts: Dict[str, str]) -> Optional[str]:
    lowered = (question or "").lower()
    for item in _candidates_from_skills(facts):
        token = item.lower().strip()
        if len(token) < 2:
            continue
        if token in lowered:
            return item
    return None


# Result tuple: (candidates, source_fact_keys, reasoning, missing_reason)
_Result = Tuple[List[str], List[str], str, Optional[str]]


def _answered(*candidates: str, keys: Sequence[str] = (), reasoning: str = "") -> _Result:
    return list(candidates), list(keys), reasoning, None


def _missing(reason: str) -> _Result:
    return [], [], "", reason


def _yes_no(truth: bool, *, keys: Sequence[str], detail: str = "", reasoning: str = "") -> _Result:
    primary = "Yes" if truth else "No"
    candidates = [primary]
    if detail:
        candidates.append(detail)
    if not truth:
        candidates.append("Not certified")
    return _answered(*candidates, keys=keys, reasoning=reasoning)


# ---------------------------------------------------------------------------
# Option helpers
# ---------------------------------------------------------------------------


def _pick_option(candidates: Sequence[str], options: Sequence[str]) -> Optional[str]:
    norms = [(_norm(option), str(option)) for option in options]
    for candidate in candidates:
        normalized = _norm(candidate)
        if not normalized:
            continue
        for option_norm, option in norms:
            if option_norm and option_norm == normalized:
                return option
        for option_norm, option in norms:
            if option_norm and normalized.startswith(option_norm + " "):
                return option
        if normalized in {"yes", "no", "true", "false"}:
            want = "yes" if normalized in {"yes", "true"} else "no"
            for option_norm, option in norms:
                if option_norm == want or option_norm.startswith(want + " "):
                    return option
        matches = [option for option_norm, option in norms if option_norm and normalized in option_norm]
        if len(matches) == 1:
            return matches[0]
    return None


def _match_numeric_option(value: float, options: Sequence[str]) -> Optional[str]:
    for option in options:
        text = str(option)
        plus = re.search(r"(\d+(?:\.\d+)?)\s*\+", text)
        if plus:
            try:
                if value >= float(plus.group(1)):
                    return option
            except ValueError:
                pass
        more = re.search(
            r"(\d+(?:\.\d+)?)\s*(?:years?)?\s*(?:or\s+more|and\s+above|\+)",
            text,
            re.IGNORECASE,
        )
        if more:
            try:
                if value >= float(more.group(1)):
                    return option
            except ValueError:
                pass
        span = re.search(
            r"(\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)", text
        )
        if span:
            try:
                low, high = float(span.group(1)), float(span.group(2))
                if low <= value <= high:
                    return option
            except ValueError:
                pass
        under = re.search(r"(?:less\s+than|under|up\s+to|at\s+most)\s*(\d+(?:\.\d+)?)", text, re.IGNORECASE)
        if under:
            try:
                if value <= float(under.group(1)):
                    return option
            except ValueError:
                pass
    return None


# ---------------------------------------------------------------------------
# Category handlers (all deterministic; no DB, no AI)
# ---------------------------------------------------------------------------


def _answer_years(
    question: str,
    category: str,
    facts: Dict[str, str],
    *,
    field_type: str,
) -> _Result:
    if category in _SKILL_YEARS:
        skill_name, keys, _aliases = _SKILL_YEARS[category]
        fact_key, display = _get_fact(facts, *keys)
        if fact_key is None:
            total_key, total_display = _get_fact(facts, *_TOTAL_EXPERIENCE_KEYS)
            if total_key is not None:
                return _missing(
                    f"No approved {skill_name} years fact; only total experience "
                    f"({total_display}) is approved. The agent will not infer "
                    f"{skill_name} years from the aggregate."
                )
            return _missing(f"No approved {skill_name} experience fact.")
        number = _num(display)
        if number is None:
            return _missing(f"The approved {skill_name} fact has no numeric value.")
        return _answered(
            f"{_fmt_num(number)} years",
            display,
            keys=[fact_key],
            reasoning=f"Used the approved {skill_name} years fact.",
        )

    fact_key, display = _get_fact(facts, *_TOTAL_EXPERIENCE_KEYS)
    if fact_key is None:
        return _missing("No approved total-experience fact.")
    number = _num(display)
    if number is None:
        return _missing("The approved total-experience fact has no numeric value.")
    return _answered(
        f"{_fmt_num(number)} years",
        display,
        keys=[fact_key],
        reasoning="Used the approved total-experience fact (computed from employment dates).",
    )


def _handle_skill(category: str, question: str, facts: Dict[str, str]) -> _Result:
    skill_name, keys, aliases = _SKILL_YEARS[category]
    if _ASKS_YEARS.search(question):
        fact_key, display = _get_fact(facts, *keys)
        number = _num(display) if fact_key else None
        if fact_key is not None and number is not None:
            threshold = _THRESHOLD_YEARS.search(question)
            if _YESNO_START.search(question) and threshold:
                try:
                    if number >= float(threshold.group(1)):
                        return _answered("Yes", display, keys=[fact_key], reasoning="Approved years fact meets the asked threshold.")
                    return _answered("No", display, keys=[fact_key], reasoning="Approved years fact is below the asked threshold.")
                except ValueError:
                    pass
            return _answered(
                f"{_fmt_num(number)} years",
                display,
                keys=[fact_key],
                reasoning=f"Used the approved {skill_name} years fact.",
            )
        total_key, total_display = _get_fact(facts, *_TOTAL_EXPERIENCE_KEYS)
        if total_key is not None:
            return _missing(
                f"No approved {skill_name} years fact; only total experience "
                f"({total_display}) is approved, so {skill_name}-specific years cannot be answered."
            )
        return _missing(f"No approved {skill_name} experience fact.")

    if _OPEN_START.search(question):
        return _missing(f"Open-ended {skill_name} question needs a narrative answer.")

    listed = _candidates_from_skills(facts)
    matched = next(
        (item for item in listed if any(alias in item.lower() for alias in aliases)),
        None,
    )
    if matched is not None:
        return _answered(
            "Yes",
            f"Yes — {matched} is in the approved skills list.",
            keys=["skills.list"],
            reasoning="The approved skills list contains the asked technology.",
        )
    if listed:
        return _missing(
            f"The approved skills list does not confirm {skill_name}; absence is not evidence of no experience."
        )
    return _missing(f"No approved {skill_name} fact.")


def _handle_technical(question: str, facts: Dict[str, str]) -> _Result:
    if _ASKS_YEARS.search(question):
        return _answer_years(question, "technical_experience", facts, field_type="text")
    if _OPEN_START.search(question):
        return _missing("Open-ended technical question needs a narrative answer.")

    fact_key, display = _get_fact(facts, *_TOTAL_EXPERIENCE_KEYS)
    matched_skill = _inline_skill_match(question, facts)
    if _YESNO_START.search(question):
        if matched_skill is not None:
            return _answered(
                "Yes",
                f"Yes — {matched_skill} is in the approved skills list.",
                keys=["skills.list"],
                reasoning="The approved skills list contains the asked skill.",
            )
        if fact_key is not None:
            return _answered(
                "Yes",
                f"Yes — {display} of total experience is approved.",
                keys=[fact_key],
                reasoning="Answered from the approved total-experience fact.",
            )
        return _missing("No approved fact answers this technical-experience question.")

    if re.search(r"\b(?:which|what)\b.*\b(?:tools?|technolog|skills?|stack)\b", question, re.IGNORECASE):
        listed = _candidates_from_skills(facts)
        if listed:
            keys = ["skills.list"] if facts.get("skills.list") else []
            return _answered(
                ", ".join(listed[:12]),
                keys=keys,
                reasoning="Answered from the approved skills list.",
            )
    if matched_skill is not None:
        return _answered(
            f"Yes — {matched_skill} is in the approved skills list.",
            keys=["skills.list"],
            reasoning="The approved skills list contains the asked skill.",
        )
    if fact_key is not None:
        return _answered(
            f"{display} of total experience",
            keys=[fact_key],
            reasoning="Answered from the approved total-experience fact.",
        )
    return _missing("No approved technical-experience fact.")


def _handle_certifications(question: str, facts: Dict[str, str]) -> _Result:
    code = _cert_code(question)
    if code:
        fact_key, display = _get_fact(facts, f"certifications.{code}_status", f"{code}_status")
        if fact_key is None:
            label = code.upper().replace("_", "-")
            return _missing(f"No approved {label} status fact.")
        if _OPEN_START.search(question):
            return _answered(display, keys=[fact_key], reasoning="Used the approved certification status fact.")
        truth = _cert_truth(display)
        if truth is None:
            return _missing(f"The approved certification status ({display}) does not say whether it was passed.")
        detail = display
        candidates = ["Yes", detail] if truth else ["No", "In progress", "Not certified", detail]
        if not truth and "progress" not in display.lower() and "pursuing" not in display.lower():
            candidates = ["No", "Not certified", detail]
        return _answered(
            *candidates,
            keys=[fact_key],
            reasoning=(
                "The approved certification fact says the certification has been passed."
                if truth
                else f"The approved certification fact says it has not been passed ({display})."
            ),
        )

    fact_key, display = _get_fact(
        facts,
        "certifications.list",
        "certifications.summary",
        "certifications.status",
    )
    if fact_key is None:
        return _missing("No approved certification fact.")
    if _YESNO_START.search(question) or re.search(r"\bany\s+certificat", question, re.IGNORECASE):
        return _answered("Yes", display, keys=[fact_key], reasoning="Approved certifications are listed.")
    return _answered(display, keys=[fact_key], reasoning="Used the approved certifications list.")


def _handle_salary(question: str, facts: Dict[str, str]) -> _Result:
    lowered = (question or "").lower()
    wants_current = bool(re.search(r"\bcurrent\b|\bpresent\b", lowered))
    wants_expected = bool(re.search(r"\bexpected\b|\bdesired\b|\bexpectation", lowered))

    if wants_current and not wants_expected:
        fact_key, display = _get_fact(
            facts,
            "preferences.current_salary",
            "employment.current_salary",
            "current_salary",
        )
        if fact_key is None:
            return _missing("No approved current salary fact; the agent will not invent one.")
        return _answered(display, keys=[fact_key], reasoning="Used the approved current salary fact.")

    fact_key, display = _get_fact(
        facts,
        "preferences.expected_salary",
        "employment.expected_salary",
        "expected_salary",
    )
    if fact_key is not None:
        return _answered(display, keys=[fact_key], reasoning="Used the approved expected salary fact.")
    min_key, min_display = _get_fact(
        facts,
        "preferences.expected_salary_min",
        "preferences.salary_min",
        "expected_salary_min",
    )
    max_key, max_display = _get_fact(
        facts,
        "preferences.expected_salary_max",
        "preferences.salary_max",
        "expected_salary_max",
    )
    keys = [key for key in (min_key, max_key) if key]
    if min_key and max_key and min_display != max_display:
        return _answered(
            f"{min_display} - {max_display}",
            keys=keys,
            reasoning="Used the approved expected salary range.",
        )
    if min_key:
        return _answered(f"From {min_display}", keys=keys, reasoning="Used the approved salary minimum.")
    if max_key:
        return _answered(f"Up to {max_display}", keys=keys, reasoning="Used the approved salary maximum.")

    if not wants_expected:
        current_key, current_display = _get_fact(
            facts,
            "preferences.current_salary",
            "employment.current_salary",
            "current_salary",
        )
        if current_key is not None:
            return _answered(
                current_display,
                keys=[current_key],
                reasoning="Only an approved current salary fact exists.",
            )
    return _missing("No approved expected salary fact; set the expected salary to answer this.")


def _handle_notice_period(question: str, facts: Dict[str, str]) -> _Result:
    fact_key, display = _get_fact(
        facts,
        "preferences.notice_period",
        "employment.notice_period",
        "notice_period",
    )
    if fact_key is not None:
        return _answered(display, keys=[fact_key], reasoning="Used the approved notice-period fact.")
    fact_key, display = _get_fact(
        facts,
        "preferences.availability",
        "employment.availability",
        "availability",
    )
    if fact_key is not None:
        return _answered(display, keys=[fact_key], reasoning="Used the approved availability fact.")
    return _missing("No approved notice-period or availability fact.")


def _handle_location(question: str, facts: Dict[str, str]) -> _Result:
    lowered = (question or "").lower()
    if re.search(r"\brelocat|\bwilling\s+to\s+(?:move|travel)\b|\bopen\s+to\s+(?:relocation|moving)\b", lowered):
        fact_key, display = _get_fact(
            facts,
            "preferences.willing_to_relocate",
            "employment.willing_to_relocate",
            "willing_to_relocate",
        )
        if fact_key is None:
            return _missing("No approved relocation preference fact.")
        truth = _truthy(display)
        if truth is None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved relocation preference.")
        return _answered(
            "Yes" if truth else "No",
            display,
            keys=[fact_key],
            reasoning="Answered from the approved relocation preference.",
        )
    if re.search(r"\bpreferred\s+(?:location|city)s?\b", lowered):
        fact_key, display = _get_fact(
            facts, "preferences.preferred_locations", "preferred_locations"
        )
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved preferred locations.")
    fact_key, display = _get_fact(facts, "contact.location", "personal.location", "contact.city")
    if fact_key is None:
        return _missing("No approved current location fact.")
    return _answered(display, keys=[fact_key], reasoning="Used the approved current location fact.")


def _truthy(text: str) -> Optional[bool]:
    lowered = _norm(text)
    if not lowered:
        return None
    if "not willing" in lowered or "unwilling" in lowered or "not authorized" in lowered:
        return False
    if lowered == "no" or lowered.startswith("no "):
        return False
    if lowered in {"false", "never"}:
        return False
    if lowered.startswith("yes") or lowered in {"true", "willing", "authorized", "eligible"}:
        return True
    if re.search(r"\b(authori[sz]ed|eligible|permitted|willing)\b", lowered):
        return True
    return None


def _handle_work_authorization(question: str, facts: Dict[str, str]) -> _Result:
    fact_key, display = _get_fact(
        facts,
        "preferences.work_authorization",
        "employment.work_authorization",
        "work_authorization",
    )
    if fact_key is None:
        return _missing("No approved work-authorization fact.")
    for country in (
        "united states",
        "usa",
        "u.s.",
        "us",
        "uk",
        "united kingdom",
        "canada",
        "india",
        "australia",
        "germany",
        "singapore",
        "uae",
        "netherlands",
    ):
        if re.search(rf"\b{re.escape(country)}\b", question, re.IGNORECASE):
            if country.lower() not in display.lower() and _truthy(display) is not None:
                return _missing(
                    f"The approved work-authorization fact ({display}) does not cover "
                    f"the country asked about."
                )
            break
    truth = _truthy(display)
    if truth is True:
        return _answered("Yes", display, keys=[fact_key], reasoning="Answered from the approved work-authorization fact.")
    if truth is False:
        return _answered("No", display, keys=[fact_key], reasoning="Answered from the approved work-authorization fact.")
    return _answered(display, keys=[fact_key], reasoning="Used the approved work-authorization fact.")


_LEGAL_KEYS: Tuple[Tuple[re.Pattern[str], Tuple[str, ...]], ...] = (
    (
        re.compile(r"background\s+check", re.IGNORECASE),
        (
            "legal.background_check_consent",
            "preferences.legal_background_check_consent",
            "legal.background_check",
        ),
    ),
    (
        re.compile(r"terms\s+(?:and|&)\s+conditions|privacy\s+policy|\bterms\b", re.IGNORECASE),
        (
            "legal.terms_and_conditions",
            "legal.terms_accepted",
            "preferences.legal_terms_accepted",
        ),
    ),
    (
        re.compile(r"drug|alcohol", re.IGNORECASE),
        ("legal.drug_test_consent", "legal.drug_screening_consent"),
    ),
    (
        re.compile(r"authori[sz]e\s+(?:the\s+)?(?:verification|background)|right\s+to\s+represent", re.IGNORECASE),
        ("legal.verification_authorized", "legal.right_to_represent"),
    ),
)


def _handle_legal(question: str, facts: Dict[str, str]) -> _Result:
    keys: Tuple[str, ...] = ()
    for pattern, candidate_keys in _LEGAL_KEYS:
        if pattern.search(question or ""):
            keys = candidate_keys
            break
    if not keys:
        keys = ("legal.general_declaration", "legal.declaration", "preferences.legal_consent")
    fact_key, display = _get_fact(facts, *keys)
    if fact_key is None:
        return _missing(
            "Legal declarations require an explicit USER_APPROVED answer; none is stored."
        )
    truth = _truthy(display)
    if truth is None:
        return _answered(display, keys=[fact_key], reasoning="Used the user-approved legal declaration.")
    return _answered(
        "Yes" if truth else "No",
        display,
        keys=[fact_key],
        reasoning="Used the user-approved legal declaration.",
    )


def _handle_personal_details(question: str, facts: Dict[str, str]) -> _Result:
    lowered = (question or "").lower()
    if re.search(r"\bfirst\s+name\b", lowered):
        fact_key, display = _get_fact(facts, "personal.full_name", "contact.full_name")
        if fact_key is not None:
            first = display.split()[0] if display.split() else ""
            if first:
                return _answered(first, keys=[fact_key], reasoning="First token of the approved full name.")
    if re.search(r"\blast\s+name\b|\bsurname\b|\bfamily\s+name\b", lowered):
        fact_key, display = _get_fact(facts, "personal.full_name", "contact.full_name")
        if fact_key is not None:
            parts = display.split()
            if len(parts) > 1:
                return _answered(" ".join(parts[1:]), keys=[fact_key], reasoning="Remainder of the approved full name.")
    if re.search(r"\bfull\s+name\b|\bname\b", lowered):
        fact_key, display = _get_fact(facts, "personal.full_name", "contact.full_name")
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved full name.")
    if re.search(r"\be[\s\-]?mail\b", lowered):
        fact_key, display = _get_fact(facts, "contact.email", "personal.email")
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved email.")
    if re.search(r"\bphone|\bmobile|\bcontact\s+(?:number|no)\b", lowered):
        fact_key, display = _get_fact(facts, "contact.phone", "personal.phone")
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved phone number.")
    if re.search(r"\blinkedin\b", lowered):
        fact_key, display = _get_fact(facts, "contact.linkedin_url", "personal.linkedin_url")
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved LinkedIn URL.")
    if re.search(r"\bportfolio|\bwebsite\b", lowered):
        fact_key, display = _get_fact(facts, "contact.portfolio_url", "personal.portfolio_url")
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved portfolio URL.")
    if re.search(r"\baddress\b", lowered):
        fact_key, display = _get_fact(facts, "contact.address", "personal.address", "contact.location")
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved address/location fact.")
    fact_key, display = _get_fact(facts, "contact.location", "personal.location")
    if fact_key is not None:
        return _answered(display, keys=[fact_key], reasoning="Used the approved location.")
    return _missing("No approved personal detail answers this question.")


def _handle_education(question: str, facts: Dict[str, str]) -> _Result:
    lowered = (question or "").lower()
    if re.search(r"\bhighest\s+(?:degree|qualification)|\bwhat\s+(?:degree|qualification)", lowered):
        fact_key, display = _get_fact(facts, "education.highest_degree", "education.degree")
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved highest degree.")
    degree_tokens = ("bachelor", "master", "mba", "b.tech", "btech", "phd", "doctor", "diploma", "bsc", "msc")
    asked = next((token for token in degree_tokens if token in lowered), None)
    if asked:
        for key in ("education.highest_degree", "education.summary", "education.list"):
            value = facts.get(key)
            if value and asked in str(value).lower():
                truth = _YESNO_START.search(question) or "do you have" in lowered
                if truth:
                    return _answered("Yes", str(value), keys=[key], reasoning="The approved education facts contain the asked degree.")
                return _answered(str(value), keys=[key], reasoning="Used the approved education facts.")
        if _YESNO_START.search(question):
            return _missing(
                "The approved education facts do not confirm the asked degree; absence is not evidence of no degree."
            )
    fact_key, display = _get_fact(facts, "education.highest_degree", "education.summary", "education.list")
    if fact_key is not None:
        return _answered(display, keys=[fact_key], reasoning="Used the approved education facts.")
    return _missing("No approved education fact.")


def _handle_employment_history(question: str, facts: Dict[str, str]) -> _Result:
    lowered = (question or "").lower()
    if re.search(r"\bcurrent\s+(?:company|employer)\b|\bpresent\s+employer\b", lowered):
        fact_key, display = _get_fact(facts, "employment.current_company")
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved current company.")
        return _missing("No approved current-company fact.")
    if re.search(r"\bcurrent\s+(?:designation|job\s+title|role)\b|\bdesignation\b|\bjob\s+title\b", lowered):
        fact_key, display = _get_fact(facts, "employment.current_designation")
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved current designation.")
        return _missing("No approved current-designation fact.")
    fact_key, display = _get_fact(facts, "employment.roles_summary", "employment.experience_summary")
    if fact_key is not None and not _OPEN_START.search(question) and not re.search(r"\bgap\b|\bwhy\b|\bleaving\b", lowered):
        return _answered(display, keys=[fact_key], reasoning="Used the approved roles summary.")
    if re.search(r"\bgap\b|\bwhy\b|\bleaving\b", lowered):
        return _missing("No approved fact explains a leaving reason or employment gap.")
    return _missing("No approved employment-history fact.")


def _handle_leadership(question: str, facts: Dict[str, str]) -> _Result:
    lowered = (question or "").lower()
    if re.search(r"\bhow\s+many\s+(?:people|analysts|members|reports)|team\s+size|\bsize\s+of\s+your\s+team\b", lowered):
        fact_key, display = _get_fact(
            facts, "employment.team_size", "leadership.team_size", "team_size"
        )
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved team-size fact.")
        return _missing("No approved team-size fact.")
    if _OPEN_START.search(question):
        return _missing("Open-ended leadership question needs a narrative answer.")
    fact_key, display = _get_fact(
        facts, "employment.team_size", "leadership.team_size", "team_size"
    )
    if fact_key is not None and (_YESNO_START.search(question) or "leadership" in lowered):
        number = _num(display)
        if number is not None and number > 0:
            return _answered(
                "Yes",
                f"Yes — I have led a team of {_fmt_num(number)}.",
                keys=[fact_key],
                reasoning="The approved team-size fact shows direct leadership.",
            )
    fact_key, display = _get_fact(facts, "leadership.experience", "leadership.management")
    if fact_key is not None:
        truth = _truthy(display)
        if truth is not None:
            return _answered("Yes" if truth else "No", display, keys=[fact_key], reasoning="Used the approved leadership fact.")
        return _answered(display, keys=[fact_key], reasoning="Used the approved leadership fact.")
    return _missing("No approved leadership fact.")


def _handle_project(question: str, facts: Dict[str, str]) -> _Result:
    lowered = (question or "").lower()
    if re.search(r"\bdashboards?\b", lowered):
        fact_key, display = _get_fact(
            facts,
            "employment.dashboards_delivered",
            "project.dashboards_delivered",
            "dashboards_delivered",
        )
        if fact_key is not None:
            return _answered(display, keys=[fact_key], reasoning="Used the approved dashboards fact.")
        return _missing("No approved dashboards-delivered fact.")
    fact_key, display = _get_fact(facts, "employment.project_highlights", "project.highlights")
    if fact_key is not None and not _OPEN_START.search(question):
        return _answered(display, keys=[fact_key], reasoning="Used the approved project facts.")
    return _missing("Open-ended project question needs a narrative answer.")


# ---------------------------------------------------------------------------
# Deterministic answer assembly
# ---------------------------------------------------------------------------


def _needs_screened(
    question: str,
    category: str,
    reason: str,
    *,
    reasoning: str = "",
    generated_by: str = "deterministic",
    model: Optional[str] = None,
) -> ScreenedAnswer:
    return ScreenedAnswer(
        question_text=question,
        category=category,
        answer_text=None,
        status=ANSWER_NEEDS_INPUT,
        source_fact_keys=[],
        generated_by=generated_by,
        model=model,
        reasoning=reasoning or "",
        blocked_reason=reason,
    )


def deterministic_answer(
    question_text: str,
    category: str,
    facts: Dict[str, str],
    *,
    options: Optional[Sequence[str]] = None,
    field_type: str = "text",
) -> ScreenedAnswer:
    """Answer from approved facts only — no AI. Returns NEEDS_INPUT when a fact
    is missing or when the question demands a decision the facts cannot settle."""
    question = _clean(question_text)
    facts = {str(key): str(value) for key, value in (facts or {}).items() if str(value).strip()}
    opts = [str(option).strip() for option in (options or []) if str(option).strip()]
    resolved_category = category if category in CATEGORIES else classify_question(question)
    field_type = (field_type or "text").strip().lower()
    if not question:
        return _needs_screened(question, resolved_category, "Empty question text.")

    result: _Result
    try:
        if resolved_category in _SKILL_YEARS:
            result = _handle_skill(resolved_category, question, facts)
        elif resolved_category == "technical_experience":
            result = _handle_technical(question, facts)
        elif resolved_category == "certifications":
            result = _handle_certifications(question, facts)
        elif resolved_category == "salary":
            result = _handle_salary(question, facts)
        elif resolved_category == "notice_period":
            result = _handle_notice_period(question, facts)
        elif resolved_category == "location":
            result = _handle_location(question, facts)
        elif resolved_category == "work_authorization":
            result = _handle_work_authorization(question, facts)
        elif resolved_category == "legal_declaration":
            result = _handle_legal(question, facts)
        elif resolved_category == "personal_details":
            result = _handle_personal_details(question, facts)
        elif resolved_category == "education":
            result = _handle_education(question, facts)
        elif resolved_category == "employment_history":
            result = _handle_employment_history(question, facts)
        elif resolved_category == "leadership":
            result = _handle_leadership(question, facts)
        elif resolved_category == "project_experience":
            result = _handle_project(question, facts)
        else:
            result = _missing("No approved fact answers this question.")
    except Exception as exc:  # noqa: BLE001 - never let a bad fact crash the worker
        return _needs_screened(
            question,
            resolved_category,
            f"Screening failed ({type(exc).__name__}); mark for user input.",
        )

    candidates, keys, reasoning, missing_reason = result
    if missing_reason is not None or not candidates:
        return _needs_screened(
            question,
            resolved_category,
            missing_reason or "No approved fact answers this question.",
            reasoning=reasoning,
        )

    numeric: Optional[float] = None
    answer = _clean(candidates[0])
    if field_type == "number":
        numeric = _num(answer)
        if numeric is not None:
            answer = _fmt_num(numeric)
    else:
        numeric = _num(answer)

    if opts:
        chosen: Optional[str] = None
        if numeric is not None:
            chosen = _match_numeric_option(numeric, opts)
        if chosen is None:
            chosen = _pick_option(candidates, opts)
        if chosen is None:
            return _needs_screened(
                question,
                resolved_category,
                "Approved value does not match any available option: "
                + " / ".join(opts[:8]),
                reasoning=reasoning,
            )
        answer = chosen

    answer = _clean(answer)
    if not answer:
        return _needs_screened(question, resolved_category, "The approved fact has an empty value.")
    return ScreenedAnswer(
        question_text=question,
        category=resolved_category,
        answer_text=answer,
        status=ANSWER_APPROVED,
        source_fact_keys=keys,
        generated_by="deterministic",
        reasoning=reasoning or "Answered from approved facts.",
    )


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
_FOUR_DIGIT_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_PERCENT_RE = re.compile(r"\d+(?:[.,]\d+)?\s*%")
_CURRENCY_RE = re.compile(r"[₹$€£]\s*\d[\d,\.]*|\d[\d,\.]*\s*(?:lpa|lakh|crore|per\s+annum|p\.a\.)", re.IGNORECASE)


def _normalize_number(token: str) -> str:
    return token.replace(",", "").strip(".")


def _numbers_in(text: str) -> set[str]:
    return {_normalize_number(token) for token in _NUMBER_RE.findall(str(text or ""))}


def _allowed_numbers(
    facts: Dict[str, str], question: str, options: Sequence[str]
) -> set[str]:
    allowed: set[str] = set()
    for value in facts.values():
        allowed |= _numbers_in(str(value))
    allowed |= _numbers_in(question)
    for option in options:
        allowed |= _numbers_in(str(option))
    return allowed


def _contradictions(answer: str, facts: Dict[str, str], question: str) -> Optional[str]:
    text = str(answer or "").lower()
    # Certifications: never allow "certified" when the approved fact says the
    # certification was not passed (and vice versa).
    for key, value in facts.items():
        lowered_key = key.lower()
        if "pl_300" not in lowered_key and "dp_700" not in lowered_key:
            continue
        lowered_value = str(value).lower()
        if _CERT_PENDING.search(lowered_value):
            negated = re.search(r"\b(?:not|never|yet)\b", text) is not None
            if re.search(r"\b(?:certified|passed|completed|cleared)\b", text) and not negated:
                return (
                    "Answer claims a certification outcome that contradicts the "
                    f"approved fact ({value!r})."
                )
        elif _CERT_PASSED.search(lowered_value):
            if re.search(r"\bnot\s+(?:certified|passed)\b|\bhaven'?t\s+passed\b", text):
                return (
                    "Answer denies a certification that the approved fact records as passed."
                )
    # Work authorization: a plain "not authorized" fact may not be answered "Yes".
    for key, value in facts.items():
        if "work_authorization" not in key.lower():
            continue
        if _truthy(str(value)) is False and _norm(text) in {"yes", "true", "authorized", "i am authorized"}:
            return "Answer claims work authorization that the approved fact denies."
    return None


def validate_answer_text(
    answer: str,
    *,
    question_text: str,
    facts: Dict[str, str],
    max_length: Optional[int] = None,
    options: Optional[Sequence[str]] = None,
) -> Tuple[bool, str]:
    """Return (ok, reason). Rejects invented years/numbers not present in facts,
    empty answers, over-length answers and values outside a select's options."""
    text = _clean(answer)
    if not text:
        return False, "Answer is empty."
    if max_length is not None:
        try:
            limit = int(max_length)
        except (TypeError, ValueError):
            limit = None
        if limit is not None and limit > 0 and len(text) > limit:
            return False, f"Answer is {len(text)} characters; the field allows {limit}."
    facts = {str(key): str(value) for key, value in (facts or {}).items() if str(value).strip()}
    opts = [str(option).strip() for option in (options or []) if str(option).strip()]
    if opts:
        normalized = _norm(text)
        if not any(_norm(option) == normalized for option in opts):
            return False, "Answer is not one of the field's allowed options."

    allowed = _allowed_numbers(facts, question_text, opts)

    for match in _FOUR_DIGIT_YEAR_RE.finditer(text):
        if match.group(0) not in allowed:
            return False, (
                f"Answer mentions the year {match.group(0)}, which is not present in "
                "the approved facts."
            )
    for match in _PERCENT_RE.finditer(text):
        number = _normalize_number(match.group(0).replace("%", "").strip())
        if number not in allowed:
            return False, f"Answer invents the percentage {match.group(0).strip()}."
    for match in _CURRENCY_RE.finditer(text):
        numbers = _numbers_in(match.group(0))
        if numbers and not numbers.issubset(allowed):
            return False, f"Answer invents the amount {match.group(0).strip()}."

    for token in _numbers_in(text):
        if token not in allowed:
            return False, (
                f"Answer introduces the number {token}, which is not present in the "
                "approved facts."
            )

    contradiction = _contradictions(text, facts, question_text)
    if contradiction:
        return False, contradiction
    return True, ""


# ---------------------------------------------------------------------------
# AI-assisted drafting
# ---------------------------------------------------------------------------


_SYSTEM_PROMPT = (
    "You fill job-application screening questions for a candidate. You may ONLY "
    "use the approved facts supplied. Never invent, infer or embellish any fact, "
    "date, number, employer, certification or qualification. Reply with the "
    "answer text only - no explanation, no quotes, no markdown."
)

_NEEDS_MARKER = "NEEDS_USER_INPUT"


def _facts_block(facts: Dict[str, str], *, limit: int = 3500) -> str:
    lines: List[str] = []
    total = 0
    for key, value in sorted(facts.items()):
        if _secret_key(key):
            continue
        line = f"- {key}: {value}"
        if total + len(line) + 1 > limit:
            break
        lines.append(line)
        total += len(line) + 1
    return "\n".join(lines)


def _secret_key(key: str) -> bool:
    return bool(
        re.search(
            r"(password|secret|token|api[_\-]?key|credential|ssn|aadhaar|bank|otp)",
            key,
            re.IGNORECASE,
        )
    )


def _build_ai_prompt(
    question: str,
    category: str,
    facts: Dict[str, str],
    *,
    options: Sequence[str],
    max_length: Optional[int],
) -> str:
    lines = [
        f"Question category: {category}",
        "Approved facts:",
        _facts_block(facts) or "(none)",
        "",
        f"Question: {question}",
        "Rules:",
        "1. Answer using only the approved facts above. If they do not contain the answer, reply exactly: "
        + _NEEDS_MARKER,
        "2. Do not add any fact, date, number, employer, certification or qualification.",
    ]
    if options:
        lines.append(
            "3. Choose exactly one of these options (copy it verbatim): "
            + " | ".join(str(option) for option in options)
        )
    else:
        lines.append("3. Answer directly and concisely in one short sentence.")
    if max_length:
        lines.append(f"4. Maximum length: {max_length} characters.")
    return "\n".join(lines)


def _clean_ai_text(text: str) -> str:
    cleaned = str(text or "").strip()
    cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    cleaned = re.sub(r"^(?:answer|response)\s*[:\-]\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.strip().strip('"').strip("'").strip()
    return _clean(cleaned)


def _source_keys_for(answer: str, facts: Dict[str, str], *, limit: int = 5) -> List[str]:
    normalized_answer = _norm(answer)
    numbers = _numbers_in(answer)
    keys: List[str] = []
    for key, value in facts.items():
        if len(keys) >= limit:
            break
        normalized_value = _norm(value)
        if normalized_value and normalized_value in normalized_answer:
            keys.append(key)
            continue
        value_numbers = _numbers_in(value)
        if value_numbers and value_numbers & numbers:
            keys.append(key)
    return keys


def _load_approved_facts(db: Session, user_id: int) -> Dict[str, str]:
    try:
        from .knowledge import approved_fact_map

        return approved_fact_map(db, user_id)
    except Exception:  # noqa: BLE001 - screening must keep working without DB
        return {}


def draft_answer(
    db: Session,
    user_id: int,
    question_text: str,
    *,
    facts: Dict[str, str],
    options: Optional[Sequence[str]] = None,
    field_type: str = "text",
    max_length: Optional[int] = None,
    ai_call: Optional[AICall] = None,
    prefer_ai: bool = True,
) -> ScreenedAnswer:
    """Deterministic first; use AI only to phrase a verified fact set.

    The AI may never introduce facts. On any validation failure the result falls
    back to NEEDS_USER_INPUT with a reason.
    """
    question = _clean(question_text)
    approved = {str(key): str(value) for key, value in (facts or {}).items() if str(value).strip()}
    if not approved:
        approved = _load_approved_facts(db, user_id)
    opts = [str(option).strip() for option in (options or []) if str(option).strip()]
    category = classify_question(question)

    deterministic = deterministic_answer(
        question,
        category,
        approved,
        options=opts or None,
        field_type=field_type,
    )
    if deterministic.status == ANSWER_APPROVED and deterministic.answer_text:
        ok, reason = validate_answer_text(
            deterministic.answer_text,
            question_text=question,
            facts=approved,
            max_length=max_length,
            options=opts or None,
        )
        if ok:
            return deterministic
        return _needs_screened(
            question,
            category,
            reason,
            reasoning="Deterministic answer failed validation.",
        )

    if not prefer_ai or ai_call is None:
        return deterministic

    prompt = _build_ai_prompt(
        question,
        category,
        approved,
        options=opts,
        max_length=max_length,
    )
    try:
        raw = ai_call(prompt)
    except Exception as exc:  # noqa: BLE001 - local model may be unavailable
        return _needs_screened(
            question,
            category,
            f"AI provider unavailable ({type(exc).__name__}); "
            + (deterministic.blocked_reason or "no approved fact answers this question."),
            reasoning=deterministic.reasoning,
        )

    model = getattr(ai_call, "model", None) or getattr(ai_call, "model_name", None)
    raw_text = str(raw or "").strip()
    if not raw_text:
        return _needs_screened(
            question,
            category,
            "AI returned no answer; the question needs user input.",
            generated_by="ollama",
            model=model,
        )
    if raw_text.upper().startswith(_NEEDS_MARKER):
        return _needs_screened(
            question,
            category,
            "AI could not answer from the approved facts.",
            generated_by="ollama",
            model=model,
        )
    cleaned = _clean_ai_text(raw_text)
    if not cleaned:
        return _needs_screened(
            question,
            category,
            "AI returned no usable answer.",
            generated_by="ollama",
            model=model,
        )
    ok, reason = validate_answer_text(
        cleaned,
        question_text=question,
        facts=approved,
        max_length=max_length,
        options=opts or None,
    )
    if not ok:
        return _needs_screened(
            question,
            category,
            f"AI draft rejected: {reason}",
            reasoning="The AI draft did not pass fact validation.",
            generated_by="ollama",
            model=model,
        )
    return ScreenedAnswer(
        question_text=question,
        category=category,
        answer_text=cleaned,
        status=ANSWER_APPROVED,
        source_fact_keys=_source_keys_for(cleaned, approved),
        generated_by="ollama",
        model=model,
        reasoning="AI phrased an answer using only approved facts; the draft passed validation.",
    )


# ---------------------------------------------------------------------------
# Whole-form screening
# ---------------------------------------------------------------------------

_SKIP_FIELD_TYPES = frozenset(
    {"file", "upload", "submit", "button", "hidden", "image", "password", "reset", "search"}
)
_SKIP_LABEL_RE = re.compile(
    r"\b(?:upload|attachment|attach|resume\s+file|cv\s+file|cover\s+letter\s+file)\b",
    re.IGNORECASE,
)


def _is_question_field(field: BrowserField) -> bool:
    field_type = str(getattr(field, "field_type", "") or "text").strip().lower()
    if field_type in _SKIP_FIELD_TYPES:
        return False
    if not getattr(field, "visible", True):
        return False
    label = str(getattr(field, "label", "") or "").strip()
    name = str(getattr(field, "name", "") or "").strip()
    text = f"{label} {name}".strip()
    if not text:
        return False
    if _SKIP_LABEL_RE.search(label):
        return False
    if field_type in {"file", "upload"}:
        return False
    return True


def screen_form(
    db: Session,
    user_id: int,
    fields: List[BrowserField],
    *,
    facts: Optional[Dict[str, str]] = None,
    ai_call: Optional[AICall] = None,
) -> List[ScreenedAnswer]:
    """Screen every question-like field on a form, in page order."""
    approved = facts if facts is not None else _load_approved_facts(db, user_id)
    answers: List[ScreenedAnswer] = []
    for field in fields or []:
        if not isinstance(field, BrowserField):
            # Tolerate plain dicts for orchestrator convenience.
            try:
                field = BrowserField(
                    selector=str(field.get("selector") or ""),
                    label=str(field.get("label") or ""),
                    field_type=str(field.get("field_type") or "text"),
                    required=bool(field.get("required")),
                    options=[str(option) for option in (field.get("options") or [])],
                    max_length=field.get("max_length"),
                    name=field.get("name"),
                    visible=bool(field.get("visible", True)),
                )
            except AttributeError:
                continue
        if not _is_question_field(field):
            continue
        question = _clean(str(getattr(field, "label", "") or getattr(field, "name", "") or ""))
        if not question:
            continue
        answers.append(
            draft_answer(
                db,
                user_id,
                question,
                facts=approved,
                options=list(getattr(field, "options", []) or []),
                field_type=str(getattr(field, "field_type", "") or "text"),
                max_length=getattr(field, "max_length", None),
                ai_call=ai_call,
            )
        )
    return answers
