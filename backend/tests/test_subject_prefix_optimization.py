"""Compare subject-boundary optimization against the original expression."""
import random
import re

from app.nlp.negex_pipeline import PATIENT_SUBJECT_BOUNDARY, subject_prefix


def original(text, start):
    beginning = max(text.rfind(mark, 0, start) for mark in '.!?') + 1
    return re.split(r'\b(?:but|however)\b|' + PATIENT_SUBJECT_BOUNDARY, text[beginning:start])[-1]


def test_subject_prefix_matches_original_for_generated_text_and_all_positions():
    rng = random.Random(20261202)
    words = ['if', 'the', 'patient', 'has', 'reports', 'but', 'however', 'mother', 'family',
             'that', 'possible', 'should', 'denies', 'asthma', 'butter', 'inpatient', '']
    separators = [' ', '  ', '\t', '\n', '.', '!', '?', '-', '/', '']
    for _ in range(350):
        text = ''.join(rng.choice(words) + rng.choice(separators) for _ in range(rng.randrange(1, 28)))
        for start in range(len(text) + 1):
            assert subject_prefix(text, start) == original(text, start), (text, start)
