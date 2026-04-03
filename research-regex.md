# Regex-Based YES/NO Classifier — Research Summary

Research compiled from 4 parallel agents covering: core YES/NO patterns and negation scope,
domain-specific insurance/ownership language and ASR errors, classifier architecture and
failure modes, and tiebreaker/monitoring strategies.

---

## 1. Core YES/NO Patterns & Negation Scope

### 1.1 Decision Pipeline (9 steps, in strict priority order)

```
Normalization → UNCLEAR phrases → NO multi-word → YES multi-word →
Double-negation guard → Full negation scan → Primary affirmative →
Phrase-form affirmative → Primary negative word → Soft signals → Default UNCLEAR
```

**Critical ordering rules:**
- UNCLEAR checks run first — catches "not sure" as a semantic unit before "not" fires negation
- Negation runs before affirmation — prevents downstream affirmative word from overriding
- Multi-word compound phrases (P0) fire before single-word matches (P1)

### 1.2 Normalization (exact step order matters)

```python
import re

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

def normalize(text: str) -> str:
    """
    Step order is critical:
    1. Strip Telnyx channel prefix
    2. Lowercase
    3. Expand contractions (MUST happen before punctuation strip)
    4. Strip punctuation
    5. Collapse whitespace
    6. Remove filler words
    """
    # 1. Strip Telnyx prefix e.g. "Channel 0: ..."
    if text.lower().startswith("channel"):
        text = text.split(": ", 1)[-1]
    # 2. Lowercase
    text = text.lower()
    # 3. Expand contractions — must precede punctuation strip
    for contraction, expansion in CONTRACTIONS.items():
        text = text.replace(contraction, expansion)
    # 4. Strip punctuation
    text = re.sub(r"[^\w\s]", " ", text)
    # 5. Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    # 6. Remove fillers
    text = re.sub(FILLERS, " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()
    return text
```

**The most common implementation error:** stripping apostrophes before expanding contractions
causes `"don't"` → `"dont"` which never matches an expansion, and `"not"` gets silently
dropped → false affirmation.

### 1.3 UNCLEAR Patterns (check FIRST on raw text)

```python
UNCLEAR_PATTERNS = [
    # Hedging / uncertainty
    r"\b(not sure|i am not sure|not certain|i am not certain)\b",
    r"\b(maybe|possibly|probably|i guess|i suppose|sort of|kind of|i think so)\b",
    r"\b(it depends|depends|it is complicated|that is a long story)\b",
    # Clarification requests
    r"\b(what was that|what did you say|could you repeat|say that again|come again|pardon)\b",
    r"\b(i did not hear|i could not hear|i am sorry|excuse me)\b",
    r"\bhello+\b",
    # Deflection
    r"\b(why (do you|are you) (want to know|asking)|what is this (for|about)|who is this)\b",
    r"\b(call back later|now is not a good time|i am (busy|driving))\b",
    # Contradiction signals (use as secondary only)
    r"\b(but|however|although|though|except)\b",
    # Empty / filler-only
    r"^[\s.]*$",
]
UNCLEAR_RE = [re.compile(p, re.IGNORECASE) for p in UNCLEAR_PATTERNS]
```

### 1.4 NO Multi-Word Phrases (check before single-word NO)

```python
NO_MULTI = [
    r"\b(of course not|absolutely not|definitely not|certainly not)\b",
    r"\b(yeah no|no yeah)\b",      # "yeah no" = emphatic no in casual speech
    r"\b(not at all|not really|by no means)\b",
    r"\b(no way|no chance|never)\b",
]
```

### 1.5 YES Multi-Word Phrases (check before single-word YES)

```python
YES_MULTI = [
    r"\b(no problem|no worries)\b",    # "no problem" contains "no" but means YES
    r"\b(of course|sure thing|you bet|you betcha)\b",
    r"\b(uh[\s-]?huh|mm[\s-]?hmm|m[\s-]?hmm|mhm)\b",  # affirmative sounds
]
```

### 1.6 Double-Negation Guard → UNCLEAR

```python
DOUBLE_NEG = re.compile(
    r"\b(not (un|without)|not no|never not|cannot not)\b",
    re.IGNORECASE
)
# If matches → UNCLEAR (don't try to reason about double negatives)
```

