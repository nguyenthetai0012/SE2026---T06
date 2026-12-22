# Local Development and QA Infrastructure

## 1. Scope and current status

This guide describes the local QA infrastructure and the current verification evidence available in this repository.

The main Docker Compose configuration provides:

- PostgreSQL 16 for local QA.
- Eclipse Mosquitto 2 for local MQTT testing.
- An optional Backend QA overlay with a disposable PostgreSQL database and Backend QA runner.

The main Compose configuration does not start the complete application stack. The API, ingestion worker, migration, seed, frontend, and simulator are not configured as services in the main Compose file.

However, individual application components and an integration pipeline have been tested outside the main Compose stack. Section 12 records the exact revisions, test environments, results, and remaining limitations.

Implementation step 1D remains partial. A reproducible clean-checkout application stack and browser-based Dashboard verification are still outstanding and tracked in Issues #22 and #39.

The proposed service names are documented in `docs/tasks/mvp-implementation.md`. Future implementation must remain aligned with that document.

## 2. Prerequisites

Install and make available:

- Docker Desktop with Docker Compose v2.
- Python 3.
- Git.

Run commands from the repository root.

Use `tools/scripts/dev.py` for the commands below: it explicitly passes the root `.env` to Compose. If invoking Compose directly, specify the env file:

```sh
docker compose --env-file .env -f infrastructure/docker/compose.yml config --quiet
```

The example `.env.example` lists application settings as commented examples; they do not start or configure services absent from this Compose file.

## 3. Initialize local QA configuration

Create the local environment file:

```powershell
python3 tools/scripts/dev.py init
```

This creates `.env` with a randomly generated PostgreSQL password and the default MQTT port if the file does not already exist.

The script preserves an existing `.env` file. Do not commit `.env` or share its secret values.

## 4. Validate and start infrastructure

Validate the Compose configuration:

```powershell
python3 tools/scripts/dev.py config
```

Start PostgreSQL and Mosquitto:

```powershell
python3 tools/scripts/dev.py up
```

Check service status:

```powershell
python3 tools/scripts/dev.py status
```

The current Compose services are:

| Service | Purpose |
|---|---|
| `db` | PostgreSQL QA database |
| `mqtt` | Local Mosquitto MQTT broker |

PostgreSQL is not published to a host port by default. Containers communicate with it through `db:5432`.

The MQTT broker is published to `127.0.0.1` using `MQTT_PORT`, which defaults to `1883`.

## 5. Run infrastructure smoke checks

Run:

```powershell
python3 tools/scripts/dev.py smoke
```

The smoke check verifies:

- PostgreSQL responds to `SELECT 1`.
- Mosquitto supports a local MQTT publish/subscribe round trip.

A successful result only demonstrates infrastructure connectivity. It does not prove that the Backend, ingestion worker, simulator, API, or frontend works.

## 6. Stop local infrastructure

Run:

```powershell
python3 tools/scripts/dev.py down
```

This stops the Compose services while retaining their named volumes.

Do not use `docker compose down -v` unless intentionally deleting persistent local data.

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

The proposed integration architecture in `docs/tasks/mvp-implementation.md` describes the intended services:

`db`, `mqtt`, `migrate`, `seed`, `api`, `worker`, `frontend`, and `simulator`.

Only `db` and `mqtt` are available in the main QA Compose configuration. The optional Backend QA overlay adds `db-test` and `backend-qa` for isolated Backend testing.

The Simulator-to-MQTT-to-Worker-to-PostgreSQL-to-API pipeline has been exercised in a separate disposable live QA environment. This does not mean that all application components are available as services in the main Compose configuration.

The following work remains:

- Add and document a reproducible application-stack startup workflow.
- Repeat the reviewed Simulator timing and pipeline checks on the final integrated revision.
- Verify the API through a separately running HTTP server.
- Verify that the browser-based Dashboard displays data originating from the MQTT pipeline.
- Repeat integration QA on the final agreed integrated revision.
- Have another team member reproduce the documented workflow from a clean checkout.

Do not claim full end-to-end or production load-test completion until the corresponding tests have actually been executed and their evidence recorded.

## 10. Verification status

The following table distinguishes infrastructure checks, component-level CI, live integration evidence, and remaining end-to-end work.

| Component | Current status | Evidence / limitation |
|---|---|---|
| PostgreSQL QA | Verified | Local QA smoke check |
| MQTT broker | Verified | Local publish/subscribe smoke check |
| Backend Docker QA | Verified | Run `50493093492`, revision `857d1fa`; 83 tests passed |
| Worker | Verified by CI | Worker revision `df49edd`, Worker CI run #6; 166 tests passed |
| Simulator | Partially verified | 15 Simulator unit tests passed at `0911cc0`, including the reviewed P2 timestamp and deadline regressions |
| Simulator live pipeline | Verified on test revision | `136625c`; live normal, invalid, duplicate, late, out-of-order and offline/recovery scenarios passed |
| Bounded integration load | Verified on test revision | 60 messages accepted and persisted; approximately 4.65 readings/second under profiling |
| Frontend CI | Verified by CI | Frontend CI run #62 passed |
| Browser-based Dashboard | Not verified | Real browser flow using data originating from MQTT has not been demonstrated |
| Full application-stack startup | Not verified | Main Compose configuration does not provide all application services |
| Final integrated E2E | Pending | Must be repeated on the final agreed revision and reproduced by another team member |

Do not interpret infrastructure smoke-test success or component-level CI as proof of complete application integration.

The exact revisions, environments, commands, and limitations are recorded in Section 12. Update this table only when corresponding evidence is available.

## 11. Related documentation

- [MVP system architecture](mvp-system.md)
- [MVP implementation guide](../tasks/mvp-implementation.md)
- [MVP baseline](../decisions/mvp-baseline.md)

## 12. Integration and bounded load plan (Issues #22 and #39)

This section records the current integration evidence and the remaining verification limits. Evidence is tied to the exact commit and environment where it was produced; results from different branches or commits must not be treated as one end-to-end run.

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

- QA #35, Worker #41, Simulator #46 and Worker safety net #56 have merged into main. The reviewed Simulator P2 fix is integrated. Worker #56 reports database and unexpected failures separately. CI on `0911cc0` predates synchronization with #35 and #56.
- The live integration tests use FastAPI TestClient. A separately running HTTP server and real browser-based Dashboard flow have not yet been verified.
- The full Backend suite of 189 tests was collected but not executed as part of this review.
- Final QA must be repeated against the exact integrated revision with the merged QA infrastructure and Worker safety net. Verify the opt-in realtime offline/recovery scenario (`APP05_LIVE_OFFLINE=1`) separately in an isolated environment.
- Issue #39 and Issue #22 should remain open until the final integrated flow and Dashboard evidence are reproducible by another team member.
