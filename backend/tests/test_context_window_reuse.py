"""Context-window reuse must not change term context decisions."""
import random
import re
import pytest
from app.nlp.negex_pipeline import _check_context, _context_windows, _get_compiled_patterns, NEGATION_WINDOW, PATIENT_SUBJECT_BOUNDARY


@pytest.mark.parametrize('text,term', [
    ('no diabetes but asthma', 'diabetes'),
    ('no diabetes but asthma', 'asthma'),
    ('family history of asthma; patient denies cough', 'cough'),
    ('possible asthma, not confirmed', 'asthma'),
    ('her father had stroke. the patient reports stroke', 'stroke'),
    ('no fever and no cough however the patient reports pain', 'pain'),
])
def test_precomputed_windows_match_independent_context_checks(text, term):
    start = text.index(term)
    end = start + len(term)
    windows = _context_windows(text, start, end, NEGATION_WINDOW)
    patterns = _get_compiled_patterns()
    for key, before, after in [('hypothetical', True, False), ('uncertainty_pre', True, False),
                                ('uncertainty_post', False, True), ('pre_negation', True, False),
                                ('post_negation', False, True)]:
        expected = _check_context(text, start, end, patterns[key], look_before=before, look_after=after)
        assert _check_context(text, start, end, patterns[key], look_before=before, look_after=after, windows=windows) == expected


@pytest.mark.parametrize('text,term,before,after', [
    ('No cough. Patient denies asthma but notes fever.', 'asthma', 'patient denies', ''),
    ('No cough; no asthma. Patient reports fever.', 'asthma', 'no', ''),
    ('The patient has asthma, however fever resolved.', 'asthma', 'patient has', ','),
    ('No diabetes! Asthma is not present?', 'asthma', '', 'is not present'),
])
def test_windows_stop_at_punctuation_and_contrast(text, term, before, after):
    text = text.lower()
    start = text.index(term)
    assert _context_windows(text, start, start + len(term), NEGATION_WINDOW) == (before, after)


def test_bounded_context_matches_full_scan_for_generated_edge_cases():
    rng = random.Random(4112)
    words = ['patient', 'the', 'denies', 'if', 'should', 'possible', 'has', 'reports',
             'however', 'although', 'and', 'presents', 'with', 'asthma', 'cough', 'no',
             'longhyphen-token', 'not', 'deny', 'family', 'that']
    separators = [' ', '  ', '\t', '\n', '.', '; ', '! ', '? ', '-', '/']
    before_pattern = (r"[.!?;]|\b(?:but|however|although)\b|"
                      r"\band\s+(?:has|reports|takes|uses|presents\s+with)\b|" + PATIENT_SUBJECT_BOUNDARY)
    after_pattern = r"[.!?;]|\b(?:but|however|although)\b|" + PATIENT_SUBJECT_BOUNDARY
    for _ in range(150):
        text = ''.join(rng.choice(words) + rng.choice(separators) for _ in range(rng.randint(2, 120)))
        for match in re.finditer(r'\b(?:asthma|cough)\b', text):
            before = re.split(before_pattern, text[:match.start()])[-1]
            after = re.split(after_pattern, text[match.end():])[0]
            for window in (0, 1, 2, 12):
                expected = (' '.join(before.split()[-window:]), ' '.join(after.split()[:window]))
                assert _context_windows(text, match.start(), match.end(), window) == expected
