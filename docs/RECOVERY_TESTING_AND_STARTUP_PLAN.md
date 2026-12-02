# Recovery testing and startup plan

## December 2 two-account workload check

An opt-in local integration test submitted eight synthetic visits concurrently using two locally signed test identities, a temporary SQLite database, real local Qdrant, and cached MiniLM embeddings. Both accounts used the same fictional patient label. Each account's inbox and timeline contained exactly its own four visits, and every visit returned the fictional asthma study. After warming the embedding model, the eight submissions and checks took 0.674 seconds in total; the longest in-process ASGI completion request took 0.641 seconds on this machine. The test removed only its uniquely named temporary study collection.

This is one small, warm, same-machine run with mocked identity-provider keys. It does not measure cold start, real email sign-in, microphone capture, network behavior, extended load, multiple servers, or clinical accuracy. The time is not a service-level guarantee. The reproducible opt-in test is `test_eight_visit_two_account_burst_uses_real_index` in `backend/tests/test_local_stack.py`.

## December 2 extraction investigation

On this laptop, four warm runs of the current rule extractor on a repeated 7,900-character fictional note averaged 19.70 ms with punctuation and 187.54 ms without punctuation. Profiling the unpunctuated example identified repeated full-prefix subject-context splitting as the largest measured cost. A span-containment index was tried and discarded: its 184.68 ms mean on the unpunctuated example was too close to the baseline to demonstrate a reliable benefit. No extractor change resulted from that experiment. These small, sequential measurements do not establish a 50 ms service guarantee or accuracy on new notes; the unpunctuated example still exceeds that target. Future optimization must preserve family, negation, subject-change and uncertainty behavior and be checked on independently prepared cases as well as the existing development regressions.

A subsequent subject-boundary search change checks candidate boundaries from the end of the prefix while retaining the original expression for validation. A generated differential regression compares it to the previous expression at every position in 350 synthetic strings. The full backend suite reported 309 passed, four skipped and one expected failure. In a later, separate ten-run warm test on the same machine and repeated 7,900-character examples, the punctuated mean was 18.44 ms and unpunctuated mean was 47.48 ms; the unpunctuated maximum was 53.54 ms. The earlier baseline used four runs, so this is an indicative local comparison rather than a controlled load study. It does not prove a 50 ms maximum, end-to-end response time, clinical accuracy, or equivalence on all possible language. Independent context evaluation and realistic concurrent testing remain necessary.

> November 30 update: The historical results below describe the earlier browser-based retry design. The current code adds a persistent local matching queue and recovery tests; see [Matching recovery and local verification](MATCHING_RECOVERY.md). Local recovery tests do not establish production readiness or a 60-second delivery guarantee. The queue still needs verification on a fresh installation, monitoring, backup and independent security review.

## November 30 local recheck

A later local performance investigation reused each mention's context windows within one extraction call. In four alternating warm runs on repeated fictional English text, mean rule-extraction time for 395, 3,950 and 7,900 characters changed from 5.34, 350.47 and 1,376.84 ms to 2.11, 85.65 and 320.18 ms, respectively. The 7,900-character result still exceeds 50 ms. The old and new extractors returned identical output on 119 synthetic notes, and focused context regressions passed. Run `python backend/benchmark_extraction.py` for a new local measurement. These are machine-specific development timings, not end-to-end latency or clinical accuracy; they do not establish correctness on unseen conversations.

A subsequent change avoids rescanning text beyond sentence punctuation. In a separate paired warm local run, means for the same three sizes changed from 1.98, 91.65 and 360.28 ms to 1.08, 9.64 and 22.59 ms, respectively. Context windows matched the preceding version for 6,505 mentions in 1,000 seeded fictional notes; exact extraction outputs also matched on 119 synthetic notes. The 50 ms target was met on this particular warm 7,900-character sample, not demonstrated for every note, cold start, machine, concurrent workload or end-to-end visit. The samples are artificial and do not validate clinical accuracy.

In a separate warm local check, unpunctuated fictional text took a mean of 2.12 ms at 395 characters, 105.36 ms at 3,950 characters, and 406.10 ms at 7,900 characters over four runs each. This exceeds 50 ms for the two longer examples and highlights a limitation when transcription lacks punctuation. The repeatable benchmark now includes both punctuated and unpunctuated text. These timings are not clinical measurements, and changing context rules to improve speed requires separate regression and independent validation.

A later paired warm run bounded the context scanned around each mention while retaining four extra words for subject lookarounds. For the same unpunctuated sizes, mean times changed from 1.96, 109.31 and 405.34 ms to 1.60, 51.50 and 174.99 ms. The two longer examples still exceed 50 ms. The change matched the prior context windows across 33,844 generated mention/window combinations and matched full extraction output on 119 synthetic notes; these checks cannot prove equivalence or clinical validity for every conversation. Other parts of extraction still rescan long sentences and need further performance work.

