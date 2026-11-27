from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from sqlalchemy.pool import NullPool

from .config import get_settings, serverless


class Base(DeclarativeBase):
    pass


_engine = None
_Session = None


def engine():
    global _engine, _Session
    if _engine is None:
        if serverless():
            # Transaction-mode pooler: no client-side pool, no server-side prepared statements.
            _engine = create_engine(get_settings().database_url, poolclass=NullPool, connect_args={"prepare_threshold": None})
        else:
            _engine = create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=20)
        _Session = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def reset_engine():
    global _engine, _Session
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _Session = None


def get_db():
    engine()
    db: Session = _Session()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    engine()
    db: Session = _Session()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