### 1.7 Full Negation Scan → NO

Check these BEFORE checking affirmatives:

```python
NEGATION_PATTERNS = [
    r"\b(do not|does not|did not|am not|is not|are not|have not|has not)\b",
    r"\b(do not|does not|did not|am not|is not|are not|have not)\b",
    r"\b(i am not|it is not|that is not|there is not)\b",
    r"\bnot\s+(the\s+)?(owner|insured|covered|mine|registered)\b",
    r"^no\b",
    r"^(no|know)\b",   # "know" is homophone of "no" — see ASR section
]
```

### 1.8 Primary Affirmatives → YES

```python
YES_PATTERNS = [
    r"\b(yes|yeah|yep|yup|yea|ya|sure|correct|absolutely|definitely|affirmative)\b",
    r"\b(uh[\s-]?huh|mm[\s-]?hmm)\b",
    r"\bi (do|did|have|got|carry)\b",
]
```

### 1.9 Primary Negatives → NO

```python
NO_PATTERNS = [
    r"\b(no|nope|nah|na|naw|negative)\b",
    r"\buh[\s-]?uh\b",   # spoken "uh-uh" = no
    r"\b(i do not|i did not|i have not)\b",
]
```

---

## 2. Domain-Specific Patterns

### 2.1 Q1 (Car Insurance) — YES

```python
Q1_YES_PATTERNS = [
    # Coverage vocabulary
    r"\b(insured|coverage|covered|policy|premium|plan)\b",
    # Carrier names
    r"\b(state\s*farm|geico|progressive|allstate|farmers|liberty\s*mutual|"
    r"nationwide|usaa|esurance|travelers|aaa|amica|safeco|bristol\s*west|"
    r"the\s*general|dairyland)\b",
    # Active status
    r"\b(it is (active|current|up to date|valid|good))\b",
    # Coverage type
    r"\b(full(y)?\s+cover(ed|age)|comprehensive|liability and collision)\b",
    # First-person possession
    r"\b(i (have|got|carry|hold) (a )?(car |auto |vehicle )?(insurance|policy|coverage|plan))\b",
    # Agent / renewal
    r"\b(my agent handles it|just renew(ed)?|i renew(ed)?|paid (my )?premium|auto.?renew)\b",
    # On parent/spouse policy
    r"\bi am (on|under) (a|my|the|their|my (parents?|spouse|husband|wife)) policy\b",
]
```

### 2.2 Q1 (Car Insurance) — NO

```python
Q1_NO_PATTERNS = [
    # Direct
    r"\bi (do not|did not|have not) (have|carry|hold|got) (car |auto |vehicle )?(insurance|coverage|a policy)\b",
    r"\bi am not insured\b",
    # Lapse / expiry
    r"\b(let it|my (insurance|policy|coverage)) (lapse[sd]?|expired?|ran out|cancelled?)\b",
    r"\b(it|my (insurance|policy)) (lapsed?|expired?|ran out|is expired|was cancelled)\b",
    r"\b(i (dropped|cancelled|let go of)|they cancelled) (it|my (insurance|policy|coverage))\b",
    # Financial barrier
    r"\bcannot afford\b",
    r"\b(too expensive|could not keep up|behind on (payments|the bill))\b",
    # Intent to obtain (implies not currently covered)
    r"\b(been meaning|need|got to|gotta|have to|have yet) to (get|find|buy|purchase) (it|(car |auto )?insurance)\b",
    r"\b(looking for|shopping (for|around for)|comparing) (quotes?|(car |auto )?insurance)\b",
    r"\bhave not (gotten|got) (around to it|(car |auto )?insurance)\b",
]
```

### 2.3 Q2 (Car Owner) — YES

```python
Q2_YES_PATTERNS = [
    # Direct possession
    r"\b(it is my (car|vehicle|truck|van|suv)|it is mine|i own it)\b",
    # Legal / title
    r"\b(registered in my name|title is in my name|my name is on the title)\b",
    # Purchase
    r"\b(i bought it|i purchased it|i paid for it)\b",
    # Financial responsibility
    r"\b(i make the payments|i finance it|it is paid off|i am paying it off)\b",
    # Sole driver
    r"\b(i am the (primary|main|only|sole) (driver|owner))\b",
    r"\bnobody else drives it\b",
    r"\bi drive it every day\b",
]
```

