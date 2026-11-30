from datetime import date
from app.trials.freshness_service import evaluate_trial_freshness


def test_future_registry_update_requires_verification():
    result = evaluate_trial_freshness(status='RECRUITING', last_updated='2027-01-01',
                                      locations=[{'city': 'Chicago'}], today=date(2026, 11, 30))
    assert result['level'] == 'REVIEW'
    assert result['recommended_action'] == 'VERIFY_BEFORE_OUTREACH'
    assert 'future' in result['reason']
