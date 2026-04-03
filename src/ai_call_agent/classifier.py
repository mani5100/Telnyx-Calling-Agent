"""
classifier.py — classify a caller's spoken answer as YES, NO, or UNCLEAR.
"""

import re
from dataclasses import dataclass
from typing import Optional

# ---------------------------------------------------------------------------
# Contractions
# ---------------------------------------------------------------------------

CONTRACTIONS = {
    "i'm": "i am", "i've": "i have", "i'll": "i will", "i'd": "i would",
    "don't": "do not", "doesn't": "does not", "didn't": "did not",
    "haven't": "have not", "hasn't": "has not", "hadn't": "had not",
    "won't": "will not", "wouldn't": "would not", "can't": "cannot",
    "couldn't": "could not", "isn't": "is not", "aren't": "are not",
    "wasn't": "was not", "weren't": "were not", "it's": "it is",
    "that's": "that is", "there's": "there is", "ain't": "am not",
}

FILLERS = r'\b(uh+|um+|er|ah|like|you know|i mean|hmm+|let me think|actually)\b'

# ---------------------------------------------------------------------------
# ASR variant patterns (compiled at module level)
# ---------------------------------------------------------------------------

_ASR_INSURANCE = re.compile(
    r"\b(insuran[ct]e?|ensure[sd]?|assurance|in\s+surance|in\s+short)\b",
    re.IGNORECASE,
)
_ASR_YES_SOUND = re.compile(
    r"\b(uh[\s-]?huh|mm[\s-]?hmm|m[\s-]?hmm|mhm)\b",
    re.IGNORECASE,
)
_ASR_NO_SOUND = re.compile(
    r"\buh[\s-]?uh\b",
    re.IGNORECASE,
)
_ASR_KNOW_NO = re.compile(
    r"^know\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Classification dataclass
# ---------------------------------------------------------------------------

@dataclass
class Classification:
    result: str        # "YES" | "NO" | "UNCLEAR"
    confidence: str    # "HIGH" | "LOW"
    matched_rule: str  # e.g. "negation_override_0", "q1_no_domain_2", "no_match"
    normalized: str    # the post-normalization text, for audit logging


# ---------------------------------------------------------------------------
# Pattern lists — all compiled at module level
# ---------------------------------------------------------------------------

UNCLEAR_PATTERNS = [
    re.compile(r"\b(not sure|i am not sure|not certain|i am not certain)\b", re.IGNORECASE),
    re.compile(r"\b(maybe|possibly|probably|i guess|i suppose|sort of|kind of|i think so)\b", re.IGNORECASE),
    re.compile(r"\b(it depends|depends|it is complicated|that is a long story)\b", re.IGNORECASE),
    re.compile(r"\b(what was that|what did you say|could you repeat|say that again|come again|pardon)\b", re.IGNORECASE),
    re.compile(r"\b(i did not hear|i could not hear|i am sorry|excuse me)\b", re.IGNORECASE),
    re.compile(r"\bhello+\b", re.IGNORECASE),
    re.compile(r"\b(why (do you|are you) (want to know|asking)|what is this (for|about)|who is this)\b", re.IGNORECASE),
    re.compile(r"\b(call back later|now is not a good time|i am (busy|driving))\b", re.IGNORECASE),
    re.compile(r"\b(but|however|although|though|except)\b", re.IGNORECASE),
    re.compile(r"^[\s.]*$", re.IGNORECASE),
]

NO_MULTI = [
    re.compile(r"\b(of course not|absolutely not|definitely not|certainly not)\b", re.IGNORECASE),
    re.compile(r"\b(yeah no|no yeah)\b", re.IGNORECASE),
    re.compile(r"\b(not at all|not really|by no means)\b", re.IGNORECASE),
    re.compile(r"\b(no way|no chance|never)\b", re.IGNORECASE),
]

YES_MULTI = [
    re.compile(r"\b(no problem|no worries)\b", re.IGNORECASE),
    re.compile(r"\b(of course|sure thing|you bet|you betcha)\b", re.IGNORECASE),
    re.compile(r"\b(uh[\s-]?huh|mm[\s-]?hmm|m[\s-]?hmm|mhm)\b", re.IGNORECASE),
]

DOUBLE_NEG = re.compile(
    r"\b(not (un|without)|not no|never not|cannot not)\b",
    re.IGNORECASE,
)

DOUBLE_NEG_TO_YES = re.compile(
    r"\bnot\s+un(insured|covered|registered|owned)\b",
    re.IGNORECASE,
)

NEGATION_PATTERNS = [
    re.compile(r"\b(do not|does not|did not|am not|is not|are not|have not|has not)\b", re.IGNORECASE),
    re.compile(r"\b(i am not|it is not|that is not|there is not)\b", re.IGNORECASE),
    re.compile(r"\bnot\s+(the\s+)?(owner|insured|covered|mine|registered)\b", re.IGNORECASE),
    re.compile(r"^no\b", re.IGNORECASE),
    re.compile(r"^(no|know)\b", re.IGNORECASE),
]

YES_PATTERNS = [
    re.compile(r"\b(yes|yeah|yep|yup|yea|ya|sure|correct|absolutely|definitely|affirmative)\b", re.IGNORECASE),
    re.compile(r"\b(uh[\s-]?huh|mm[\s-]?hmm)\b", re.IGNORECASE),
    re.compile(r"\bi (do|did|have|got|carry)\b", re.IGNORECASE),
]

NO_PATTERNS = [
    re.compile(r"\b(no|nope|nah|na|naw|negative)\b", re.IGNORECASE),
    re.compile(r"\buh[\s-]?uh\b", re.IGNORECASE),
    re.compile(r"\b(i do not|i did not|i have not)\b", re.IGNORECASE),
]

Q1_YES_PATTERNS = [
    re.compile(r"\b(insured|coverage|covered|policy|premium|plan)\b", re.IGNORECASE),
    re.compile(r"\b(state\s*farm|geico|progressive|allstate|farmers|liberty\s*mutual|nationwide|usaa|esurance|travelers|aaa|amica|safeco|bristol\s*west|the\s*general|dairyland)\b", re.IGNORECASE),
    re.compile(r"\b(it is (active|current|up to date|valid|good))\b", re.IGNORECASE),
    re.compile(r"\b(full(y)?\s+cover(ed|age)|comprehensive|liability and collision)\b", re.IGNORECASE),
    re.compile(r"\b(i (have|got|carry|hold) (a )?(car |auto |vehicle )?(insurance|policy|coverage|plan))\b", re.IGNORECASE),
    re.compile(r"\b(my agent handles it|just renew(ed)?|i renew(ed)?|paid (my )?premium|auto.?renew)\b", re.IGNORECASE),
    re.compile(r"\bi am (on|under) (a|my|the|their|my (parents?|spouse|husband|wife)) policy\b", re.IGNORECASE),
]

Q1_NO_PATTERNS = [
    re.compile(r"\bi (do not|did not|have not) (have|carry|hold|got) (car |auto |vehicle )?(insurance|coverage|a policy)\b", re.IGNORECASE),
    re.compile(r"\bi am not insured\b", re.IGNORECASE),
    re.compile(r"\b(let it|my (insurance|policy|coverage)) (lapse[sd]?|expired?|ran out|cancelled?)\b", re.IGNORECASE),
    re.compile(r"\b(it|my (insurance|policy)) (lapsed?|expired?|ran out|is expired|was cancelled)\b", re.IGNORECASE),
    re.compile(r"\b(i (dropped|cancelled|let go of)|they cancelled) (it|my (insurance|policy|coverage))\b", re.IGNORECASE),
    re.compile(r"\bcannot afford\b", re.IGNORECASE),
    re.compile(r"\b(too expensive|could not keep up|behind on (payments|the bill))\b", re.IGNORECASE),
    re.compile(r"\b(been meaning|need|got to|gotta|have to|have yet) to (get|find|buy|purchase) (it|(car |auto )?insurance)\b", re.IGNORECASE),
    re.compile(r"\b(looking for|shopping (for|around for)|comparing) (quotes?|(car |auto )?insurance)\b", re.IGNORECASE),
    re.compile(r"\bhave not (gotten|got) (around to it|(car |auto )?insurance)\b", re.IGNORECASE),
]

Q2_YES_PATTERNS = [
    re.compile(r"\b(it is my (car|vehicle|truck|van|suv)|it is mine|i own it)\b", re.IGNORECASE),
    re.compile(r"\b(registered in my name|title is in my name|my name is on the title)\b", re.IGNORECASE),
    re.compile(r"\b(i bought it|i purchased it|i paid for it)\b", re.IGNORECASE),
    re.compile(r"\b(i make the payments|i finance it|it is paid off|i am paying it off)\b", re.IGNORECASE),
    re.compile(r"\b(i am the (primary|main|only|sole) (driver|owner))\b", re.IGNORECASE),
    re.compile(r"\bnobody else drives it\b", re.IGNORECASE),
    re.compile(r"\bi drive it every day\b", re.IGNORECASE),
]

Q2_NO_PATTERNS = [
    re.compile(r"\bit is (my )?(husband|wife|partner|boyfriend|girlfriend)(s)? (car|vehicle)\b", re.IGNORECASE),
    re.compile(r"\bit is (my )?(mom|dad|mother|father|parent)(s)? (car|vehicle)\b", re.IGNORECASE),
    re.compile(r"\b(company|employer|fleet|work) (car|vehicle)\b", re.IGNORECASE),
    re.compile(r"\b(my name is not on the title|it is not in my name|not registered to me)\b", re.IGNORECASE),
    re.compile(r"\b(title is not in my name|registered to my (wife|husband|partner))\b", re.IGNORECASE),
    re.compile(r"\bi am just (a driver|borrowing it|using it)\b", re.IGNORECASE),
    re.compile(r"\bi just (borrow|use) it( (sometimes|occasionally|when i need to))?\b", re.IGNORECASE),
    re.compile(r"\bi do not own (a car|it|one)\b", re.IGNORECASE),
]

Q2_AMBIGUOUS_PATTERNS = [
    re.compile(r"\bi am the primary driver\b", re.IGNORECASE),
    re.compile(r"\b(we share it|we both (drive|use) it|shared (car|vehicle))\b", re.IGNORECASE),
    re.compile(r"\bi (drive|use) it (the )?most(ly)?\b", re.IGNORECASE),
]

TEMPORAL_NEG = re.compile(
    r"\b(anymore|no longer|not anymore|expired|lapsed|cancelled|dropped|stopped|used to)\b",
    re.IGNORECASE,
)

HYPOTHETICAL_GUARD = re.compile(
    r"\b(if i (had|have|were|was)|what if|suppose|hypothetically|would have)\b",
    re.IGNORECASE,
)

DONT_KNOW_GUARD = re.compile(
    r"\b(do not|i do not)\s+know\b",
    re.IGNORECASE,
)

# compiled filler pattern for normalize()
_FILLER_RE = re.compile(FILLERS, re.IGNORECASE)

# ---------------------------------------------------------------------------
# normalize(text)
# ---------------------------------------------------------------------------

def normalize(text: str) -> str:
    """Normalize caller text in exactly 6 steps."""
    # Step 1: Strip Telnyx channel prefix
    if re.match(r"^channel", text, re.IGNORECASE):
        parts = text.split(": ", 1)
        if len(parts) == 2:
            text = parts[1]

    # Step 2: Lowercase
    text = text.lower()

    # Step 3: Expand contractions (must happen before punctuation strip)
    for contraction, expansion in CONTRACTIONS.items():
        text = re.sub(r'\b' + re.escape(contraction) + r'\b', expansion, text)

    # Step 3.5: Strip possessives — 's → s (must happen before punctuation strip)
    # Prevents "husband's" from becoming "husband s" (space breaks patterns)
    text = re.sub(r"'s\b", "s", text)

    # Step 4: Strip punctuation (replace [^\w\s] with space)
    text = re.sub(r'[^\w\s]', ' ', text)

    # Step 5: Collapse whitespace
    text = re.sub(r'\s+', ' ', text).strip()

    # Step 6: Remove filler words
    text = _FILLER_RE.sub('', text)

    # Collapse whitespace again after filler removal
    text = re.sub(r'\s+', ' ', text).strip()

    return text


# ---------------------------------------------------------------------------
# expand_asr_variants(text)
# ---------------------------------------------------------------------------

def expand_asr_variants(text: str) -> str:
    """Normalize known Deepgram misrecognitions on raw text before normalization."""
    # 1. Insurance variants → "insurance"
    text = _ASR_INSURANCE.sub("insurance", text)

    # 2. Affirmative backchannel sounds → "yes"
    text = _ASR_YES_SOUND.sub("yes", text)

    # 3. Negative sound → "no"
    text = _ASR_NO_SOUND.sub("no", text)

    # 4. Standalone "know" at start of string → "no"
    text = _ASR_KNOW_NO.sub("no", text)

    return text


# ---------------------------------------------------------------------------
# _leading_signal(normalized) helper
# ---------------------------------------------------------------------------

def _leading_signal(normalized: str) -> Optional[str]:
    """Check the first 3 tokens of the normalized string for a leading signal."""
    tokens = normalized.split()
    leading = " ".join(tokens[:3])

    if re.match(r'^(yes|yeah|yep|absolutely|definitely|correct|sure)\b', leading, re.IGNORECASE):
        return "YES"
    if re.match(r'^(no|nope|nah|not really|unfortunately)\b', leading, re.IGNORECASE):
        return "NO"
    return None


# ---------------------------------------------------------------------------
# classify(text, question) — 9-layer pipeline
# ---------------------------------------------------------------------------

def classify(text: str, question: str) -> Classification:
    """Classify a caller's spoken answer as YES, NO, or UNCLEAR.

    Parameters
    ----------
    text:     raw transcript string from the caller
    question: "Q1" (car insurance?) or "Q2" (car owner?)

    Returns
    -------
    Classification dataclass
    """

    # Layer 0: null / empty guard
    if not text or not text.strip():
        return Classification(
            result="UNCLEAR",
            confidence="LOW",
            matched_rule="empty_transcript",
            normalized="",
        )

    # Layer 1: UNCLEAR check on raw text (lowercased, before normalization)
    raw_lower = text.lower()
    for i, pattern in enumerate(UNCLEAR_PATTERNS):
        if pattern.search(raw_lower):
            return Classification(
                result="UNCLEAR",
                confidence="LOW",
                matched_rule=f"unclear_{i}",
                normalized="",
            )

    # Layer 2: normalize
    normalized = normalize(expand_asr_variants(text))

    # Layer 3: DONT_KNOW_GUARD — "I don't know" must not become NO via "know" homophone
    if DONT_KNOW_GUARD.search(normalized):
        return Classification(
            result="UNCLEAR",
            confidence="LOW",
            matched_rule="dont_know_guard",
            normalized=normalized,
        )

    # Layer 4: DOUBLE_NEG_TO_YES — specific double-negative → YES HIGH
    if DOUBLE_NEG_TO_YES.search(normalized):
        return Classification(
            result="YES",
            confidence="HIGH",
            matched_rule="double_neg_to_yes",
            normalized=normalized,
        )

    # Layer 5: DOUBLE_NEG guard — general double-negation → UNCLEAR
    if DOUBLE_NEG.search(normalized):
        return Classification(
            result="UNCLEAR",
            confidence="LOW",
            matched_rule="double_neg_guard",
            normalized=normalized,
        )

    # Layer 6: Collect signal hits

    # negation_hit
    negation_hit = False
    negation_rule = None
    for i, pattern in enumerate(NEGATION_PATTERNS):
        if pattern.search(normalized):
            negation_hit = True
            negation_rule = f"negation_override_{i}"
            break

    # no_multi_hit
    no_multi_hit = False
    no_multi_rule = None
    for i, pattern in enumerate(NO_MULTI):
        if pattern.search(normalized):
            no_multi_hit = True
            no_multi_rule = f"no_multi_{i}"
            break

    # yes_multi_hit
    yes_multi_hit = False
    yes_multi_rule = None
    for i, pattern in enumerate(YES_MULTI):
        if pattern.search(normalized):
            yes_multi_hit = True
            yes_multi_rule = f"yes_multi_{i}"
            break

    # TEMPORAL_NEG hit
    temporal_neg_hit = bool(TEMPORAL_NEG.search(normalized))

    # HYPOTHETICAL_GUARD hit
    hypothetical_hit = bool(HYPOTHETICAL_GUARD.search(normalized))

    # domain YES/NO hits
    yes_domain_hit = False
    yes_domain_rule = None
    no_domain_hit = False
    no_domain_rule = None

    if question == "Q1":
        for i, pattern in enumerate(Q1_YES_PATTERNS):
            if pattern.search(normalized):
                yes_domain_hit = True
                yes_domain_rule = f"q1_yes_domain_{i}"
                break
        for i, pattern in enumerate(Q1_NO_PATTERNS):
            if pattern.search(normalized):
                no_domain_hit = True
                no_domain_rule = f"q1_no_domain_{i}"
                break
    elif question == "Q2":
        for i, pattern in enumerate(Q2_YES_PATTERNS):
            if pattern.search(normalized):
                yes_domain_hit = True
                yes_domain_rule = f"q2_yes_domain_{i}"
                break
        for i, pattern in enumerate(Q2_NO_PATTERNS):
            if pattern.search(normalized):
                no_domain_hit = True
                no_domain_rule = f"q2_no_domain_{i}"
                break

    # Q2_AMBIGUOUS hit (only when question == "Q2")
    # Must be collected before domain YES so ambiguous phrases can suppress domain YES
    q2_ambiguous_hit = False
    q2_ambiguous_rule = None
    if question == "Q2":
        for i, pattern in enumerate(Q2_AMBIGUOUS_PATTERNS):
            if pattern.search(normalized):
                q2_ambiguous_hit = True
                q2_ambiguous_rule = f"q2_ambiguous_{i}"
                break

    # If Q2 ambiguous fired, clear the domain YES hit so YES LOW is returned (not YES HIGH)
    if q2_ambiguous_hit and yes_domain_hit and not no_domain_hit:
        yes_domain_hit = False
        yes_domain_rule = None

    # yes_primary_hit
    yes_primary_hit = False
    yes_primary_rule = None
    for i, pattern in enumerate(YES_PATTERNS):
        if pattern.search(normalized):
            yes_primary_hit = True
            yes_primary_rule = f"yes_primary_{i}"
            break

    # no_primary_hit
    no_primary_hit = False
    no_primary_rule = None
    for i, pattern in enumerate(NO_PATTERNS):
        if pattern.search(normalized):
            no_primary_hit = True
            no_primary_rule = f"no_primary_{i}"
            break

    # Aggregate YES / NO signal presence
    any_yes_signal = yes_multi_hit or yes_domain_hit or yes_primary_hit
    any_no_signal = no_multi_hit or no_domain_hit or no_primary_hit or negation_hit

    # Layer 7: Conflict resolution

    # 7a. HYPOTHETICAL_GUARD
    if hypothetical_hit:
        return Classification(
            result="UNCLEAR",
            confidence="LOW",
            matched_rule="hypothetical_guard",
            normalized=normalized,
        )

    # 7b. negation_hit AND any YES signal → NO HIGH
    # Exception: if yes_multi_hit, the YES_MULTI phrase takes precedence (e.g. "no problem")
    if negation_hit and any_yes_signal and not yes_multi_hit:
        return Classification(
            result="NO",
            confidence="HIGH",
            matched_rule=negation_rule,
            normalized=normalized,
        )

    # 7c. TEMPORAL_NEG fires AND any YES signal → NO HIGH
    # Exception: if yes_multi_hit, the YES_MULTI phrase takes precedence
    if temporal_neg_hit and any_yes_signal and not yes_multi_hit:
        return Classification(
            result="NO",
            confidence="HIGH",
            matched_rule="temporal_neg_override",
            normalized=normalized,
        )

    # 7d. Both YES and NO signals → UNCLEAR LOW "contradiction"
    #     Exception: if yes_multi_hit OR no_multi_hit, fall through to 7e/7f
    if any_yes_signal and any_no_signal and not yes_multi_hit and not no_multi_hit:
        leading = _leading_signal(normalized)
        if leading == "YES":
            return Classification(
                result="YES",
                confidence="HIGH",
                matched_rule="leading_signal_yes",
                normalized=normalized,
            )
        if leading == "NO":
            return Classification(
                result="NO",
                confidence="HIGH",
                matched_rule="leading_signal_no",
                normalized=normalized,
            )
        return Classification(
            result="UNCLEAR",
            confidence="LOW",
            matched_rule="contradiction",
            normalized=normalized,
        )

    # 7e. no_multi_hit → NO HIGH
    if no_multi_hit:
        return Classification(
            result="NO",
            confidence="HIGH",
            matched_rule=no_multi_rule,
            normalized=normalized,
        )

    # 7f. yes_multi_hit → YES HIGH
    if yes_multi_hit:
        return Classification(
            result="YES",
            confidence="HIGH",
            matched_rule=yes_multi_rule,
            normalized=normalized,
        )

    # 7g. no_domain_hit → NO HIGH
    if no_domain_hit:
        return Classification(
            result="NO",
            confidence="HIGH",
            matched_rule=no_domain_rule,
            normalized=normalized,
        )

    # 7h. yes_domain_hit → YES HIGH
    if yes_domain_hit:
        return Classification(
            result="YES",
            confidence="HIGH",
            matched_rule=yes_domain_rule,
            normalized=normalized,
        )

    # 7i. Q2_AMBIGUOUS hit (question==Q2 only, no explicit NO domain) → YES LOW
    if q2_ambiguous_hit and question == "Q2":
        return Classification(
            result="YES",
            confidence="LOW",
            matched_rule=q2_ambiguous_rule,
            normalized=normalized,
        )

    # 7j. no_primary_hit → NO HIGH
    if no_primary_hit:
        return Classification(
            result="NO",
            confidence="HIGH",
            matched_rule=no_primary_rule,
            normalized=normalized,
        )

    # 7k. yes_primary_hit → YES HIGH
    if yes_primary_hit:
        return Classification(
            result="YES",
            confidence="HIGH",
            matched_rule=yes_primary_rule,
            normalized=normalized,
        )

    # 7l. default → UNCLEAR LOW "no_match"
    # Layer 8: Leading signal tiebreaker for no_match
    leading = _leading_signal(normalized)
    if leading == "YES":
        return Classification(
            result="YES",
            confidence="HIGH",
            matched_rule="leading_signal_yes",
            normalized=normalized,
        )
    if leading == "NO":
        return Classification(
            result="NO",
            confidence="HIGH",
            matched_rule="leading_signal_no",
            normalized=normalized,
        )

    return Classification(
        result="UNCLEAR",
        confidence="LOW",
        matched_rule="no_match",
        normalized=normalized,
    )