### 2.4 Q2 (Car Owner) — NO

```python
Q2_NO_PATTERNS = [
    # Third-party ownership
    r"\bit is (my )?(husband|wife|partner|boyfriend|girlfriend)(s)? (car|vehicle)\b",
    r"\bit is (my )?(mom|dad|mother|father|parent)(s)? (car|vehicle)\b",
    r"\b(company|employer|fleet|work) (car|vehicle)\b",
    # Not registered
    r"\b(my name is not on the title|it is not in my name|not registered to me)\b",
    r"\b(title is not in my name|registered to my (wife|husband|partner))\b",
    # Just driver
    r"\bi am just (a driver|borrowing it|using it)\b",
    r"\bi just (borrow|use) it (sometimes|occasionally|when i need to)?\b",
    r"\bi do not own (a car|it|one)\b",
]

# These are ambiguous — "primary driver" ≠ "owner". Treat as NO for qualification.
Q2_AMBIGUOUS_PATTERNS = [
    r"\bi am the primary driver\b",
    r"\b(we share it|we both (drive|use) it|shared (car|vehicle))\b",
    r"\bi (drive|use) it (the )?most(ly)?\b",
]
```

### 2.5 Indirect Signals

| Signal | Q1 meaning | Q2 meaning |
|--------|-----------|-----------|
| `"just renewed it last month"` | YES | — |
| `"I pay $X a month for it"` | YES (premium) | YES (payments) |
| `"I've been with [carrier] for years"` | YES | — |
| `"looking for quotes right now"` | NO (implies uninsured) | — |
| `"that's actually why I'm interested"` | NO | — |
| `"nobody else drives it"` | — | YES |
| `"I just bought it"` | — | YES |
| `"I make the payments on it"` | — | YES |
| `"my name isn't on the title"` | — | NO |
| `"someone else makes the payments"` | — | NO |

---

## 3. ASR Error Patterns (Deepgram Nova-3 on Phone Audio)

### 3.1 Critical: Contraction Deletion — FALSE AFFIRMATION RISK

This is the highest-impact error class. The /n/ phoneme in contractions degrades on 8kHz G.711/PCMU.

| Spoken | Risky ASR output | Consequence |
|--------|-----------------|-------------|
| `"I don't have insurance"` | `"I do have insurance"` | **FALSE YES on Q1** |
| `"I don't own it"` | `"I do own it"` | **FALSE YES on Q2** |
| `"It doesn't have coverage"` | `"It does have coverage"` | **FALSE YES on Q1** |

**Mitigation:** Run negation check BEFORE affirmative check. Negation always wins.

### 3.2 "insurance" Mishearings

```python
INSURANCE_VARIANTS = re.compile(
    r"\b(insuran[ct]e?|insure[sd]?|ensure[sd]?|assurance|in\s+surance|in\s+short)\b",
    re.IGNORECASE,
)
# Normalize all variants to "insurance" before classification
```

### 3.3 YES/NO Homophones and Variants

| Spoken | Common ASR output | Type |
|--------|------------------|------|
| `"yeah"` | `"yea"`, `"ye"`, `"ya"` | YES variant |
| `"yep"` | `"yup"`, `"yap"` | YES variant |
| `"nah"` | `"na"`, `"now"`, `"no"` | NO variant |
| `"nope"` | `"no"`, `"note"` | NO variant |
| `"uh-huh"` | `""` (empty!), `"uh huh"` | YES — often blank |
| `"mm-hmm"` | `""` (empty!), `"mm hmm"` | YES — often blank |
| `"uh-uh"` | `"uh uh"`, `"ah ah"` | NO |
| `"no"` | `"know"` | NO — exact homophone |

**The `"uh-huh"` / `"mm-hmm"` problem:** Deepgram strips filler words by default
(`filler_words=False`). Even with `filler_words=True`, backchannel responses produce empty
transcripts because model confidence is low on short audio. Treat empty transcripts as UNCLEAR.

