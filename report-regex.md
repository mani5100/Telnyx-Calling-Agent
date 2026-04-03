# Specification: Regex-Based YES/NO Classifier

---

## Part 1: Reference Analysis

### Sources
Research compiled from 4 parallel agents covering:
1. Core YES/NO patterns and negation scope
2. Domain-specific insurance/ownership language and ASR errors
3. Classifier architecture and failure modes
4. Tiebreaker and monitoring strategies

### Well-Established Findings

- **Contraction deletion is the highest-impact ASR failure class.** The /n/ phoneme degrades on 8kHz G.711/PCMU phone audio (Deepgram Nova-3), causing `"don't"` → `"do"` and producing false affirmations.
- **9-step decision pipeline with strict priority ordering** is required; out-of-order execution produces at least 10 documented failure modes.
- **Normalization step order is critical:** contractions must expand before punctuation is stripped. Reversing this order silently drops negation markers.
- **"uh-huh" / "mm-hmm" reliably produce empty transcripts** when Deepgram's `filler_words` flag is `False` (default), because model confidence is low on short audio.
- **"no" → "know" is an exact homophone** (/noʊ/) and the language model prefers "know" for single-word isolated responses.
- **Q2 ambiguous patterns** ("primary driver", "we share the car") are treated as YES (qualified lead) with confidence=LOW. The caller is transferred; the LOW confidence flag is emitted for audit. *(Business decision: primary driver is close enough to owner for this campaign.)*
- **Acceptable UNCLEAR rate** is 10–25%. Below 10% may indicate overly aggressive classification; above 25% indicates pattern coverage regression.

### Uncertain / Needs Validation

- **`filler_words: True`** is recommended as optional but its impact on false-positive UNCLEAR rate is not quantified.
- **Multi-clause sentence strategy** (§6 of research) describes behavioral priorities but does not define how clause boundaries are detected or how "last explicit YES/NO" is isolated programmatically.
- **Monthly pattern audit sample size of 100** is stated without statistical basis.

---

## Part 2: Current State

### Existing System
- The call agent uses Deepgram Nova-3 for transcription over Telnyx phone channels.
- Transcripts are prefixed with `"Channel 0: ..."` from Telnyx and require stripping.
- Recording duration is fixed at `RECORD_DURATION = 2` seconds.
- `filler_words` is currently `False` (Deepgram default).
- Classification results are stored in `_call_results[ccid]`.
- The classifier does not yet exist as a module; classification logic is not separated from `main.py`.

### Questions Being Classified
- **Q1:** Does the caller have car insurance?
- **Q2:** Does the caller own the car?

### Decision Output

| Q1 | Q2 | Action |
|----|----|--------|
| NO | YES | Transfer (qualified lead) |
| YES | any | Discard |
| NO | NO | Discard |
| UNCLEAR | any | Review queue |
| any | UNCLEAR | Review queue |

> **Q2 ambiguous note:** Patterns matching "primary driver" or "shared car" return `result=YES, confidence=LOW`. Routing follows the Q1=NO / Q2=YES row (Transfer). A `human_review` flag is emitted in the log for audit. The LOW confidence value does not change the Transfer routing outcome.

### Gaps and Pain Points

1. **No classifier module exists.** Classification is not implemented as a standalone, testable component.
2. **Contraction deletion risk is unmitigated.** Without negation-first evaluation, `"I don't have insurance"` ASR'd as `"I do have insurance"` produces a false YES on Q1 — a false qualified lead.
3. **Empty transcripts have no explicit handling.** Silence, clipped speech, and filler-only responses default to undefined behavior.
4. **"know" homophone is unhandled.** Single-word `"know"` will not match a NO pattern.
5. **Phrase-level exceptions are unguarded.** `"no problem"` and `"no worries"` contain `"no"` and will misclassify as NO without multi-word phrase priority.
6. **No structured classification logging.** Audit, monitoring, and pattern improvement have no data source.
7. **No alert thresholds.** Classification drift (ASR model updates, script changes) has no detection mechanism.

---

## Part 3: Implementation Plan

### Phase 1 — Classifier Module (Foundation)
**Dependency:** None. Prerequisite for all subsequent phases.

1. Create `src/ai_call_agent/classifier.py` as a standalone module.
2. Implement `normalize(text)` with step order enforced: strip channel prefix → lowercase → expand contractions → strip punctuation → collapse whitespace → remove fillers.
3. Implement `expand_asr_variants(text)` to normalize insurance mishearings, affirmative sounds, negative sounds, and the "know" homophone.
4. Define all pattern lists: `UNCLEAR_PATTERNS`, `NO_MULTI`, `YES_MULTI`, `DOUBLE_NEG`, `NEGATION_PATTERNS`, `YES_PATTERNS`, `NO_PATTERNS`, `Q1_YES_PATTERNS`, `Q1_NO_PATTERNS`, `Q2_YES_PATTERNS`, `Q2_NO_PATTERNS`, `Q2_AMBIGUOUS_PATTERNS`.
5. Define the `Classification` return type: `result`, `confidence`, `matched_rule`, `normalized`.
6. Implement `classify(text, question)` with the 9-layer pipeline in strict priority order.
7. Implement `_leading_signal(normalized)` tiebreaker for 3-token window.
8. Implement `TEMPORAL_NEG`, `HYPOTHETICAL_GUARD`, `DOUBLE_NEG_TO_YES`, and `DONT_KNOW_GUARD` as supplementary guards.