During the combined local integration run, one of four concurrent synthetic visit submissions returned HTTP 408. The same burst passed when rerun alone. Investigation found that study embedding was synchronous on the request event loop, so embedding is now moved to a background thread and access to the shared embedding model is serialized. A controlled test verifies the event loop remains responsive while a mock embedding is blocked, and the combined four-test integration run passed afterward. The original timeout was intermittent; this does not prove its cause or guarantee it is resolved under real traffic. Repeat load and fault testing in a representative environment before deployment.

A further small burst rehearsal submitted four approved fictional asthma visits together through the in-process ASGI test client, using a temporary SQLite database, test-only identity and an isolated Qdrant collection with three fictional studies. With the embedding model already warm, all four produced separate inbox results in 0.566 seconds total; the slowest ASGI completion took 0.553 seconds. The test checks a single account and machine, not live email sign-in, browser latency, sustained traffic, cold-start latency, clinical accuracy or production capacity. Run the opt-in `test_four_simultaneous_fictional_visits_use_real_index` in `backend/tests/test_local_stack.py` with the configured local model cache and Qdrant; timings will vary.

The rebuilt local containers started using the existing data volume. The release verifier passed all 18 read-only route, service-health and access-denial checks. A fresh isolated backend regression reported 281 passed, three skipped and one expected failure. The three skipped local integration tests were then run separately against the local study index and cached models: all three passed. They used fictional data and test identities, including generated silent audio; they did not test a physical microphone or real email-code sign-in. The frontend regression reported 98 passed across 24 suites, and TypeScript checking passed. These checks do not measure clinical accuracy or establish production security. The standalone cold extraction benchmark remains above its 50 ms target; startup now precompiles the terminology to remove that cost from the first user request, but a service-level latency and load assessment remains necessary.

Updated November 26, 2026, Central Time. The regression and browser results below were recorded on November 22; subsequent installation checks are dated separately. This supplements the earlier release verification record. All patient scenarios are synthetic. Automated tests do not establish clinical accuracy, completed user acceptance, or physical microphone quality.

## Latest engineering results

| Check | Result | What this establishes |
| --- | --- | --- |
| Backend regression | 268 passed, 1 failed, 3 skipped, 1 expected failure across 273 collected tests; 60.48 seconds | Isolated API and module regression, including five additional recovery tests |
| NLP speed recheck | Failed; 86.34 ms average against a 50 ms target | The performance target is not met on this run; the full suite also measured 65.62 ms |
| Frontend regression | 94 passed across 22 suites; 27.062 seconds | Includes eight new pending-visit and explicit-retry checks |
| TypeScript | Passed | Static type checking of the updated frontend |
| Public browser checks | Passed | Sample results, expanded case explanation, keyboard result sorting, protected inbox redirect to sign-in |

The expected backend failure preserves the broader NLP quality target; it must not be counted as a passing accuracy test. The three skipped integrations need explicit cached-model/local-service execution. Timing measurements are machine-specific and are not the full visit-to-inbox latency. Earlier results remain dated historical records rather than replacing these findings.

## Installation and model recheck on November 26

The rebuilt Docker installation was restarted with its existing data volumes preserved. All 18 read-only installation checks passed, covering page responses, service/model readiness, configured authentication and denial of unauthenticated protected requests.

The three opt-in real-model/local-service integration tests passed separately in 63.36 seconds. They exercised a temporary Qdrant study collection, reviewed findings through matching and history, cited evidence retrieval, actual transformer inference, and Whisper decoding of a one-second silent WAV held in memory. The warm fictional index-to-inbox case took 0.096 seconds. These checks use synthetic data and test identities; they do not verify real WorkOS sign-in, microphone speech quality, broad clinical accuracy or capacity under load. No new model weights were trained.

Code and regression tests were published in commit `0c3041a`. The local 50 ms NLP speed failure above remains unresolved; a successful service integration does not cancel that finding.

## Defects found and corrected

1. An invalid completion request could claim the URL session ID before rejecting a mismatched body. Validation now happens before ownership is claimed.
2. Duplicate historical rows for one session could inflate term mention counts. History now deduplicates sessions before aggregation.
3. A background matching exception could place its raw message in logs. Logging now retains the exception category without the potentially private message.
4. The browser saved a pending-visit marker but the inbox did not display it. The inbox now shows processing status, warns after the 60-second target, and offers refresh or an explicit retry of the same previously approved findings. A received inbox item clears the marker. Switching accounts cannot expose another account's pending payload.

Additional checks confirmed that concurrent retries store one visit, a transient search failure can recover on a later explicit retry, and a disposable SQLite backup can be restored while retaining archive state and account ownership. This restore test uses fixture data; it is not a verification of live-volume encryption or a production disaster-recovery exercise. The retry mechanism is not a durable job queue and does not guarantee processing survives a server restart.

## Checks still requiring people or a production environment