### 3.4 "no" → "know" Homophone

`"no"` and `"know"` are exact homophones /noʊ/. For single-word responses, the LM may prefer
`"know"`. Include both in every NO pattern:

```python
r"^(no|know)\b",
r"\b(know i do not|know i did not)\b",
```

### 3.5 ASR Normalization Helpers

```python
def expand_asr_variants(text: str) -> str:
    """Normalize known Deepgram misrecognitions before pattern matching."""
    # Insurance variants → canonical
    text = re.sub(
        r"\b(insuran[ct]e?|ensure[sd]?|assurance|in\s+surance|in\s+short)\b",
        "insurance", text, flags=re.IGNORECASE
    )
    # Affirmative sounds → "yes"
    text = re.sub(
        r"\b(uh[\s-]?huh|mm[\s-]?hmm|m[\s-]?hmm|mhm)\b",
        "yes", text, flags=re.IGNORECASE
    )
    # Negative sound → "no"
    text = re.sub(r"\buh[\s-]?uh\b", "no", text, flags=re.IGNORECASE)
    # "know" as standalone no
    text = re.sub(r"^know\b", "no", text, flags=re.IGNORECASE)
    return text
```

### 3.6 Empty Transcript Handling

**Rule: never auto-qualify on an empty or filler-only transcript → always UNCLEAR.**

Causes of empty transcript:
1. Filler-only response (`"uh-huh"`, `"mm-hmm"`) stripped by Deepgram default
2. Silence in the 2-second recording window
3. Below-confidence threshold (too noisy or too short)
4. Clipped speech (2-second `RECORD_DURATION` cuts off slow speakers)

Optional: add `"filler_words": True` to `_safe_record_start()` body to capture `"uh-huh"`
variants, but still treat empty as UNCLEAR.

---

## 4. Classifier Architecture

### 4.1 Function vs Class

**Recommendation: a single module-level `classify(text, question)` function** with internal
helpers. A class adds no value here — there is no state, no shared connection, no
configuration that changes at runtime. Keep it a pure function.

Return a named tuple or dataclass, not a bare string, so logging is easier:

```python
from dataclasses import dataclass

@dataclass
class Classification:
    result: str           # "YES" | "NO" | "UNCLEAR"
    confidence: str       # "HIGH" | "LOW"
    matched_rule: str     # e.g. "Q1_NO_lapse" or "negation_safeguard"
    normalized: str       # for audit logging
```

### 4.2 Question-Aware Classification

Use the `question` parameter to apply question-specific patterns after shared patterns:

```python
def classify(text: str, question: str) -> Classification:
    """
    Args:
        text: raw Deepgram transcript
        question: "Q1" or "Q2"
    """
    ...
    # After shared patterns, apply question-specific ones
    if question == "Q1":
        yes_patterns = SHARED_YES + Q1_YES_PATTERNS
        no_patterns  = SHARED_NO  + Q1_NO_PATTERNS
    elif question == "Q2":
        yes_patterns = SHARED_YES + Q2_YES_PATTERNS
        no_patterns  = SHARED_NO  + Q2_NO_PATTERNS + Q2_AMBIGUOUS_PATTERNS
    ...
```

### 4.3 Priority / Conflict Resolution

When multiple rules fire (e.g., "no I have insurance" matches both YES and NO):

**Rule: negation always wins over affirmation.**

```python
has_negation = any(p.search(normalized) for p in NEGATION_PATTERNS)
has_yes      = any(p.search(normalized) for p in yes_patterns)
has_no       = any(p.search(normalized) for p in no_patterns)

if has_negation and has_yes:
    return Classification("NO", "HIGH", "negation_override", normalized)
if has_yes and has_no:
    return Classification("UNCLEAR", "LOW", "contradiction", normalized)
```

Rationale: the contraction-deletion ASR error produces phantom affirmatives — negation-wins
is the safer default for a system that should not qualify false leads.

### 4.4 Complete Classifier Pipeline