### Phase 2 — Integration
**Dependency:** Phase 1 complete.

1. Import `classifier.classify` into `main.py`.
2. Call `classify(transcript, "Q1")` and `classify(transcript, "Q2")` at the appropriate webhook handlers.
3. Store `Classification` results in `_call_results[ccid]` alongside transcripts.
4. Apply the decision matrix at call end to determine Transfer / Discard / Review action.
5. Set `filler_words: True` in `_safe_record_start()` to improve capture of affirmative backchannel sounds.

### Phase 3 — Observability
**Dependency:** Phase 2 complete.

1. Emit structured JSON log per classification with fields: `timestamp`, `call_id`, `question`, `original_transcript`, `normalized_transcript`, `result`, `confidence`, `matched_rule`, `rule_matches`, `flags`, `processing_ms`.
2. Implement human review flagging. The following 4 conditions emit a `human_review` flag:

   | Condition | Flag |
   |-----------|------|
   | `result == UNCLEAR` (any call) | `human_review` |
   | `matched_rule == "contradiction"` | `human_review` |
   | `confidence == LOW AND action == Transfer` | `human_review` |
   | `matched_rule == "deflection"` | `human_review` |

   The following conditions emit non-review operational flags:

   | Condition | Flag |
   |-----------|------|
   | `len(original_transcript.split()) > 80` | `long_transcript` |

3. Implement daily metric computation: `unclear_rate`, `contradiction_rate`, `deflection_rate`.
4. Configure alert triggers: `unclear_rate > 15%`, `contradiction_rate > 5%`.

### Phase 4 — Validation and Calibration
**Dependency:** Phase 3 complete, production traffic flowing.

1. Execute full test suite against the 24 documented test cases (§8 of research).
2. Monitor `unclear_rate` in production; if > 25%, sample UNCLEAR logs and identify missing patterns.
3. Conduct monthly pattern audit: sample 100 UNCLEAR results, manually label, add any clearly labelable cases as new patterns.

---

## Part 4: Checklist

### Phase 1 — Classifier Module
- [ ] Create `src/ai_call_agent/classifier.py`
- [ ] Implement `normalize()` with exactly 6 steps in documented order
- [ ] Verify contraction expansion occurs before punctuation stripping (regression test: `"don't"` → `"do not"`, not `"dont"`)
- [ ] Implement `expand_asr_variants()` covering insurance variants, affirmative sounds, `"uh-uh"`, and `"know"` homophone
- [ ] Define `UNCLEAR_PATTERNS` list (hedging, clarification requests, deflection, contradiction signals, empty)
- [ ] Define `NO_MULTI` list (emphatic compound NO phrases)
- [ ] Define `YES_MULTI` list (`"no problem"`, `"no worries"`, backchannel sounds)
- [ ] Define `DOUBLE_NEG` guard pattern
- [ ] Define `NEGATION_PATTERNS` list
- [ ] Define `YES_PATTERNS` (primary affirmatives)
- [ ] Define `NO_PATTERNS` (primary negatives)
- [ ] Define `Q1_YES_PATTERNS` (coverage vocabulary, carrier names, active status, possession, renewal)
- [ ] Define `Q1_NO_PATTERNS` (direct denial, lapse/expiry, financial barrier, intent-to-obtain)
- [ ] Define `Q2_YES_PATTERNS` (direct possession, legal title, purchase, financial responsibility, sole driver)
- [ ] Define `Q2_NO_PATTERNS` (third-party ownership, not registered, just-driver)
- [ ] Define `Q2_AMBIGUOUS_PATTERNS` (primary driver, shared car) — route to result=YES, confidence=LOW
- [ ] Define `Classification` dataclass with `result`, `confidence`, `matched_rule`, `normalized`
- [ ] Implement `classify(text, question)` with 9-layer pipeline in strict order
- [ ] Implement `_leading_signal()` 3-token tiebreaker
- [ ] Implement `TEMPORAL_NEG` guard (past-tense YES → current NO)
- [ ] Implement `HYPOTHETICAL_GUARD` (suppress YES/NO → UNCLEAR)
- [ ] Implement `DOUBLE_NEG_TO_YES` (`"not uninsured"` → YES)
- [ ] Implement `DONT_KNOW_GUARD` (`"I don't know"` → UNCLEAR, not NO)
- [ ] Write unit tests covering all 24 test cases from §8 of research
- [ ] Verify `"no problem"` → YES (not NO)
- [ ] Verify `"uh-huh"` (empty transcript) → UNCLEAR
- [ ] Verify `"know"` (standalone) → NO
- [ ] Verify `"I'm the primary driver"` on Q2 → result=YES, confidence=LOW
- [ ] Verify `"I do have insurance"` (ASR of `"I don't have insurance"`) → NO via negation safeguard (requires original negation signal present; document limitation if not applicable)
- [ ] Verify `classify()` execution time does not exceed 5ms on normalised input (benchmark 1,000 calls)

