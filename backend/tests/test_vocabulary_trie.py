"""The compact terminology pattern must preserve the original literal matcher."""
import re
import pytest
from app.nlp import vocabulary
from app.nlp.negex_pipeline import _literal_trie_pattern


@pytest.mark.parametrize('terms', [vocabulary.DISEASES, vocabulary.SYMPTOMS, vocabulary.MEDICATIONS])
def test_trie_matches_original_on_vocabulary_and_boundaries(terms):
    ordered = sorted(terms, key=len, reverse=True)
    old = re.compile(r'\b(?:' + '|'.join(re.escape(term) for term in ordered) + r')\b', re.I)
    new = re.compile(_literal_trie_pattern(ordered), re.I)
    samples = list(terms) + ['x' + term for term in terms[:100]] + [term + 's' for term in terms[:100]]
    text = '. '.join(samples)
    assert [(m.span(), m.group()) for m in new.finditer(text)] == [(m.span(), m.group()) for m in old.finditer(text)]
