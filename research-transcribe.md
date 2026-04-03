# Research: Domain-Specific YES/NO Classification Patterns & Deepgram Nova-3 ASR Errors

**Purpose**: Reference material for building a regex-based transcript classifier that
labels answers to Q1 ("Do you have car insurance?") and Q2 ("Are you the main owner of
the car?") from Telnyx/Deepgram Nova-3 phone call transcripts.

---

## 1. Q1 — Insurance: YES Patterns

### Semantics
The caller confirms active coverage exists. This includes direct affirmatives, carrier
mentions, policy vocabulary, and recency signals.

### Trigger categories

| Category | Example utterances |
|---|---|
| Direct affirmative | "yes", "yeah", "yep", "uh-huh", "mm-hmm" |
| Coverage vocabulary | "insured", "covered", "coverage", "policy", "plan" |
| Carrier names | geico, state farm, progressive, allstate, farmers, liberty mutual, nationwide, usaa, esurance, travelers, aaa, amica, safeco |
| Agent / renewal signals | "my agent handles it", "just renewed", "i renewed", "just paid my premium" |
| Completeness signals | "fully covered", "full coverage", "comprehensive", "liability and collision" |
| First-person possession | "i have insurance", "i have a policy", "i'm insured", "i have coverage" |

### Python regex patterns

```python
import re

Q1_YES_PATTERNS = [
    # Direct affirmatives (short single-word responses)
    r"\b(yes|yeah|yep|yup|sure|absolutely|definitely|correct|affirmative)\b",

    # Coverage / policy vocabulary
    r"\b(insured|coverage|covered|policy|plan|premium)\b",

    # Carrier name mentions (exact match on common carriers)
    r"\b(geico|state\s+farm|progressive|allstate|farmers|liberty\s+mutual|"
    r"nationwide|usaa|esurance|travelers|aaa|amica|safeco|bristol\s+west|"
    r"21st\s+century|the\s+general|dairyland)\b",

    # Agent / renewal signals
    r"\b(my\s+agent|just\s+renew(ed)?|i\s+renew(ed)?|paid\s+(my\s+)?premium|"
    r"auto-?renew)\b",

    # Completeness / extent signals
    r"\b(full(y)?\s+cover(ed|age)|comprehensive|liability\s+and\s+collision|"
    r"collision\s+and\s+liability)\b",

    # First-person possession of insurance
    r"\b(i\s+(have|got|carry|hold)\s+(a\s+)?(car\s+|auto\s+|vehicle\s+)?"
    r"(insurance|policy|coverage|plan))\b",

    # "it's active", "it's current", "it's up to date"
    r"\b(it['\u2019]?s\s+(active|current|up\s+to\s+date|valid|good))\b",
]

def matches_q1_yes(text: str) -> bool:
    text = text.lower()
    return any(re.search(p, text) for p in Q1_YES_PATTERNS)
```

---

## 2. Q1 — Insurance: NO Patterns

### Semantics
The caller confirms no active policy. This includes lapses, expiry, inability to afford,
intent to get coverage, and explicit negations.

### Trigger categories

| Category | Example utterances |
|---|---|
| Policy lapse / expiry | "let it lapse", "it lapsed", "it expired", "it ran out" |
| Inability / financial | "can't afford it", "couldn't afford", "too expensive" |
| Intent to get (none yet) | "need to get one", "looking for coverage", "trying to get insurance", "shopping around" |
| Explicit uninsured | "uninsured", "no policy", "no coverage", "no insurance", "don't have insurance" |
| Direct negative | "no", "nope", "nah", "not really", "i don't", "i do not" |

### Python regex patterns

```python
Q1_NO_PATTERNS = [
    # Direct negatives (short single-word responses)
    r"^(no|nope|nah|nah+|not\s+really|i\s+don['\u2019]?t|i\s+do\s+not)\b",

    # Policy lapse / expiry
    r"\b(let\s+it\s+lapse|it\s+lapsed|lapse(d)?|it\s+expir(ed)?|"
    r"expir(ed|ation)|ran\s+out|it\s+ran\s+out|cancelled|was\s+cancelled|"
    r"got\s+cancelled|dropped\s+(my|the)\s+(policy|coverage|insurance))\b",

    # Inability / financial
    r"\b(can['\u2019]?t\s+afford|couldn['\u2019]?t\s+afford|"
    r"too\s+expensive|can['\u2019]?t\s+pay|stopped\s+paying)\b",

    # Intent to obtain (implies currently none)
    r"\b(need\s+to\s+get(\s+one)?|looking\s+for\s+(coverage|insurance|a\s+policy)|"
    r"trying\s+to\s+(get|find)\s+(insurance|coverage)|shopping\s+(around|for)|"
    r"in\s+the\s+market\s+for)\b",

    # Explicit uninsured vocabulary
    r"\b(uninsured|no\s+(policy|coverage|insurance)|without\s+insurance|"
    r"no\s+car\s+insurance)\b",

    # Negation + insurance noun
    r"\b(don['\u2019]?t|do\s+not|doesn['\u2019]?t|does\s+not|"
    r"haven['\u2019]?t|have\s+not|didn['\u2019]?t|did\s+not)\s+"
    r"(have|have\s+a|carry|hold|own)\s+(any\s+)?(car\s+|auto\s+|vehicle\s+)?"
    r"(insurance|policy|coverage)\b",
]

def matches_q1_no(text: str) -> bool:
    text = text.lower()
    return any(re.search(p, text) for p in Q1_NO_PATTERNS)
```

---

## 3. Q2 — Ownership: YES Patterns

### Semantics
The caller is the legal or primary registered owner. This includes title, purchase,
registration, and payment responsibility signals.

### Trigger categories

| Category | Example utterances |
|---|---|
| Direct possession | "my car", "my vehicle", "it's mine", "i own it" |
| Legal / registration | "registered in my name", "title is in my name", "it's in my name" |
| Purchase history | "i bought it", "i purchased it", "i paid for it" |
| Financial responsibility | "i make the payments", "i pay for it", "it's paid off", "i financed it" |
| Direct affirmative | "yes", "yeah", "yep" |

### Python regex patterns

```python
Q2_YES_PATTERNS = [
    # Direct affirmatives
    r"\b(yes|yeah|yep|yup|sure|absolutely|correct|affirmative)\b",

    # Direct ownership claim
    r"\b(i\s+own\s+it|it['\u2019]?s\s+mine|my\s+(car|vehicle|truck|suv|ride))\b",

    # Legal / title / registration
    r"\b(register(ed)?\s+in\s+my\s+name|title\s+(is\s+)?in\s+my\s+name|"
    r"it['\u2019]?s\s+in\s+my\s+name|my\s+name\s+(is\s+)?on\s+(the\s+)?"
    r"(title|registration|registration))\b",

    # Purchase signals
    r"\b(i\s+(bought|purchased|got|picked\s+up)\s+it|i\s+bought\s+the\s+car|"
    r"i\s+paid\s+(for\s+)?it)\b",

    # Financial / payment responsibility
    r"\b(i\s+make\s+the\s+payments|i\s+pay\s+for\s+it|i\s+finance(d)?\s+it|"
    r"it['\u2019]?s\s+paid\s+off|i['\u2019]?m\s+paying\s+(it\s+)?off)\b",
]

def matches_q2_yes(text: str) -> bool:
    text = text.lower()
    return any(re.search(p, text) for p in Q2_YES_PATTERNS)
```

---

## 4. Q2 — Ownership: NO Patterns

### Semantics
Someone else is the registered owner: spouse, parent, employer, or leasing company.

### Trigger categories

| Category | Example utterances |
|---|---|
| Employer / fleet | "company car", "fleet vehicle", "work car", "employer owns it" |
| Lease | "it's leased", "i lease it", "lease vehicle" |
| Spouse / partner | "my wife's car", "my husband's car", "my spouse's", "my partner's" |
| Parent / family | "my parents'", "my mom's car", "my dad's", "my parents own it" |
| Not registered | "not in my name", "not my name on it", "someone else's name" |
| Direct negative | "no", "nope", "not really", "i'm not", "i'm just the driver" |

### Python regex patterns

```python
Q2_NO_PATTERNS = [
    # Direct negatives
    r"^(no|nope|nah|not\s+really)\b",

    # Employer / fleet
    r"\b(company\s+car|fleet\s+(vehicle|car|truck)|work\s+(car|vehicle|truck)|"
    r"my\s+(company|employer|work)\s+(car|vehicle|owns|gave|provides))\b",

    # Lease
    r"\b(it['\u2019]?s\s+leased|i\s+lease\s+it|lease\s+(vehicle|car)|"
    r"leasing\s+it|leased\s+vehicle)\b",

    # Spouse / partner
    r"\b(my\s+(wife['\u2019]?s|husband['\u2019]?s|spouse['\u2019]?s|"
    r"partner['\u2019]?s|girlfriend['\u2019]?s|boyfriend['\u2019]?s)\s+"
    r"(car|vehicle|truck))\b",

    # Parent / family member
    r"\b(my\s+(mom['\u2019]?s|dad['\u2019]?s|mother['\u2019]?s|father['\u2019]?s|"
    r"parent['\u2019]?s|parents['\u2019]?)\s+(car|vehicle|truck)|"
    r"my\s+parents\s+own|belongs\s+to\s+my)\b",

    # Not registered in my name
    r"\b(not\s+in\s+my\s+name|not\s+my\s+name|someone\s+else['\u2019]?s\s+name|"
    r"registered\s+(to|under)\s+(someone|my\s+(wife|husband|mom|dad|parent))|"
    r"title\s+is(n['\u2019]?t)?\s+(not\s+)?in\s+my\s+name)\b",

    # Just the driver
    r"\b(i['\u2019]?m\s+just\s+the\s+driver|only\s+(drive|driving)\s+it|"
    r"i\s+just\s+drive\s+it)\b",

    # Negation of ownership
    r"\b(don['\u2019]?t|do\s+not|doesn['\u2019]?t|does\s+not)\s+"
    r"(own\s+it|own\s+the\s+car|own\s+the\s+vehicle)\b",
]

def matches_q2_no(text: str) -> bool:
    text = text.lower()
    return any(re.search(p, text) for p in Q2_NO_PATTERNS)
```

---

## 5. Q2 — Ambiguous: Primary Driver != Owner

### Semantics
The caller drives the car most but does NOT claim legal ownership. These responses should
NOT be classified as YES to Q2. They must be flagged as AMBIGUOUS and treated as NO for
qualification purposes (the registered owner must be on the policy, not just the driver).

### Trigger utterances
- "i'm the primary driver"
- "i drive it most" / "i drive it the most"
- "we share it" / "we both drive it"
- "i use it the most" / "i drive it every day"
- "it's mostly my car" (implies shared)

### Python regex patterns

```python
Q2_AMBIGUOUS_PATTERNS = [
    # Primary driver claims
    r"\b(i['\u2019]?m\s+the\s+primary\s+driver|primary\s+driver)\b",

    # Most/mainly driver
    r"\b(i\s+drive\s+it\s+(the\s+)?most(ly)?|i\s+use\s+it\s+(the\s+)?most(ly)?|"
    r"mostly\s+my\s+car|i\s+drive\s+it\s+(every\s+day|daily|all\s+the\s+time))\b",

    # Shared vehicle
    r"\b(we\s+share\s+it|we\s+both\s+(drive|use)\s+it|shared\s+car|"
    r"shared\s+vehicle|both\s+of\s+us\s+(drive|use))\b",
]

def matches_q2_ambiguous(text: str) -> bool:
    text = text.lower()
    return any(re.search(p, text) for p in Q2_AMBIGUOUS_PATTERNS)
```

**Classification rule**: If Q2 transcript matches AMBIGUOUS but NOT YES, return
`"ambiguous"` — do NOT qualify as YES. Treat as NO for lead scoring.

---

## 6. Deepgram Nova-3 ASR Errors on Phone Calls

### 6a. "insurance" — common mishearings

Phone audio (8 kHz PCMU/G.711 typically from PSTN, MP3 via Telnyx) compresses high
frequencies. The word "insurance" /ɪnˈʃʊərəns/ shares acoustics with several other words.

| Spoken | Likely ASR output | Why |
|---|---|---|
| "insurance" | "ensure" | Unstressed first syllable dropped |
| "insurance" | "assurance" | Near-homophone, different vowels |
| "insurance" | "in short" | Phoneme split on the /ʃ/ |
| "in-surance" (stressed) | "inurance" | Word boundary error |
| "car insurance" | "car in short" or "car and shorts" | 8 kHz compression artifact |

**Regex defense**: Match the broader semantic field, not just the exact word:

```python
INSURANCE_VARIANTS = re.compile(
    r"\b(insuran[ct]e?|insure[sd]?|ensure[sd]?|assurance|in\s+surance|"
    r"in\s+short)\b",
    re.IGNORECASE,
)
```

### 6b. "yes" / "yeah" — common substitutions

Short high-confidence affirmatives are generally transcribed well by Nova-3, but
telephone noise, early clipping, or caller mumbling can produce these substitutions:

| Spoken | ASR output | Notes |
|---|---|---|
| "yeah" | "yea" | Spelling variant, semantically same |
| "yeah" | "yep" | Acceptable variant |
| "uh-huh" | "" (empty) | See section 7 — filler word stripped |
| "uh-huh" | "uh huh" | If filler_words=true is enabled |
| "mm-hmm" | "" (empty) | See section 7 |
| "yes sir" | "yes sir" / "yes" | Usually fine |
| "absolutely" | "absolutely" | Usually fine |

**Regex defense**: Catch all common affirmative spellings:

```python
YES_VARIANTS = re.compile(
    r"\b(yes|yeah|yea|yep|yup|sure|right|correct|"
    r"absolutely|definitely|certainly|of\s+course|"
    r"uh[\s\-]huh|mm[\s\-]hmm)\b",
    re.IGNORECASE,
)
```

### 6c. "don't" / "doesn't" — CRITICAL: contraction deletion

**This is the most dangerous ASR error category for this use case.**

Neural ASR systems (including Nova-3) occasionally drop the `n't` clitic when:
- The caller speaks quickly or at low volume
- Phone audio compression eats the /n/ in "don't" (the alveolar nasal sits in a
  frequency range compressed by PCMU/G.711)
- The language model context assigns high probability to an affirmative answer

**Documented risk**: Research in clinical ASR explicitly classifies negation deletion as
"clinically impactful" — the same error class applies here. "I don't have insurance"
→ "I do have insurance" completely inverts the meaning.

| Spoken | Risky ASR output | Impact |
|---|---|---|
| "I don't have insurance" | "I do have insurance" | FALSE YES on Q1 |
| "I don't own it" | "I do own it" | FALSE YES on Q2 |
| "It doesn't have coverage" | "It does have coverage" | FALSE YES on Q1 |
| "I'm not the owner" | "I'm the owner" | FALSE YES on Q2 |

**Regex defense — explicit negation check BEFORE affirmative check:**

```python
# Run these FIRST; if any match, override to NO regardless of affirmative hits
NEGATION_SAFEGUARDS = [
    # Contraction form (what ASR should produce)
    r"\b(don['\u2019]?t|doesn['\u2019]?t|didn['\u2019]?t|"
    r"won['\u2019]?t|can['\u2019]?t|haven['\u2019]?t|isn['\u2019]?t|"
    r"aren['\u2019]?t|wasn['\u2019]?t|weren['\u2019]?t)\b",

    # Expanded negation (what ASR may produce after contraction deletion)
    # Watch: "do not", "does not", "did not", "am not", "is not", "are not"
    r"\b(do\s+not|does\s+not|did\s+not|am\s+not|is\s+not|are\s+not|"
    r"was\s+not|were\s+not|have\s+not|has\s+not)\b",

    # "no" as standalone first word (direct negative answer)
    r"^no\b",

    # "not" immediately before ownership/insurance noun
    r"\bnot\s+(the\s+)?(owner|insured|covered|mine|my\s+car|registered)\b",
]
```

**Recommended classifier logic:**

```python
def classify_q1(transcript: str) -> str:
    """Returns 'yes', 'no', or 'unclear'."""
    t = transcript.strip().lower()
    if not t:
        return "unclear"  # empty transcript — see section 7

    has_negation = any(re.search(p, t) for p in NEGATION_SAFEGUARDS)
    has_yes = matches_q1_yes(t)
    has_no  = matches_q1_no(t)

    if has_negation and has_yes:
        # "I don't have insurance" — negation wins
        return "no"
    if has_no:
        return "no"
    if has_yes:
        return "yes"
    return "unclear"
```

### 6d. "no" → "know" homophone confusion

The word "no" and "know" are exact homophones /noʊ/. ASR language models use context
to disambiguate, but a short single-word response with no surrounding context gives the
model little signal.

| Spoken | ASR output | Context problem |
|---|---|---|
| "No." (alone) | "know" | LM prefers "know" after a question |
| "No I don't" | "know I don't" | /noʊ/ before pronoun resolved as "know" |
| "No coverage" | "no coverage" | Usually correct (noun context helps) |

**Regex defense**: Match both spellings in NO detectors:

```python
# Add to Q1_NO_PATTERNS and Q2_NO_PATTERNS:
r"^(no|know)\b",                         # standalone "no" (either spelling)
r"\b(know\s+i\s+don['\u2019]?t|know\s+i\s+do\s+not)\b",  # "know I don't"
```

**Note on "new"**: "new" /njuː/ is phonetically distinct from "no" on good audio.
However, on highly compressed PSTN audio, mumbled "no" can theoretically produce "new".
This is a low-probability error; flag only if you see it in production logs.

---

## 7. Filler Words: Critical Warnings

### What Deepgram strips by default

With `filler_words` unset (default = false), Deepgram strips **"uh"** and **"um"** from
the transcript. The Telnyx `record_start` call in this codebase does NOT pass
`filler_words=true`, so the default applies.

**Critical gap for this use case:**

| Spoken by caller | What Deepgram returns |
|---|---|
| "uh-huh" (affirmative) | `""` (empty string) OR "uh huh" (inconsistent) |
| "mm-hmm" (affirmative) | `""` (empty string) |
| "uh" (hesitation only) | `""` (stripped) |
| "yeah" | `"yeah"` (this is a word, not a filler — generally preserved) |
| "yep" | `"yep"` (preserved) |

**Key finding from Deepgram GitHub discussions (#1042, #1224)**: Even with
`filler_words=true`, backchannel affirmatives like "uh-huh" and "mm-hmm" are
inconsistently transcribed. Users report that "uh" is captured but "um", "mm-hmm",
and "uh-huh" are missed. This is model-confidence dependent.

### What an empty transcript means

An empty `transcription_text` from `call.recording.transcription.saved` indicates
one of:
1. **Filler-only response**: Caller said only "uh-huh", "mm-hmm", or "uh" — all
   stripped. This is likely a YES (backchannel affirmative).
2. **Silence**: Caller said nothing during the recording window (2 seconds in current
   code). Could be hesitation, line issue, or they were cut off.
3. **Below-confidence threshold**: Audio was too noisy or speech too short for Nova-3
   to produce a final word.
4. **Too short**: 2-second `RECORD_DURATION` may clip a slow speaker's response.

### Recommended handling of empty transcripts

```python
def classify_empty_transcript(question: str) -> str:
    """
    An empty transcript after a YES/NO question is most likely a filler affirmative.
    Treat as 'unclear' (not 'yes') and trigger a follow-up or flag for human review.
    Do NOT auto-qualify as YES on an empty transcript.
    """
    return "unclear"
```

**Recommendation**: If you need reliable "uh-huh"/"mm-hmm" capture, add
`"filler_words": True` to the `record_start` body in `main.py`. Even then, treat
a captured "uh-huh" as YES only if no negation context surrounds it.

### "yeah" vs. filler words — important distinction

"Yeah" is a regular English word, not a filler word. Deepgram preserves it regardless
of the `filler_words` setting. This means a caller who says "yeah" will produce a
non-empty transcript. A caller who says only "uh-huh" likely will not (without
`filler_words=true`).

---

## 8. Regex Application Order — Recommended Classifier Priority

For both Q1 and Q2, apply checks in this order to avoid false positives from negation
deletion:

```
1. Empty transcript check  → "unclear"
2. Negation safeguards     → if ANY match, lean toward "no" (override affirmatives)
3. NO pattern check        → "no"
4. Ambiguous check (Q2)    → "ambiguous"
5. YES pattern check       → "yes"
6. No match                → "unclear"
```

This ordering ensures that a contraction-deleted negation ("I do have" from "I don't
have") is caught by the negation safeguard context (presence of "lapse", "expired",
"uninsured", etc.) rather than blindly matching the affirmative "have".

---

## 9. Quick Reference: Pattern Summary

| Pattern set | Key signals |
|---|---|
| Q1 YES | insured, coverage, policy, carrier name, just renewed, fully covered |
| Q1 NO | lapsed, expired, can't afford, need to get one, uninsured, no policy |
| Q2 YES | i own it, my car, registered in my name, title in my name, i bought it, i make payments |
| Q2 NO | company car, leased, wife's/husband's/parents' car, not in my name, just the driver |
| Q2 AMBIGUOUS | primary driver, drive it most, we share it |
| ASR: insurance | also match "ensure", "assurance", "in short" |
| ASR: yes | also match "yea", "yep", "uh-huh" (if filler_words=true) |
| ASR: negation | check "do not" as well as "don't"; negation always wins over affirmative |
| ASR: no | also match "know" as standalone |
| Empty transcript | treat as "unclear", NOT as YES |

---

## Sources

- [Filler Words | Deepgram Docs](https://developers.deepgram.com/docs/filler-words)
- [Introducing Verbatim Transcription With Deepgram Filler Words](https://deepgram.com/learn/introducing-verbatim-transcription-with-filler-words)
- [Able to Transcribe only some of the filler words · deepgram Discussion #1042](https://github.com/orgs/deepgram/discussions/1042)
- [Unable to transcribe filler words · deepgram Discussion #1224](https://github.com/orgs/deepgram/discussions/1224)
- [Introducing Nova-3: Setting a New Standard for AI-Driven Speech-to-Text](https://deepgram.com/learn/introducing-nova-3-speech-to-text-api)
- [Model Comparison: When to Use Nova-2 vs Nova-3](https://deepgram.com/learn/model-comparison-when-to-use-nova-2-vs-nova-3-for-devs)
- [Assessing How ASR Errors Distort Clinical Understanding (White Rose Research)](https://eprints.whiterose.ac.uk/id/eprint/234871/1/2511.16544v2.pdf)
- [Slot Error Rate: A Developer's Guide to ASR Accuracy | Deepgram](https://deepgram.com/learn/slot-error-rate-developer-guide-asr-accuracy)
- [Automatic Speech Recognition Errors Detection and Correction: A Review (ScienceDirect)](https://www.sciencedirect.com/article/pii/S1877050918302187)
- [Two Approaches to Correcting Homophone Confusions in ASR (Edinburgh)](https://homepages.inf.ed.ac.uk/bhaddow/hytra2013.pdf)