### Phase 2 — Integration
- [ ] Import classifier into `main.py`
- [ ] Wire `classify("Q1")` at Q1 transcript receipt
- [ ] Wire `classify("Q2")` at Q2 transcript receipt
- [ ] Store `Classification` objects in `_call_results[ccid]`
- [ ] Implement decision matrix routing at call end
- [ ] Confirm Q2_AMBIGUOUS result routes to Transfer (not Review) when Q1=NO
- [ ] Set `filler_words: True` in `_safe_record_start()`
- [ ] Confirm empty transcript still resolves to UNCLEAR after `filler_words: True`

### Phase 3 — Observability
- [ ] Emit JSON log per classification with all required fields
- [ ] Implement `processing_ms` field — measured from entry to `classify()` to return
- [ ] Implement `human_review` flag for `result == UNCLEAR` (all calls)
- [ ] Implement `human_review` flag for `matched_rule == "contradiction"`
- [ ] Implement `human_review` flag for `confidence == LOW AND action == Transfer`
- [ ] Implement `human_review` flag for `matched_rule == "deflection"`
- [ ] Implement `long_transcript` flag for `len(original_transcript.split()) > 80`
- [ ] Implement daily `unclear_rate` metric
- [ ] Implement daily `contradiction_rate` metric
- [ ] Implement daily `deflection_rate` metric
- [ ] Configure `unclear_rate > 15%` alert
- [ ] Configure `contradiction_rate > 5%` alert

### Phase 4 — Validation
- [ ] All 24 test cases pass
- [ ] `unclear_rate` measured in production for first 2 weeks
- [ ] If `unclear_rate > 25%`, sample logs and add missing patterns
- [ ] First monthly pattern audit scheduled

---

## Constraints

| # | Constraint | Source |
|---|-----------|--------|
| C1 | ASR provider is Deepgram Nova-3 over 8kHz G.711/PCMU phone audio | Research §3 |
| C2 | Phone channel prefix format is `"Channel N: ..."` (Telnyx) | Research §1.2 |
| C3 | Negation MUST evaluate before affirmation; this order is non-negotiable | Research §3.1, §4.3 |
| C4 | UNCLEAR patterns MUST run on raw (pre-normalization) text | Research §1.3, §5 failure #1, #8 |
| C5 | Contraction expansion MUST precede punctuation stripping | Research §1.2, §5 failure #2 |
| C6 | Multi-word phrases MUST evaluate before single-word patterns | Research §1.1, §5 failure #3 |
| C7 | Empty transcript MUST resolve to UNCLEAR; auto-qualification on empty input is forbidden | Research §3.6 |
| C8 | Q2 ambiguous patterns (primary driver, shared car) MUST return result=YES, confidence=LOW; routing follows Q1=NO/Q2=YES → Transfer | Clarified by stakeholder |
| C9 | Classifier MUST be a pure function with no runtime state; no class required | Research §4.1 |
| C10 | Classification result MUST be a structured type, not a bare string, to support audit logging | Research §4.1 |
| C11 | `unclear_rate > 25%` constitutes a pattern coverage failure requiring remediation | Research §10 |
| C12 | `classify()` MUST complete within **5ms** per call, measured from function entry to return, excluding I/O | [CONSTRAINT: < 5ms] |

---

## Success Criteria

| # | Criterion | Measurement |
|---|----------|-------------|
| S1 | All 24 documented test cases produce the expected classification result | Unit test pass rate = 100% |
| S2 | `"I do have insurance"` (contraction-deleted ASR input without upstream negation signal) is handled with documented limitation; negation safeguard resolves correctly when negation context is present | Test case verification |
| S3 | `unclear_rate` in production is between 10% and 25% in the first 30 days | Daily metric log |
| S4 | `contradiction_rate` is below 5% in steady state | Daily metric log |
| S5 | Every classification emits a structured JSON log with all required fields | Log schema validation |
| S6 | Human review flags trigger for all 4 documented escalation conditions | Integration test |
| S7 | Classifier module is isolated in `src/ai_call_agent/classifier.py` with no webhook-routing logic | Code review |
| S8 | `processing_ms` per classification is below **5ms** on a benchmark of 1,000 normalised inputs | Performance log |
| S9 | Alert thresholds fire correctly when synthetic metric data exceeds documented limits (`unclear_rate > 15%`, `contradiction_rate > 5%`) | Alert test |
| S10 | First monthly pattern audit produces a labeled sample of ≥100 UNCLEAR results with pattern gaps documented | Audit report |
