# Local Development and QA Infrastructure

## 1. Scope and current status

This guide describes the local development and QA infrastructure for the integrated application stack.

The main Docker Compose configuration provides the following services:

- `db`: PostgreSQL 16.
- `mqtt`: Eclipse Mosquitto 2.
- `migrate`: runs database migrations.
- `seed`: initializes building and device registry data.
- `backend`: FastAPI application.
- `worker`: MQTT ingestion worker.
- `simulator`: publishes simulated device readings.
- `frontend`: frontend application served through Nginx.

The `seed` and `simulator` services use the `tools` Compose profile and are run explicitly. The `migrate` service runs automatically before the Backend and Worker start.

The frontend is exposed at `http://localhost:8080`. Nginx serves the frontend and proxies API requests to the Backend.

A successful `dev.py up` starts the long-running application services but does not seed the database or run the Simulator. For a usable local demo, follow the sequence:

`init → config → up → seed → simulator`

Section 12 retains historical integration and bounded-load evidence. Those results apply only to their recorded revisions and environments; they must not be interpreted as evidence for the current Compose revision.

## 2. Prerequisites

Install and make available:

- Docker Desktop with Docker Compose v2.
- Python 3.
- Git.

Run commands from the repository root using PowerShell or a compatible terminal.

Use `tools/scripts/dev.py` for the commands below. It explicitly passes the root `.env` file to Compose.

If invoking Compose directly, specify the environment file:

```powershell
docker compose --env-file .env -f infrastructure/docker/compose.yml config --quiet
```

Do not commit `.env` or share its secret values.

## 3. Initialize local configuration

Create the local environment file:

```powershell
python tools/scripts/dev.py init
```

This creates `.env` with a randomly generated PostgreSQL password and the default MQTT port if the file does not already exist.

The script preserves an existing `.env` file. It does not overwrite existing configuration.

## 4. Validate and start the application stack

Validate the Compose configuration:

```powershell
python tools/scripts/dev.py config
```

Start the long-running services:

```powershell
python tools/scripts/dev.py up
```

The `up` command builds and starts:

- PostgreSQL (`db`)
- Mosquitto (`mqtt`)
- Backend (`backend`)
- Worker (`worker`)
- Frontend (`frontend`)

The migration service runs automatically as a dependency before Backend and Worker startup.

Check service status:

```powershell
python tools/scripts/dev.py status
```

The `seed` and `simulator` services are not started by `up`; run them explicitly as described in Section 5.

PostgreSQL is not published to a host port by default. Containers communicate with it through `db:5432`.

The MQTT broker is published to `127.0.0.1` using `MQTT_PORT`, which defaults to `1883`.

If port `1883` is already taken on the host (for example by a local Mosquitto service on Windows), set `MQTT_PORT=1884` in `.env` before `up`. This changes only the host port; the Simulator and Worker inside Compose still connect to `mqtt:1883`.

The frontend is available at:

`http://localhost:8080`

The Backend listens on port `8000` inside its container. API requests are accessed through the frontend's Nginx proxy at `http://localhost:8080/api/v1/`.

## 5. Seed data and run the Simulator

After the application stack is healthy, initialize the building and device registry:

```powershell
python tools/scripts/dev.py seed
```

**Important:** the seed operation may update building/device names and enabled flags. Review the effect before running it against a database containing local data.

Run one normal Simulator cycle:

```powershell
python tools/scripts/dev.py simulator --mode normal --cycles 1
```

The Simulator publishes readings to MQTT. The Worker consumes messages and persists accepted readings in PostgreSQL.

The following endpoints can be used to inspect the application through the frontend proxy:

- Readiness: `http://localhost:8080/api/v1/health/ready`
- Device registry: `http://localhost:8080/api/v1/devices`
- Alerts: `http://localhost:8080/api/v1/alerts`

To query readings, use a device ID returned by the device endpoint and provide valid `start` and `end` timestamps, with `start` earlier than `end`:

`http://localhost:8080/api/v1/devices/{device_id}/readings?metric={metric}&start={start_timestamp}&end={end_timestamp}`

Replace the placeholders with actual values; do not assume a device ID exists before checking the registry.

