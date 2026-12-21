"""Chạy worker.consumer thật nhưng gây RuntimeError cho một thiết bị (issue #53). Chỉ dùng trong test_worker_live_mqtt.py.

    python faulty_worker.py <device_id> [ingest|ack|ack-return]     # cần PYTHONPATH trỏ tới src/backend

ingest: mọi lần xử lý bản tin của thiết bị đều lỗi. ack: ACK đầu tiên ném exception; ack-return: trả NO_CONN.
Marker test chỉ xuất sau khi cùng payload được giao lại, ingest thật trả duplicate và ACK thật thành công.
"""
from __future__ import annotations

import os
import sys

import paho.mqtt.client as mqtt

from worker import consumer

FAULTY_DEVICE = sys.argv[1]
MODE = sys.argv[2] if len(sys.argv) > 2 else "ingest"
_real_ingest, _real_ack = consumer.ingest, mqtt.Client.ack
_fail_next_ack: list[str] = []
_ack_failed = False
_failed_raw: bytes | None = None
_duplicate_pending = False


def _ingest(db, topic, raw, received_at, retained=False):
    global _failed_raw, _duplicate_pending
    if f"/{FAULTY_DEVICE}/" in topic and MODE in {"ack", "ack-return"} and not _ack_failed:
        _failed_raw = raw
        _fail_next_ack.append(raw.decode())
    elif f"/{FAULTY_DEVICE}/" in topic and MODE == "ingest":
        raise RuntimeError(f"boom {raw.decode()}")      # nội dung cố ý chứa payload để test kiểm log không lộ
    result = _real_ingest(db, topic, raw, received_at, retained)
    if _ack_failed and raw == _failed_raw and result.status == "duplicate":
        _duplicate_pending = True
    return result


def _ack(self, mid, qos):
    global _ack_failed, _duplicate_pending
    if _fail_next_ack:
        _ack_failed = True
        if MODE == "ack-return":
            _fail_next_ack.pop()
            return mqtt.MQTT_ERR_NO_CONN
        raise RuntimeError(f"boom {_fail_next_ack.pop()}")
    rc = _real_ack(self, mid, qos)
    if _duplicate_pending and rc == mqtt.MQTT_ERR_SUCCESS:
        _duplicate_pending = False
        # Chỉ marker ngẫu nhiên của lần start; không ghi payload hay message_id.
        start_id = os.environ.get("WORKER_TEST_START_ID", "standalone")
        print(f"WORKER_TEST_REDELIVERY {start_id} duplicate_acknowledged", flush=True)
    return rc


if __name__ == "__main__":
    consumer.ingest, mqtt.Client.ack = _ingest, _ack
    sys.exit(consumer.run())
