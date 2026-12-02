"""Account ownership is enforced server-side, including for administrators."""
from fastapi import HTTPException


async def claim_session(db, session_id: str, user_id: str) -> None:
    # Serialize the ownership check and claim with competing inbox writes.
    await db.execute("BEGIN IMMEDIATE")
    async with db.execute(
        "SELECT 1 FROM inbox_items WHERE session_id = ? AND (owner_id IS NULL OR owner_id != ?) LIMIT 1",
        (session_id, user_id),
    ) as cur:
        conflict = await cur.fetchone()
    if conflict is not None:
        await db.rollback()
        raise HTTPException(404, "Visit not found in your account.")
    await db.execute(
        "INSERT OR IGNORE INTO session_owners (session_id, user_id) VALUES (?, ?)",
        (session_id, user_id),
    )
    async with db.execute("SELECT user_id FROM session_owners WHERE session_id = ?", (session_id,)) as cur:
        owner = await cur.fetchone()
    if owner is None or owner[0] != user_id:
        await db.rollback()
        raise HTTPException(404, "Visit not found in your account.")
    await db.commit()