The readiness endpoint verifies Backend readiness, including database connectivity. It does not independently prove that the Worker is healthy or that the full ingestion pipeline is functioning. The Worker has its own Compose health check: it is healthy only while subscribed to the broker and able to write to the database (`python tools/scripts/dev.py status`).

## 6. Stop the local application stack

Run:

```powershell
python tools/scripts/dev.py down
```

This stops the Compose services while retaining their named volumes.

A clean Git checkout does not necessarily mean an empty database: existing named volumes may retain data from previous runs.

Do not use `docker compose down -v` unless intentionally deleting persistent local data. Do not remove existing volumes as part of routine verification.

## 7. Optional Backend QA workflow

The repository includes an optional Backend QA configuration:

- `infrastructure/docker/compose.backend-qa.yml`
- `infrastructure/docker/Dockerfile.backend-qa`
- `infrastructure/docker/run_backend_qa.py`
- `.github/workflows/qa.yml`

With Backend in the checkout, run from the repository root:

```sh
python tools/scripts/dev.py init
python tools/scripts/backend_qa.py
```

The runner requires Docker Compose, builds the QA image directly from `infrastructure/docker/Dockerfile.backend-qa`, then runs the `backend-qa` Compose service without the `--build` option. This avoids Compose's build operation, which can fail with an additional-privileges error when the checkout is under Windows OneDrive.

The QA image includes Mosquitto. The test fixture starts its own broker on loopback; the overlay requires the broker so missing Mosquitto fails the test. The runner copies both Simulator and Backend sources.

It creates a disposable `app05_test` database and runs the real Backend migration, registry seed and API integration tests. The tests drop the test schema: never point them at a shared or production database.

Reports go to `build/qa/`; they are local output and must not be committed.

The QA workflow runs the same job on pull requests and main, uploads its reports, and supports manual dispatch. The separate frontend workflow tests the UI; neither smoke job is a full-system test.

A successful infrastructure smoke check is not a substitute for this Backend QA job.

## 8. MQTT security limitation

The current local Mosquitto configuration uses:

```conf
allow_anonymous true
```

This is a known limitation intended only for a trusted local demo environment.

The Compose host port is bound to `127.0.0.1`, but anonymous access does not provide authentication or topic-level authorization.

Do not expose this broker to an untrusted network or public deployment. Authentication, ACLs, and TLS must be designed and configured before remote exposure.

## 9. Current limitations and future integration

The main Compose configuration now defines the integrated application services:

`db`, `mqtt`, `migrate`, `seed`, `backend`, `worker`, `frontend`, and `simulator`.

The `seed` and `simulator` services are optional one-shot tools under the `tools` profile. They are not started by the regular `dev.py up` command.

The Backend is exposed to the frontend through the Nginx reverse proxy. The frontend is published at `http://localhost:8080`; the Backend listens internally on port `8000`.

The current local workflow is:

1. Initialize local configuration with `python tools/scripts/dev.py init`.
2. Validate Compose with `python tools/scripts/dev.py config`.
3. Start the long-running stack with `python tools/scripts/dev.py up`.
4. Initialize registry data with `python tools/scripts/dev.py seed`.
5. Publish test readings with `python tools/scripts/dev.py simulator --mode normal --cycles 1`.
6. Verify the API through `http://localhost:8080/api/v1/`.

The following limitations remain:

- `dev.py up` does not automatically seed registry data or start the Simulator.
- Existing named volumes may retain database state between runs. A clean checkout alone does not guarantee an empty database.
- The Backend readiness check verifies Backend/database readiness; Worker health is reported separately by its own Compose health check.
- The infrastructure smoke check verifies PostgreSQL and MQTT connectivity only. It does not prove successful end-to-end ingestion.
- Browser-based Dashboard verification using data generated through the complete Compose pipeline must be recorded separately.
- Simulator P2 deadline-boundary fix is addressed in PR #46 (ca73b6c), with regression tests covering slot expiry, late ACKs and clock guards.
- The integrated workflow should be reproduced by another team member from a clean environment.

Do not claim full end-to-end, browser-based, or production load-test completion until the corresponding tests have actually been executed and their evidence recorded.

## 10. Verification status

