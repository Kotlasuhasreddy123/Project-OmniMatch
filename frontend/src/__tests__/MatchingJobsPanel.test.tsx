import {fireEvent, render, screen, waitFor} from '@testing-library/react';
import {MatchingJobsPanel} from '@/components/InboxDashboard/MatchingJobsPanel';
import {getMatchingJobs, retryMatchingJob} from '@/lib/apiClient';
jest.mock('@/lib/apiClient', () => ({getMatchingJobs: jest.fn(), retryMatchingJob: jest.fn()}));
beforeEach(() => jest.clearAllMocks());

test('shows a saved failed visit and retries only after a user action', async () => {
  (getMatchingJobs as jest.Mock).mockResolvedValueOnce({jobs: [{session_id:'visit-1', state:'failed', attempts:5, updated_at:0}]})
    .mockResolvedValue({jobs: []});
  (retryMatchingJob as jest.Mock).mockResolvedValue(undefined);
  const refresh = jest.fn().mockResolvedValue(undefined);
  render(<MatchingJobsPanel onRefresh={refresh} />);
  expect(await screen.findByText(/Processing stopped/)).toBeVisible();
  expect(retryMatchingJob).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', {name:'Retry this visit'}));
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(retryMatchingJob).toHaveBeenCalledWith('visit-1');
});

test('makes a connection failure visible', async () => {
  (getMatchingJobs as jest.Mock).mockRejectedValue(new Error('offline'));
  render(<MatchingJobsPanel onRefresh={jest.fn()} />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Processing status is unavailable');
});
