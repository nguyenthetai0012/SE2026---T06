# APP-05 MQTT Simulator

Finite synthetic readings using the MVP MQTT contract. The baseline is accepted in part; Sương and Ngọc have not confirmed their parts. The simulator selects enabled devices only. The Backend decision in Issue #37 is to reject readings from disabled devices with the internal code `DEVICE_DISABLED`; the implementation from PR #48 is included in the worker branch of PR #41, which has not yet been merged into `main`. Re-enabling and queued-message behavior remains an MVP limitation, not a finalized policy; see PR #41 and Issue #37.

## Setup

Run at the repository root with Python 3.12 and an isolated virtual environment:

```sh
python -m venv .venv
# activate .venv using your shell
python -m pip install -r src/simulator/requirements.txt
python -m src.simulator.simulator --mode normal --cycles 1 --seed 42 --dry-run
python -m unittest discover -s tests/integration/simulator -v
```

Start a trusted local MQTT 3.1.1 broker separately. Set `MQTT_HOST` and `MQTT_PORT` as needed; `MQTT_USERNAME` and `MQTT_PASSWORD` are optional environment variables and must not be committed. This local demo client does not configure TLS. Publish QoS 1 without retain; failure to obtain an acknowledgement within 10 seconds fails the run. A successful publish confirms broker acknowledgement, not worker ingestion.

```sh
python -m src.simulator.simulator --mode normal --cycles 2 --seed 42
python -m src.simulator.simulator --mode duplicate --cycles 1 --seed 42
python -m src.simulator.simulator --mode invalid --cycles 1 --seed 42
python -m src.simulator.simulator --mode late --cycles 1 --seed 42
python -m src.simulator.simulator --mode out-of-order --cycles 2 --seed 42
python -m src.simulator.simulator --mode offline --cycles 5 --seed 42
python -m src.simulator.simulator --mode load --cycles 10 --devices 3 --rate 5 --seed 42
```

`--cycles` is required and limits execution; live non-load mode schedules one batch per minute so offline omits A-02 for three complete periods before resuming. Load rate limits publish attempts per second and `--devices` selects a prefix of enabled registry devices, up to registry size; it does not create unregistered devices. Stop manually with Ctrl+C if needed. Duplicate publishes the exact same topic and bytes twice. Invalid rotates missing value, string value, invalid timestamp, unknown device, wrong topic and oversized payload. The unknown-device case uses a matching topic and payload ID absent from the full registry, including disabled devices; the wrong-topic case is separate. Late subtracts one hour; out-of-order sends the second interval before the first. Test each scenario with an isolated dataset to avoid existing readings or overlapping intervals.

Default registry is `src/backend/seed/registry.json`; `--registry` accepts the same JSON shape. Only enabled devices with 60-second periods are currently supported. For reproducible payloads, retain both `--seed` and `--start` (UTC minute ending in Z), for example `--start 2026-10-27T00:00:00Z`; the last event must not be in the future. Without `--start`, dry-run and load choose a historical window ending in the current UTC minute. Paced publishing anchors its first event to the UTC minute after connect returns and the network loop starts (no explicit CONNACK wait). Out-of-order sends that minute first and the preceding minute second. Late subtracts one hour. Monotonic 60-second deadlines include publish and ACK time. Starting another publish at or after the slot end, completing an ACK strictly after it, a wall-clock discontinuity of at least one minute observed before publish, or a future event stops the run. Failure diagnostics distinguish broker-confirmed, unconfirmed and unattempted publishes. Producer checks assume synchronized clocks. Historical starts may legitimately be classified as late. IDs derive from seed, timestamp, device and metric; rerun the same dataset with the same arguments to preserve payloads and IDs. Use a new seed and non-overlapping times for new datasets. `logical_messages` and `publish_attempts` are separate; invalid messages count as logical generated messages, not accepted readings.

Broker, worker, database, API and Dashboard end-to-end verification is not claimed by the dry run or tests. Coordinate with Tài on PR #41, An on simulator scenarios/registry, and Ngọc on broker and load tests (#39).

A realtime slot opens every 60 monotonic seconds. Its last ACK may complete exactly at the slot end. At that instant any unsent messages of the old slot cause a failure before another publish. A late ACK fails even the final batch, with broker confirmations retained in the counters. Deadline errors report overtime in seconds (zero at the boundary). Adjacent batches may publish close together after slow generation; slots run sequentially without replay or re-anchoring. With explicit `--start`, live non-load mode instead sleeps 60 seconds between historical batches. The producer checks its local UTC clock and does not wait separately for CONNACK or verify the Worker clock.