The following table distinguishes historical component-level evidence from verification that must be performed on the current integrated Compose revision.

| Component | Current status | Evidence / limitation |
|---|---|---|
| PostgreSQL QA | Verified historically | Local QA smoke check |
| MQTT broker | Verified historically | Local publish/subscribe smoke check |
| Backend Docker QA | Verified | Run `50493093492`, revision `857d1fa`; 83 tests passed |
| Worker | Verified by CI | Worker revision `df49edd`, Worker CI run #6; 166 tests passed |
| Simulator | Partially verified | 15 Simulator unit tests passed at `0911cc0`, including the reviewed P2 timestamp and deadline regressions |
| Simulator live pipeline | Verified on test revision | `136625c`; live normal, invalid, duplicate, late, out-of-order and offline/recovery scenarios passed |
| Bounded integration load | Verified on test revision | 60 messages accepted and persisted; approximately 4.65 readings/second under profiling |
| Frontend CI | Verified by CI | Frontend CI run #62 passed |
| Compose application-stack startup | Verified locally | `python tools/scripts/dev.py up` succeeded; db, mqtt, backend, worker and frontend started; migration completed |
| Seed through Compose | Verified on a fresh database | Isolated project `app05-fresh`; seed inserted 2 buildings and 3 devices, with no updates or unchanged records |
| API through frontend proxy | Verified locally | Readiness, device registry and six readings queried through `http://localhost:8080` |
| Browser-based Dashboard | Verified on 25/12 | Playwright against Nginx with MQTT-originated data ([acceptance run at `7a3415e`](https://github.com/nguyenthetai0012/SE2026---T06/actions/runs/51755528352)); four screens also viewed manually in the [Windows reproduction at `19c6c04`](https://github.com/nguyenthetai0012/SE2026---T06/issues/22#issuecomment-8063683574) |
| Integrated E2E | Verified on the listed revisions | [acceptance run at `7a3415e`](https://github.com/nguyenthetai0012/SE2026---T06/actions/runs/51755528352): 6 then 20 readings, 3 alerts, A-02 offline then online; [Windows reproduction at `19c6c04`](https://github.com/nguyenthetai0012/SE2026---T06/issues/22#issuecomment-8063683574): reproduced by the team lead with AI assistance. No separate reproduction by a second team member is recorded, and later commits are not covered by these two runs |

### 10.1. Compose verification on the working tree of 2026-12-24 (historical)

> Historical record. The browser verification listed as outstanding below was completed on 25/12; see the table above.

- `python tools/scripts/dev.py up` completed successfully. PostgreSQL and MQTT became healthy; migration completed; Backend, Worker and Frontend started.
- `python tools/scripts/dev.py simulator --mode normal --cycles 1` completed successfully with 3 devices, 6 logical messages and 6 publish attempts.
- After stopping the duplicate Windows-host Worker process, the Docker Worker reconnected to MQTT using client ID `app05-worker`. A subsequent broker-log check over the last 30 seconds returned no matching duplicate-client messages.
- The API was queried through the frontend Nginx proxy at `http://localhost:8080`. All six device/metric combinations returned one reading each: A-01, A-02 and B-01 for `power_kw` and `energy_kwh`.
- This verification used an existing database containing registry records. The seed command was not rerun, so this is not evidence of a fresh-database `init → up → seed` workflow.
- Browser-based Dashboard verification remains outstanding.

### Fresh isolated Compose verification — 2026-12-24 (historical)

> Historical record. The browser verification listed as outstanding below was completed on 25/12; see the table above.

A separate Compose project named `app05-fresh` was started with newly created PostgreSQL and MQTT volumes.

- PostgreSQL and MQTT became healthy; database migration completed.
- Seed inserted buildings `BLD-A`, `BLD-B` and devices `A-01`, `A-02`, `B-01`; no records were updated or left unchanged.
- Backend readiness returned `ready`.
- Simulator normal mode completed one cycle: 3 devices, 6 logical messages and 6 publish attempts.
- Worker connected to MQTT and subscribed to `campus/v1/+/+/readings`.
- Devices API through Nginx returned all 3 seeded devices.
- Readings API through Nginx returned 6 readings: `power_kw` and `energy_kwh` for each device.
- All 6 readings had `is_late=false` and `is_out_of_order=false`.

This verifies the fresh-database Compose data flow through Simulator, MQTT, Worker, PostgreSQL, Backend API and Nginx. Browser-based Dashboard verification remains outstanding.

Do not interpret infrastructure smoke-test success or component-level CI as proof of complete application integration.

The exact historical revisions, environments, commands, and limitations are recorded in Section 12. Update this table only when corresponding evidence is available.

## 11. Related documentation

- [MVP system architecture](mvp-system.md)
- [MVP implementation guide](../tasks/mvp-implementation.md)
- [MVP baseline](../decisions/mvp-baseline.md)

## 12. Integration and bounded load plan (Issues #22 and #39)

This section records historical integration evidence and the remaining verification limits. Evidence is tied to the exact commit and environment where it was produced; results from different branches or commits must not be treated as one end-to-end run. The historical results below are not evidence that the current PR #57 Compose revision has passed the same tests.

### 12.1. Verified evidence

| Component / scope | Revision or run | Result | Limitations |
|---|---|---|---|
| Backend QA workflow | `feat/ngoc-qa-devops`, `857d1fa`; run `50493093492` | PASS: 83 tests, 0 failures, 0 errors, 0 skipped | Backend migration/API QA; not full Simulator-to-Dashboard E2E |
| Worker CI | Worker revision `df49edd`, run #6 | PASS: 166 tests, including 5 live MQTT tests | CI evidence for the Worker revision |
| Simulator local checks | An's Windows 10 / Python 3.12.10 environment | 6/6 unit tests and 7/7 dry-run checks passed | Actual broker publish/ACK and subscriber receive were not verified on An's machine |
| Integration branch | `a77d572`, QA run #15 | PASS: 173 backend/pipeline tests; Frontend CI run #62 passed | API assertions use FastAPI TestClient, not a separately running HTTP server or browser |
| Live integration QA | `136625c`, based on `a77d572` | PASS: 24 tests (20 helper tests and 4 live tests) using disposable PostgreSQL and isolated Mosquitto | Evidence applies to this test revision; Windows process termination leaves final worker statistics and `db_failures` unavailable |

### 12.2. Live scenario coverage on `136625c`

The live integration tests exercised the following scenarios through Simulator, MQTT, Worker, PostgreSQL and API assertions:

| Scenario | Result |
|---|---|
| Normal readings | PASS |
| Invalid payloads and validation rejection | PASS |
| Duplicate messages | PASS |
| Late readings | PASS |
| Out-of-order readings | PASS |
| Offline and recovery behavior | PASS |

The test environment used a disposable `app05_test` database and an isolated Mosquitto broker. The test cleanup removed the test schema. Never point destructive integration fixtures at a shared, staging, or production database.

### 12.3. Bounded load evidence

The bounded load test on `136625c` reported:

- 60 messages published and accepted.
- 60 readings persisted.
- 5 alerts generated.
- 60 publisher acknowledgements.
- Configured publishing rate: 5 messages/second.
- Measured processing rate: approximately 4.65 readings/second.
- Measured elapsed time: approximately 12.9 seconds.

The measured rate was collected while Python profiling was enabled. It is test evidence only, not a production throughput benchmark or an SLA.

### 12.4. Remaining verification

- QA #35, Worker #41, Simulator #46, Worker safety net #56 and the pipeline tests from #47 have merged into main.
- The live integration tests use FastAPI TestClient. The HTTP path through Nginx is exercised separately by the Compose data-flow step in the QA workflow.
- Update 25/12: a browser-based Dashboard flow with MQTT data, including offline and recovery, is recorded in the [acceptance run at `7a3415e`](https://github.com/nguyenthetai0012/SE2026---T06/actions/runs/51755528352).
- No separate run of the opt-in pytest offline/recovery scenario (`APP05_LIVE_OFFLINE=1`) on the current main is recorded here. Offline and recovery behavior is covered by the acceptance run above.
- Update 25/12: a second reproduction of the integrated flow on a clean clone was recorded on [Issue #22](https://github.com/nguyenthetai0012/SE2026---T06/issues/22#issuecomment-8063683574).
