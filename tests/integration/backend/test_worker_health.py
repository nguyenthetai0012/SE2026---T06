"""Heartbeat dùng cho health check của worker trong Compose."""
from sqlalchemy import create_engine

from worker.consumer import Stats, write_heartbeat


def test_heartbeat_written_when_subscribed_and_db_writable(engine, tmp_path):
    stats = Stats()
    stats.subscribed = True
    target = tmp_path / "heartbeat"
    write_heartbeat(engine, stats, target)
    assert target.exists()


def test_heartbeat_not_written_before_subscribe(engine, tmp_path):
    target = tmp_path / "heartbeat"
    write_heartbeat(engine, Stats(), target)
    assert not target.exists()


def test_heartbeat_not_written_when_db_unreachable(tmp_path):
    stats = Stats()
    stats.subscribed = True
    broken = create_engine("postgresql+psycopg://x@127.0.0.1:1/none", connect_args={"connect_timeout": 2})
    target = tmp_path / "heartbeat"
    write_heartbeat(broken, stats, target)
    assert not target.exists()
