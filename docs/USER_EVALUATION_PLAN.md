# User evaluation plan

The current project uses synthetic data. The fictional profiles below are test fixtures, not real physicians, licensed professionals or independent evaluators. Use reserved `example.invalid` addresses for local tests. Do not create or impersonate real people or enter real patient details. The automated tests exercise mock identities and do not send email.

## Fictional scenarios

1. **Dr. A** is an approved research reviewer. They review a fictional asthma visit with albuterol and a denied COPD mention. Expected: only approved patient findings enter matching; the reviewer can inspect any suggestions and missing fields.
2. **Dr. B** is another approved reviewer. They review a fictional diabetes visit using the same patient label as Dr. A. Expected: each account sees only its own visit and history.
3. **Pending applicant** has a verified test identity without the workspace permission. Expected: public resources remain available and protected data is denied. The provider signup and email delivery are mocked in automated tests.
4. **Returning reviewer** opens the inbox after an interrupted matching attempt. Expected: the account's pending or failed job is visible, and a failed job can be retried without approving new findings.

`backend/tests/test_fictional_clinician_journey.py` tests scenarios 1–3 using locally signed tokens and a mocked study index. `backend/tests/test_matching_jobs.py` checks recovery and isolation with temporary databases. The frontend login and processing-panel tests cover the related interface behavior. `node --test scripts/credential-email/automation.test.cjs` tests email automation with mocked services; it does not send messages.

## Independent user session

Recruit several participants whose roles match the intended users and record their consent to participate. Give each person a fictional account and a clean installation; never collect a real patient record. Have them, without coaching, find the setup guide, request access, sign in, record or enter a fictional note, correct a term, inspect a study result, complete a follow-up visit, archive and restore a review, and return after a session expires.

For each task record the start and finish time, completion or failure, assistance requested, observed error, participant comment and application version. Do not infer success from a test fixture. Keep raw notes private and report deidentified summaries. Ask participants what information was confusing and what they expected to happen. Repeat after corrections with a fresh set of participants when possible.

## Clinical and security review

For clinical review, define the intended specialty, task and patient population. Have qualified independent reviewers label a sufficiently representative, authorized test set before evaluation. Measure extraction precision, recall and F1; context errors; study-retrieval relevance and missed exclusions. Evaluate speech separately with independently prepared transcripts. Record disagreements and confidence intervals. Synthetic scenarios are valuable development tests but cannot establish clinical safety or effectiveness.

For security review, commission an independent assessment of authentication, authorization, per-account isolation, consent, storage and transport encryption, secret handling, audit logs, backups and restoration, abuse controls and dependency risks. Document findings, fixes and retests. The local demo's mocked sign-in and a dependency audit do not constitute penetration testing, a HIPAA determination, or production approval.