- A fresh WorkOS sign-in, approval and revocation flow using the actual accounts. The available browser session was signed out; no authentication codes were retrieved or bypassed.
- Physical microphone recording with a person speaking, including correction of transcription errors and handling denied microphone permission.
- Independent user acceptance, unassisted training outcomes, and installation on each teammate's laptop.
- Load and endurance tests, restart-safe job delivery, encrypted backup restore, and external security review on the intended deployment.
- Independent clinical evaluation by specialty, language, site and outcome. The application has no validated universal accuracy, future-disease probability or prescribing capability.

The public Render deployment serves the portal. Protected inference and saved-visit processing currently run in the local Docker installation. These are different deployment surfaces.

## Strongest initial startup use case

We recommend a research-coordinator assistant for reviewing possible clinical trials and missing patient information. Start with one specialty, one language and one research site selected through interviews. The existing combined workflow—reviewed findings, evidence, study criteria, personal history and an asynchronous inbox—is a useful starting point. Its commercial value and novelty still need customer and competitor validation.

ClinicalTrials.gov provides programmatic access to publicly available study records [1]. A startup version should display source identifiers, recruitment status, site details, protocol version and refresh dates; a search result alone is not confirmation that a site can enroll someone.

## Prioritized future uses

| Priority | Use case | Required improvement | Measure of value |
| --- | --- | --- | --- |
| First | Coordinator trial prescreening | Current registry records, reviewed patient evidence, criterion explanations | Review time, precision and recall at the reviewed shortlist size, missed exclusions |
| First | Missing-information worklist | Named missing fields, dates and source links, clear unknown states | Correct missing fields and fewer repeated chart checks |
| Next | Follow-up review alerts | Durable jobs and new verified observations linked to prior criteria | Useful alerts accepted, false alert burden, delivery latency |
| Next | Read-only EHR import | Authorized FHIR connection, site-specific profiles, provenance and consent | Correct imported fields and reconciliation errors |
| Later | Research-site feasibility | Governed aggregate queries with tenant separation and small-group protection | Time to evaluate a protocol without exposing individual records |
| Later | Patient study navigation | Accessible explanations, consent and coordinator handoff | Understanding, successful handoffs and accessibility outcomes |
| Research | Comparable historical cases | Licensed or authorized deidentified cases with source context | Clinician-rated relevance and provenance completeness |
| Separate research program | Future-risk estimates | Longitudinal outcome labels, defined time horizon, calibration and independent evaluation | Discrimination, calibration and clinical utility on external data |

FHIR supports exchange of healthcare information [2]. A connector must use the version, profiles and authorization supported by each site. It must not silently assume that every EHR exposes the same records. Historical case displays must never show another user's private records simply because symptoms are similar.

Forecasting and medicine recommendations require separate intended-use, data, safety and regulatory assessment. They are not achieved by adding a ranking score or increasing a training epoch count. FDA guidance explains how clinical decision support functions are assessed [3]. For US covered entities or business associates using cloud services for electronic protected health information, appropriate business-associate arrangements and HIPAA safeguards are relevant [4]; the current synthetic-data project is not a claim of clinical compliance.

## Proposed ninety day plan

**Days 1 to 30:** Interview coordinators, select one painful workflow, define the intended use, close the observed speed issue, add durable job status and retries, complete live account and microphone checks, and establish data permissions. Keep patient data synthetic until appropriate governance exists.

**Days 31 to 60:** Build one authorized read-only data connector, refresh study records, create clinician-adjudicated evaluation labels and hold out encounters and sites. Compare assisted review with the current manual workflow. Record false positives, missed exclusions, explanation quality and actual review time.

**Days 61 to 90:** Consider a small governed pilot only if earlier gates pass. Test isolation, audit trails, recovery, retention, accessibility and operational support. Obtain real user feedback and cost estimates before choosing a paid research-site subscription model. These are planning estimates, not completed milestones or a promise of free clinical hosting.

## Release gates for a startup pilot

Use independently reviewed evaluation data and report precision, recall, extraction F1, speech word-error rate, shortlist relevance, and performance by subgroup. Do not combine these into one application-wide accuracy percentage. Set clinical thresholds with qualified reviewers before evaluating the held-out set.

Require zero unauthorized cross-account access in the defined security test set, visible source provenance for every study suggestion, demonstrated restore procedures, explicit consent, observable job failures and tested access revocation. A proposed business goal is reduced coordinator review time; it remains a hypothesis until measured in a baseline comparison.

## Sources

[1] ClinicalTrials.gov. How to Download Study Records. https://clinicaltrials.gov/data-api/how-download-study-records

[2] HL7 International. FHIR Overview. https://www.hl7.org/fhir/overview.html

[3] US Food and Drug Administration. Clinical Decision Support Software guidance, January 2026. https://www.fda.gov/regulatory-information/search-fda-guidance-documents/clinical-decision-support-software

[4] US Department of Health and Human Services. HIPAA and Cloud Computing. https://www.hhs.gov/hipaa/for-professionals/special-topics/health-information-technology/cloud-computing/index.html