```python
def classify(text: str, question: str = "Q1") -> Classification:
    # Layer 0: null guard
    if not text or not text.strip():
        return Classification("UNCLEAR", "LOW", "empty_transcript", "")

    # Layer 1: UNCLEAR on raw text (before normalization strips context)
    raw_lower = text.lower()
    for i, p in enumerate(UNCLEAR_RE):
        if p.search(raw_lower):
            return Classification("UNCLEAR", "LOW", f"unclear_{i}", raw_lower)

    # Layer 2: normalize + ASR fix
    normalized = normalize(expand_asr_variants(text))

    # Layer 3: double-negation guard → UNCLEAR
    if DOUBLE_NEG.search(normalized):
        return Classification("UNCLEAR", "LOW", "double_negation", normalized)

    # Layer 4: negation safeguard
    negation_hit = next((i for i, p in enumerate(NEGATION_RE) if p.search(normalized)), None)

    # Layer 5: NO multi-word phrases
    no_multi_hit = next((i for i, p in enumerate(NO_MULTI_RE) if p.search(normalized)), None)

    # Layer 6: YES multi-word phrases
    yes_multi_hit = next((i for i, p in enumerate(YES_MULTI_RE) if p.search(normalized)), None)

    # Layer 7: domain-specific patterns
    q_yes = Q1_YES_RE if question == "Q1" else Q2_YES_RE
    q_no  = Q1_NO_RE  if question == "Q1" else Q2_NO_RE + Q2_AMBIGUOUS_RE
    yes_domain_hit = next((i for i, p in enumerate(q_yes) if p.search(normalized)), None)
    no_domain_hit  = next((i for i, p in enumerate(q_no)  if p.search(normalized)), None)

    # Layer 8: single-word primary patterns
    yes_primary_hit = next((i for i, p in enumerate(YES_PRIMARY_RE) if p.search(normalized)), None)
    no_primary_hit  = next((i for i, p in enumerate(NO_PRIMARY_RE)  if p.search(normalized)), None)

    # Resolution
    has_yes = (yes_multi_hit is not None or yes_domain_hit is not None or yes_primary_hit is not None)
    has_no  = (no_multi_hit  is not None or no_domain_hit  is not None or no_primary_hit  is not None)

    if negation_hit is not None and has_yes:
        return Classification("NO", "HIGH", f"negation_override_{negation_hit}", normalized)
    if has_no and has_yes:
        return Classification("UNCLEAR", "LOW", "contradiction", normalized)
    if no_multi_hit is not None:
        return Classification("NO", "HIGH", f"no_multi_{no_multi_hit}", normalized)
    if yes_multi_hit is not None:
        return Classification("YES", "HIGH", f"yes_multi_{yes_multi_hit}", normalized)
    if no_domain_hit is not None:
        return Classification("NO", "HIGH", f"no_domain_{no_domain_hit}", normalized)
    if yes_domain_hit is not None:
        return Classification("YES", "HIGH", f"yes_domain_{yes_domain_hit}", normalized)
    if no_primary_hit is not None:
        return Classification("NO", "HIGH", f"no_primary_{no_primary_hit}", normalized)
    if yes_primary_hit is not None:
        return Classification("YES", "HIGH", f"yes_primary_{yes_primary_hit}", normalized)

    return Classification("UNCLEAR", "LOW", "no_match", normalized)
```

---

## 5. Failure Modes & Mitigations

