"""Finite synthetic MQTT readings for the APP-05 MVP."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import random
import re
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY = ROOT / "src/backend/seed/registry.json"
MODES = ("normal", "duplicate", "invalid", "late", "out-of-order", "offline", "load")
ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def configure_mqtt_security(client, environ):
    """Set optional authentication and CA verification before connecting."""
    if environ.get("MQTT_USERNAME"):
        client.username_pw_set(environ["MQTT_USERNAME"], environ.get("MQTT_PASSWORD"))
    if environ.get("MQTT_CA_CERT"):
        client.tls_set(ca_certs=environ["MQTT_CA_CERT"])


def read_registry(path, *, include_all_ids=False):
    registry = json.loads(Path(path).read_text(encoding="utf-8"))
    buildings = {b["building_id"] for b in registry["buildings"]}
    devices = [d for d in registry["devices"] if d["enabled"]]
    ids = set()
    for d in devices:
        if (d["building_id"] not in buildings or not ID_PATTERN.fullmatch(d["building_id"])
                or not ID_PATTERN.fullmatch(d["device_id"]) or d["device_id"] in ids
                or d["period_seconds"] != 60):
            raise ValueError("Registry must contain unique enabled devices with valid IDs and 60-second periods")
        ids.add(d["device_id"])
    if not devices:
        raise ValueError("Registry has no enabled devices")
    devices = sorted(devices, key=lambda d: (d["building_id"], d["device_id"]))
    all_ids = {d["device_id"] for d in registry["devices"]}
    return (devices, all_ids) if include_all_ids else devices


def stamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_scenario(devices, mode, cycles):
    if mode == "offline" and (cycles < 5 or not any(d["device_id"] == "A-02" for d in devices)):
        raise ValueError("offline requires A-02 and at least 5 cycles")
    if mode == "out-of-order" and cycles < 2:
        raise ValueError("out-of-order requires at least 2 cycles")


def generate(devices, mode, seed, start, cycles, *, known_device_ids=None):
    """Yield one list of (topic, bytes, logical-new) per simulated minute."""
    validate_scenario(devices, mode, cycles)
    known_ids = set(known_device_ids or ()) | {d["device_id"] for d in devices}
    unknown_device = "UNKNOWN"
    suffix = 0
    while unknown_device in known_ids:
        suffix += 1
        unknown_device = f"UNKNOWN_{suffix}"
    for cycle in range(cycles):
        slot = 1 - cycle if mode == "out-of-order" and cycle < 2 else cycle
        batch = []
        for device in devices:
            if mode == "offline" and device["device_id"] == "A-02" and 1 <= cycle <= 3:
                continue
            event = start + timedelta(minutes=slot + 1)
            if mode == "late":
                event -= timedelta(hours=1)
            power = round(random.Random(f"{seed}|{device['device_id']}|{stamp(event)}").uniform(3, 12), 3)
            for metric, value in (("power_kw", power), ("energy_kwh", round(power / 60, 9))):
                topic = f"campus/v1/{device['building_id']}/{device['device_id']}/readings"
                identity = f"{seed}|{stamp(event)}|{device['building_id']}|{device['device_id']}|{metric}"
                payload = {"schema_version": "1.0", "message_id": str(uuid.uuid5(uuid.NAMESPACE_URL, identity)),
                           "building_id": device["building_id"], "device_id": device["device_id"],
                           "event_time": stamp(event), "metric": metric, "value": value}
                if metric == "energy_kwh":
                    payload["interval_start"] = stamp(event - timedelta(minutes=1))
                variant = (cycle * len(devices) * 2 + len(batch)) % 6
                if mode == "invalid":
                    if variant == 0:
                        del payload["value"]
                    elif variant == 1:
                        payload["value"] = str(value)
                    elif variant == 2:
                        payload["event_time"] = "not-a-timestamp"
                    elif variant == 3:
                        payload["device_id"] = unknown_device
                        topic = f"campus/v1/{device['building_id']}/{unknown_device}/readings"
                    elif variant == 4:
                        topic = f"campus/v1/WRONG/{device['device_id']}/readings"
                raw = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode()
                if mode == "invalid" and variant == 5:
                    raw += b" " * (4097 - len(raw))
                batch.append((topic, raw, True))
                if mode == "duplicate":
                    batch.append((topic, raw, False))
        yield batch


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=MODES, default="normal")
    parser.add_argument("--cycles", type=int, required=True, help="finite number of one-minute intervals")
    parser.add_argument("--seed", type=int, default=int(os.getenv("SIM_SEED", "1")))
    parser.add_argument("--start", help="UTC interval start, ISO 8601 with Z; use for reproducibility")
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--devices", type=int, help="use the first N enabled registry devices")
    parser.add_argument("--rate", type=float, default=10, help="load mode publish attempts per second")
    parser.add_argument("--host", default=os.getenv("MQTT_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MQTT_PORT", "1883")))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.cycles <= 10000 or not 0 < args.rate <= 10000 or not 1 <= args.port <= 65535:
        parser.error("cycles, rate or port out of range")
    try:
        devices, registered_ids = read_registry(args.registry, include_all_ids=True)
        if args.devices is not None:
            if not 1 <= args.devices <= len(devices):
                raise ValueError("devices must be within the enabled registry size")
            devices = devices[:args.devices]
        validate_scenario(devices, args.mode, args.cycles)
        realtime = not args.start and not args.dry_run and args.mode != "load"
        if args.start:
            if not args.start.endswith("Z"):
                raise ValueError("start must be UTC with Z")
            start = datetime.fromisoformat(args.start.replace("Z", "+00:00"))
            if start.second or start.microsecond:
                raise ValueError("start must be on a UTC minute boundary")
        elif not realtime:
            start = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=args.cycles)
        if not realtime and start + timedelta(minutes=args.cycles) > datetime.now(timezone.utc):
            raise ValueError("last event cannot be in the future")
    except (ValueError, KeyError, OSError, TypeError) as exc:
        parser.error(str(exc))
    client = None
    logical = attempts = confirmed = 0
    planned = args.cycles * len(devices) * 2
    if args.mode == "offline":
        planned -= 6
    elif args.mode == "duplicate":
        planned *= 2
    try:
        if not args.dry_run:
            import paho.mqtt.client as mqtt
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv311)
            configure_mqtt_security(client, os.environ)
            client.connect(args.host, args.port, keepalive=60)
            client.loop_start()
        if realtime:
            epoch = time.monotonic()
            wall = datetime.now(timezone.utc)
            start = wall.replace(second=0, microsecond=0) - timedelta(minutes=2 if args.mode == "out-of-order" else 1)
        batches = generate(devices, args.mode, args.seed, start, args.cycles, known_device_ids=registered_ids)
        print(f"mode={args.mode} seed={args.seed} start={stamp(start)} cycles={args.cycles} devices={len(devices)}")
        for index, batch in enumerate(batches):
            if realtime:
                slot_start = epoch + index * 60
                slot_end = slot_start + 60
                remaining = slot_start - time.monotonic()
                if remaining > 0:
                    time.sleep(remaining)
                # The slot is shared by every metric, including intentionally invalid payloads.
                slot = 1 - index if args.mode == "out-of-order" and index < 2 else index
                event = start + timedelta(minutes=slot + 1, hours=-1 if args.mode == "late" else 0)
            elif index and not args.dry_run and args.mode != "load":
                time.sleep(60)
            for topic, raw, fresh in batch:
                if args.dry_run:
                    print(topic, raw.decode())
                else:
                    if realtime:
                        now = datetime.now(timezone.utc)
                        checked_at = time.monotonic()
                        if checked_at >= slot_end:
                            raise RuntimeError(f"slot {index + 1} expired before publish: overtime_s={checked_at - slot_end}")
                        if abs((now - wall).total_seconds() - (checked_at - epoch)) >= 60:
                            raise RuntimeError("wall clock discontinuity")
                        if event > now:
                            raise RuntimeError("event would be in the future")
                    attempts += 1
                    result = client.publish(topic, raw, qos=1, retain=False)
                    result.wait_for_publish(timeout=10)
                    if not result.is_published():
                        raise RuntimeError("MQTT publish timed out")
                    confirmed += 1
                    if realtime:
                        overtime = time.monotonic() - slot_end
                        if overtime > 0:
                            raise RuntimeError(f"slot {index + 1} exceeded deadline after ACK: overtime_s={overtime}")
                    if args.mode == "load":
                        time.sleep(1 / args.rate)
                if args.dry_run:
                    attempts += 1
                logical += int(fresh)
        print(f"logical_messages={logical} publish_attempts={attempts}")
    except (RuntimeError, OSError) as exc:
        raise RuntimeError(f"{exc}; attempted={attempts} confirmed={confirmed} "
                           f"unconfirmed={attempts-confirmed} unattempted={planned-attempts}") from exc
    finally:
        if client:
            client.disconnect()
            client.loop_stop()


if __name__ == "__main__":
    main()
