"""Chạy worker.consumer thật nhưng ném RuntimeError cho một thiết bị (issue #53). Chỉ dùng trong test_worker_live_mqtt.py.

    python faulty_worker.py <device_id>      # cần PYTHONPATH trỏ tới src/backend
"""
from __future__ import annotations

import sys

from worker import consumer

FAULTY_DEVICE = sys.argv[1]
_real_ingest = consumer.ingest


def _ingest(db, topic, raw, received_at, retained=False):
    if f"/{FAULTY_DEVICE}/" in topic:
        raise RuntimeError(f"boom {raw.decode()}")      # nội dung cố ý chứa payload để test kiểm log không lộ
    return _real_ingest(db, topic, raw, received_at, retained)


if __name__ == "__main__":
    consumer.ingest = _ingest
    sys.exit(consumer.run())
