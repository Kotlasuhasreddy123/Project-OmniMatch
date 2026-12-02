import {render, screen} from '@testing-library/react';
import {TrialTrustPanel} from '@/components/TrialTrustPanel/TrialTrustPanel';
import type {TrialFreshness} from '@/types';
const freshness: TrialFreshness = {level:'REVIEW', recommended_action:'VERIFY_BEFORE_OUTREACH',
  reason:'Check site availability', registry_status:'RECRUITING', last_updated:'2026-10-01',
  age_days:60, site_data_available:true, evaluated_at:'2026-11-30T12:00:00Z'};
test('shows stored status, dates and the official source for a valid registry ID', () => {
  render(<TrialTrustPanel freshness={freshness} criterionEvidence={[]} nctId="NCT12345678" />);
  expect(screen.getByText('2026-10-01')).toBeVisible();
  expect(screen.getByText('RECRUITING')).toBeVisible();
  expect(screen.getByRole('link', {name:'Open the ClinicalTrials.gov record'})).toHaveAttribute('href', 'https://clinicaltrials.gov/study/NCT12345678');
  expect(screen.getByText(/not a live availability check/)).toBeVisible();
});
test('a fictional or malformed study ID never creates a registry link', () => {
  render(<TrialTrustPanel freshness={{...freshness,last_updated:null}} criterionEvidence={[]} nctId="DEMO-1" />);
  expect(screen.getByText('Not available')).toBeVisible();
  expect(screen.queryByRole('link', {name:'Open the ClinicalTrials.gov record'})).not.toBeInTheDocument();
});
test('labels criterion links as automatic rather than independently verified', () => {
  render(<TrialTrustPanel freshness={freshness} nctId="DEMO-1" criterionEvidence={[{
    entity_term:'asthma', criterion_text:'Asthma', excerpt_sha256:'abc', start_char:0, end_char:6, human_verified:true,
  }]} />);
  expect(screen.getByRole('list', {name:'Automatically linked approved terms'})).toBeVisible();
  expect(screen.getByText(/Links are generated automatically/)).toBeVisible();
  expect(screen.queryByText('verified')).not.toBeInTheDocument();
});