| # | Failure Mode | Root Cause | Mitigation |
|---|-------------|-----------|-----------|
| 1 | `"not sure"` → YES | Negation check fires on `"not"`, then `"sure"` fires as YES | UNCLEAR check runs FIRST before normalization |
| 2 | `"I don't have it"` → YES | Apostrophe stripped before contraction expand, `"not"` lost | Expand contractions BEFORE stripping punctuation |
| 3 | `"no problem"` → NO | `"no"` in phrase matched by NO pattern | YES multi-word (`"no problem"`) checked before single-word `"no"` |
| 4 | `"I have something but it lapsed"` → YES | First clause hits YES, second clause ignored | Multi-clause: final clause or domain-keyword clause wins |
| 5 | `"I don't have insurance"` ASR → `"I do have insurance"` | Contraction deletion in G.711 | Negation safeguard wins over affirmative |
| 6 | `"uh-huh"` → empty → UNCLEAR | Deepgram strips filler by default | Treat empty as UNCLEAR; optionally add `filler_words=True` |
| 7 | `"know"` single-word → miss | "no" → "know" homophone | Add `"know"` to all standalone NO patterns |
| 8 | `"not really sure if I'm covered"` → YES | `"sure"` and `"covered"` both hit YES | UNCLEAR check for `"not sure"` runs on raw before normalization |
| 9 | Double negative → YES | `"not uncovered"` negates correctly to covered | Double-negation guard → UNCLEAR (don't reason about it) |
| 10 | `"I'm the primary driver"` → YES on Q2 | Q2 is about ownership, not driving | Q2 AMBIGUOUS list covers "primary driver" → treat as NO |

---

## 6. Multi-Sentence Answer Strategy

For answers longer than ~6 words:

1. **Final clarification wins over opener** — strip leading fillers before matching
2. **Last explicit YES/NO wins** — people often self-correct mid-sentence
3. **Domain keyword clause wins over vague opener** — if one clause has `"lapsed"` and another has `"yeah"`, `"lapsed"` wins
4. **Explicit negation overrides vague affirmative** — `"I have something but it might have expired"` → UNCLEAR
5. **Contradictions → UNCLEAR** — never force-classify contradictory input

---

## 7. Decision Matrix (Post-Classification)

| Q1 Result | Q2 Result | Action |
|-----------|-----------|--------|
| NO | YES | **Transfer** (qualified lead: no insurance, owns car) |
| YES | any | Discard (already insured) |
| NO | NO | Discard (doesn't own car) |
| UNCLEAR | any | Review queue |
| any | UNCLEAR | Review queue |
| LOW confidence | any | Review queue |

---

## 8. Test Cases

### YES (clear)
| Input | Expected | Notes |
|-------|----------|-------|
| `"yeah I'm covered"` | YES | Direct + domain |
| `"I have full coverage with State Farm"` | YES | Carrier name |
| `"just renewed it last month"` | YES | Indirect affirmative |
| `"it's my car, I'm the only one who drives it"` | YES | Ownership Q2 |
| `"uh-huh"` | UNCLEAR | Empty after Deepgram strip |
| `"yep"` | YES | Short affirmative |
| `"of course"` | YES | Multi-word YES phrase |
| `"I carry a liability policy"` | YES | Coverage type mention |

### NO (clear)
| Input | Expected | Notes |
|-------|----------|-------|
| `"no I let it lapse"` | NO | Lapse pattern |
| `"can't afford it right now"` | NO | Financial barrier |
| `"it's my husband's car"` | NO | Third-party Q2 |
| `"been meaning to get insurance"` | NO | Intent = not current |
| `"nope"` | NO | Short negative |
| `"I don't have insurance"` | NO | Direct negative |
| `"it expired last year"` | NO | Expiry pattern |
| `"I just borrow it"` | NO | Just driver Q2 |
| `"know"` (spoken "no") | NO | Homophone ASR error |

### UNCLEAR
| Input | Expected | Notes |
|-------|----------|-------|
| `"I think so but I'm not sure"` | UNCLEAR | Hedging |
| `"could you repeat the question"` | UNCLEAR | Clarity request |
| `"it's complicated"` | UNCLEAR | Deflection |
| `""` (empty) | UNCLEAR | Silent / filler-only |
| `"I have something but it might have expired"` | UNCLEAR | Contradiction |
| `"why do you need to know?"` | UNCLEAR | Deflection |
| `"I don't have insurance"` ASR as `"I do have insurance"` | NO | Negation override saves it |

---

## 9. Leading-Window Tiebreaker

For conflict resolution when both YES and NO rules fire, check the **first 3 tokens** before
running full-text logic. Phone callers state their answer first and elaborate second.

```python
def _leading_signal(normalized: str) -> str | None:
    leading = " ".join(normalized.split()[:3])
    if re.search(r"^(yes|yeah|yep|absolutely|definitely|correct|sure)", leading):
        return "YES"
    if re.search(r"^(no|nope|nah|not really|unfortunately)", leading):
        return "NO"
    return None
```

If the leading window fires → use it. Full-text rules only apply when the first 3 words are
ambiguous.

**Temporal negation override:** past-tense YES that resolves to current NO.

```python
TEMPORAL_NEG = re.compile(
    r"\b(anymore|no longer|not anymore|expired|lapsed|cancelled|dropped|stopped|used to)\b",
    re.IGNORECASE
)
# If TEMPORAL_NEG fires after a YES match → override to NO
# e.g. "I had insurance but it lapsed" → NO
```

**Hypothetical guard:** hypothetical context should suppress YES/NO and return UNCLEAR.

```python
HYPOTHETICAL_GUARD = re.compile(
    r"\b(if i (had|have|were|was)|what if|suppose|hypothetically|would have)\b",
    re.IGNORECASE
)
# "If I had insurance I'd be covered" → UNCLEAR, not YES
```

**Double-negative → YES (explicit rule required):**

`"I'm not uninsured"` = YES. Simple negation detection cannot handle this; it needs a
dedicated rule that detects `not + un-` prefix on a negative root word.

```python
DOUBLE_NEG_TO_YES = re.compile(
    r"\bnot\s+un(insured|covered|registered|owned)\b",
    re.IGNORECASE
)
# If matches → YES (not the general double-negation → UNCLEAR rule)
```

**"I don't know" ≠ "no":**

The phrase `"I don't know"` is uncertainty, not a denial. Guard against the `"know"`
homophone being misclassified:

```python
DONT_KNOW_GUARD = re.compile(r"\b(do not|don't|i don't|i do not)\s+know\b", re.IGNORECASE)
# If matches → UNCLEAR before "know" is treated as standalone "no"
```

---

## 10. Logging & Monitoring

Log as structured JSON per classification:

```json
{
  "timestamp": "2026-04-03T14:23:01.412Z",
  "call_id": "CAxxxx",
  "question": "Q1",
  "original_transcript": "no i don't have any right now",
  "normalized_transcript": "no i do not have any right now",
  "result": "NO",
  "confidence": "HIGH",
  "matched_rule": "hard_no:leading_negation",
  "rule_matches": {"yes": [], "no": ["leading_negation", "explicit_negation_verb"]},
  "flags": [],
  "processing_ms": 1.2
}
```

**Monitoring metrics (track daily):**

```
unclear_rate       = count(UNCLEAR) / total_calls
contradiction_rate = count(flags contains "contradiction") / total_calls
deflection_rate    = count(flags contains "deflection") / total_calls
```

Alert thresholds:
- `unclear_rate > 15%` → pattern coverage regression; review recent UNCLEAR logs
- `yes_rate` or `no_rate` shifts > 5% week-over-week with no script change → ASR model drift
- `contradiction_rate > 5%` → callers are hedging or script changed

**Acceptable UNCLEAR rate:** 10–25%. Above 25% means patterns do not match actual caller
population — update patterns with real call data.

**Human review escalation:**

| Condition | Flag |
|-----------|------|
| `result == UNCLEAR` AND high-value call | `human_review` |
| `matched_rule == "contradiction"` | `human_review` |
| transcript > 80 tokens | `long_transcript` |
| `matched_rule == "deflection"` | `deflection` |
| `confidence == LOW` AND action is irreversible | `human_review` |

**Monthly pattern audit:** sample 100 UNCLEAR results, manually label them. Every clearly
labelable UNCLEAR is a missing pattern — add it. This is the ground-truth feedback loop.

---

## 11. Implementation Notes

1. Add `filler_words: True` to `_safe_record_start()` in `main.py` to improve `"uh-huh"`
   capture, but still treat empty transcripts as UNCLEAR.

2. The `RECORD_DURATION = 2` seconds is tight. Slow speakers may be clipped → empty transcript
   → UNCLEAR. Consider 3–4 seconds if UNCLEAR rate is high in production.

3. Store classification results alongside transcripts in `_call_results[ccid]` for the
   decision matrix lookup at call end.

4. The classifier should live in a separate module `src/ai_call_agent/classifier.py` to keep
   `main.py` focused on webhook routing.
