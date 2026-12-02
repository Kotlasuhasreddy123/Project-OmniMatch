import { webcrypto } from 'crypto';
import { TextEncoder } from 'util';
import { buildEvidenceSpans } from '@/lib/evidence';
import type { ClinicalEntity } from '@/types';

const entity: ClinicalEntity = { term: 'asthma', entity_type: 'DISEASE', negated: false,
  context: 'patient', confidence: .9, status: 'approved' };

beforeAll(() => {
  Object.defineProperty(globalThis, 'crypto', { value: webcrypto, configurable: true });
  Object.defineProperty(globalThis, 'TextEncoder', { value: TextEncoder, configurable: true });
});

it('omits an ambiguous term repeated in family and patient contexts', async () => {
  expect(await buildEvidenceSpans('Mother had asthma. The patient has asthma.', [entity])).toEqual([]);
});

it('omits a partial word rather than claiming it as a source', async () => {
  expect(await buildEvidenceSpans('This asthma-like term is asthmaful.', [entity])).toHaveLength(1);
  expect(await buildEvidenceSpans('The word is asthmaful.', [entity])).toEqual([]);
});

it('uses Unicode code-point offsets for a unique exact occurrence', async () => {
  const spans = await buildEvidenceSpans('🩺 Patient has asthma.', [entity]);
  expect(spans).toHaveLength(1);
  expect(spans[0].start_char).toBe(14);
  expect(spans[0].end_char).toBe(20);
  expect(spans[0].excerpt_sha256).toHaveLength(64);
});
