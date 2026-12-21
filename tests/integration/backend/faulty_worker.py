"""Chạy worker.consumer thật nhưng gây RuntimeError cho một thiết bị (issue #53). Chỉ dùng trong test_worker_live_mqtt.py.

    python faulty_worker.py <device_id> [ingest|ack]     # cần PYTHONPATH trỏ tới src/backend

ingest: mọi lần xử lý bản tin của thiết bị đều lỗi. ack: lệnh ACK đầu tiên sau khi xử lý thiết bị đó bị lỗi.
"""
from __future__ import annotations

import sys

import paho.mqtt.client as mqtt

from worker import consumer

FAULTY_DEVICE = sys.argv[1]
MODE = sys.argv[2] if len(sys.argv) > 2 else "ingest"
_real_ingest, _real_ack = consumer.ingest, mqtt.Client.ack
_fail_next_ack: list[str] = []
_ack_failed = False


def _ingest(db, topic, raw, received_at, retained=False):
    if f"/{FAULTY_DEVICE}/" in topic and MODE in {"ack", "ack-return"} and not _ack_failed:
        _fail_next_ack.append(raw.decode())
    elif f"/{FAULTY_DEVICE}/" in topic and MODE == "ingest":
        raise RuntimeError(f"boom {raw.decode()}")      # nội dung cố ý chứa payload để test kiểm log không lộ
    return _real_ingest(db, topic, raw, received_at, retained)


def _ack(self, mid, qos):
    global _ack_failed
    if _fail_next_ack:
        _ack_failed = True
        if MODE == "ack-return":
            _fail_next_ack.pop()
            return mqtt.MQTT_ERR_NO_CONN
        raise RuntimeError(f"boom {_fail_next_ack.pop()}")
    return _real_ack(self, mid, qos)


if __name__ == "__main__":
    consumer.ingest, mqtt.Client.ack = _ingest, _ack
    sys.exit(consumer.run())
