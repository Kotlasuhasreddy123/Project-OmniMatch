"""Digest tests use synthetic visits and never send a webhook."""
import sqlite3
from unittest.mock import AsyncMock

import pytest


@pytest.mark.asyncio
async def test_digest_counts_only_explicit_owner(client, tmp_db_path, monkeypatch):
    from app import main
    from app.digest import digest_service

    with sqlite3.connect(tmp_db_path) as db:
        for item, owner, status in [('a', 'test_staff', 'unread'), ('b', 'test_staff', 'reviewed'),
                                    ('c', 'test_admin', 'unread'), ('d', None, 'unread')]:
            db.execute("""INSERT INTO inbox_items
                (id,session_id,created_at,status,matches_json,approved_entities,owner_id)
                VALUES (?,?, '2026-01-01', ?, '[]', '[]', ?)""", (item, item, status, owner))
    monkeypatch.setattr(main.settings, 'digest_webhook_url', 'https://example.invalid/hook')
    monkeypatch.setattr(main.settings, 'digest_owner_id', 'test_staff')
    send = AsyncMock(return_value=True)
    monkeypatch.setattr(digest_service, 'send_daily_digest', send)
    await main._send_daily_account_digest()
    summary = send.await_args.args[1]
    assert summary['total'] == 2
    assert summary['unread_count'] == 1


@pytest.mark.asyncio
async def test_digest_does_not_send_without_explicit_owner(client, monkeypatch):
    from app import main
    from app.digest import digest_service

    monkeypatch.setattr(main.settings, 'digest_webhook_url', 'https://example.invalid/hook')
    monkeypatch.setattr(main.settings, 'digest_owner_id', '  ')
    send = AsyncMock()
    monkeypatch.setattr(digest_service, 'send_daily_digest', send)
    await main._send_daily_account_digest()
    send.assert_not_awaited()
