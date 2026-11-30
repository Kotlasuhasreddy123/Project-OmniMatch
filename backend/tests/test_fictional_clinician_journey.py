"""Fictional local identities; no real mailbox, clinician or provider account."""
import time
from unittest.mock import AsyncMock
import jwt
import pytest
from app.trials import qdrant_service


def identity(key, subject, email, approved):
    now = int(time.time())
    claims = {'sub': subject, 'email': email, 'sid': 'fictional-session', 'client_id': 'client_test',
              'org_id': 'org_test', 'iss': 'https://api.workos.com', 'iat': now, 'exp': now+3600,
              'permissions': ['omnimatch:access'] if approved else []}
    return {'Authorization': 'Bearer '+jwt.encode(claims, key[0], algorithm='RS256', headers={'kid': 'test-key'})}


@pytest.mark.asyncio
async def test_fictional_clinicians_use_separate_workspaces(client, identity_key, monkeypatch):
    # The provider is simulated using a test-only signing key; no emails are sent.
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    alice = identity(identity_key, 'fictional-alice', 'alice@example.invalid', True)
    bob = identity(identity_key, 'fictional-bob', 'bob@example.invalid', True)
    pending = identity(identity_key, 'fictional-pending', 'pending@example.invalid', False)
    assert (await client.get('/api/v1/inbox', headers=pending)).status_code in (401, 403)
    for headers, session, transcript, expected in [
        (alice, 'alice-visit', 'Patient has asthma and uses albuterol. Patient denies COPD.', 'asthma'),
        (bob, 'bob-visit', 'Patient has type 2 diabetes and takes metformin.', 'diabetes')]:
        assert (await client.post('/api/v1/consent', headers=headers, json={'session_id': session, 'action': 'CONSENT_GRANTED'})).status_code == 200
        extracted = await client.post('/api/v1/nlp/extract', headers=headers, json={'session_id': session, 'transcription': transcript})
        assert extracted.status_code == 200
        entities = extracted.json()['entities']
        assert any(expected in e['term'] for e in entities)
        reviewed = [dict(e, status='approved') for e in entities if not e['negated'] and e['context'] == 'patient']
        response = await client.post(f'/api/v1/sessions/{session}/complete', headers=headers,
            json={'session_id': session, 'patient_pseudo': 'DEMO-SHARED', 'approved_entities': reviewed})
        assert response.status_code == 202
    alice_inbox = (await client.get('/api/v1/inbox', headers=alice)).json()
    bob_inbox = (await client.get('/api/v1/inbox', headers=bob)).json()
    assert alice_inbox['total'] == bob_inbox['total'] == 1
    assert alice_inbox['items'][0]['session_id'] == 'alice-visit'
    assert bob_inbox['items'][0]['session_id'] == 'bob-visit'
    assert (await client.get('/api/v1/inbox/'+bob_inbox['items'][0]['id'], headers=alice)).status_code == 404
    assert len((await client.get('/api/v1/timeline/DEMO-SHARED', headers=alice)).json()['visits']) == 1
