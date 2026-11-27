from sqlalchemy import text

from . import models as m


def emit(db, session_id: str, type_: str, payload: dict | None = None) -> int:
    """Append an ordered session event with a server-generated monotonic sequence number."""
    seq = db.execute(text("UPDATE sessions SET event_seq = event_seq + 1 WHERE id = :i RETURNING event_seq"),
                     {"i": session_id}).scalar_one()
    db.add(m.SessionEvent(session_id=session_id, seq=seq, type=type_, payload=payload or {}))
    return seq


def integrity(db, session_id: str, type_: str, meta: dict | None = None):
    db.add(m.IntegrityEvent(session_id=session_id, type=type_, meta=meta or {}))
