"""Simulator CLI -> Mosquitto -> worker -> PostgreSQL -> FastAPI TestClient."""
import ast
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from unittest.mock import MagicMock, Mock

import pytest
from sqlalchemy import text

from test_worker_live_mqtt import BACKEND, broker, worker  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]
LOAD_START = '2026-10-27T00:00:00Z'
DEVICES = {'A-01': 'BLD-A', 'A-02': 'BLD-A', 'B-01': 'BLD-B'}
REJECTIONS = ('MISSING_FIELD', 'INVALID_VALUE', 'INVALID_TIMESTAMP',
              'UNKNOWN_DEVICE', 'TOPIC_MISMATCH', 'PAYLOAD_TOO_LARGE')


def command(port, mode, start, cycles=1, devices=1):
    args = [sys.executable, '-m', 'src.simulator.simulator', '--host', '127.0.0.1',
            '--port', str(port), '--mode', mode, '--cycles', str(cycles),
            '--devices', str(devices), '--seed', '42']
    if start:
        args.extend(['--start', start])
    if mode == 'load':
        args.extend(['--rate', '5'])
    return args


# Test-only observer in the child process. No replacement of handle(), Stats or
# Paho. At this revision on_message calls handle then manual ack synchronously
# on one network thread. Only publish a snapshot after BOTH have returned.
OBSERVER = """
import json, threading
from paho.mqtt.client import Client, MQTT_ERR_SUCCESS
from worker import consumer

print('PIPELINE_SUPPORTS_UNEXPECTED ' + str(int(hasattr(consumer.Stats(), 'unexpected_failures'))), flush=True)
pending = threading.local()
def observe(frame, event, result):
    if event != 'return':
        return
    if frame.f_code is Client._handle_suback.__code__:
        # Paho 2.1.0, MQTT 3.1.1: wait for the single QoS 1 subscription.
        if frame.f_locals.get('granted_qos') == (1,):
            print('PIPELINE_READY', flush=True)
        else:
            print('PIPELINE_ERROR subscription', flush=True)
    elif frame.f_code is consumer.handle.__code__:
        pending.stats = frame.f_locals['stats'] if result is True else None
        if result is not True:
            print('PIPELINE_ERROR handle', flush=True)
    elif frame.f_code is Client.ack.__code__:
        stats = getattr(pending, 'stats', None)
        pending.stats = None
        if stats is None or result != MQTT_ERR_SUCCESS:
            print('PIPELINE_ERROR ack', flush=True)
        else:
            print('PIPELINE_STATS ' + json.dumps({
                'counts': dict(stats.counts),
                'db_failures': stats.db_failures,
                'unexpected_failures': getattr(stats, 'unexpected_failures', None),
            }), flush=True)

threading.setprofile(observe)
"""

# Popen.terminate() on Windows uses exit code 1, indistinguishable from
# an unhandled Python exception. Use a dedicated code on our own process handle.
WINDOWS_STOP = 0x41505005
FINAL = 'kết thúc; thống kê: '


def healthy_log(log):
    if re.search(r'PIPELINE_ERROR|Traceback \(most recent call last\)|Exception in thread|'
                 r'Fatal Python error| ERROR worker | CRITICAL worker ', log):
        pytest.fail('Worker error, callback failure or crash detected (log withheld)')


def evidence(log):
    healthy_log(log)
    stats, _ = observer_statistics(log)
    counts = stats['counts'] if stats is not None else {}
    rejects = Counter(re.findall(r' WARNING worker reject ([A-Z_]+) topic=', log))
    return counts, rejects


def validate_statistics(stats, *, unexpected_supported):
    # Failure counters count attempts/errors, never unique messages.
    if (not isinstance(stats, dict)
            or set(stats) != {'counts', 'db_failures', 'unexpected_failures'}):
        pytest.fail('Missing or malformed worker statistics fields')
    counts = stats['counts']
    if (not isinstance(counts, dict)
            or any(not isinstance(key, str) or key in ('db_failures', 'unexpected_failures')
                   or type(n) is not int or n < 0 for key, n in counts.items())):
        pytest.fail('Malformed worker message counts')
    for name in ('db_failures', 'unexpected_failures'):
        value = stats[name]
        if name == 'unexpected_failures' and value is None and not unexpected_supported:
            continue  # Legacy Worker: unavailable, not a measured zero.
        if type(value) is not int or value < 0:
            pytest.fail(f'Missing or malformed {name}')
        if value != 0:
            pytest.fail(f'Worker {name} != 0')
    return stats


def observer_statistics(log):
    supports = 'PIPELINE_SUPPORTS_UNEXPECTED 1' in log.splitlines()
    latest = None
    for record in re.findall(r'^PIPELINE_STATS (.*)$', log, re.M):
        try:
            stats = json.loads(record)
        except (ValueError, TypeError):
            pytest.fail('Malformed observer statistics', pytrace=False)
        # A concrete observation also establishes support, even without startup output.
        if isinstance(stats, dict) and stats.get('unexpected_failures') is not None:
            supports = True
        latest = validate_statistics(stats, unexpected_supported=supports)
    return latest, supports


def failure_report(stats):
    return ' '.join(f'{name}={stats[name] if stats is not None and stats[name] is not None else "N/A"}'
                    for name in ('db_failures', 'unexpected_failures'))


def check_final(log, expected, *, windows, requested, exit_code):
    healthy_log(log)
    _, unexpected_supported = observer_statistics(log)
    forced = windows and requested and exit_code == WINDOWS_STOP
    if not requested or (not forced and exit_code != 0):
        pytest.fail(f'Unexpected worker stop: requested={requested}, exit={exit_code}')
    lines = [line for line in log.splitlines()
             if ' INFO worker ' in line and any(
                 tag in line for tag in ('kết thúc', 'thống kê', 'db_failures', 'unexpected_failures'))]
    if not lines and forced:
        print('Final statistics N/A (confirmed Windows termination); ' + failure_report(None))
        return None
    if len(lines) != 1:
        pytest.fail('Missing or repeated final worker statistics')
    match = re.fullmatch(r'.* INFO worker ' + re.escape(FINAL)
                         + r'(\{.*\}), db_failures=([0-9]+)(?:, unexpected_failures=([0-9]+))?', lines[0])
    if not match:
        pytest.fail('Malformed final worker statistics')
    try:
        counts = ast.literal_eval(match[1])
    except (SyntaxError, ValueError, TypeError):
        pytest.fail('Malformed final worker counters', pytrace=False)
    stats = validate_statistics({
        'counts': counts, 'db_failures': int(match[2]),
        'unexpected_failures': int(match[3]) if match[3] is not None else None,
    }, unexpected_supported=unexpected_supported)
    if counts != expected:
        pytest.fail('Final worker message counts differ from expected counts')
    print(f'Final counts={counts} ' + failure_report(stats))
    return stats


def wait_until(worker, name, probe, timeout, expected=None):
    start = time.monotonic()
    deadline = start + timeout
    actual = rejects = None
    while True:
        code = worker.proc.poll()
        now = time.monotonic()
        if code is not None or now >= deadline:
            reason = 'worker exited' if code is not None else 'deadline exceeded'
            pytest.fail(f'{name}: {reason}, exit={code}, elapsed={now-start:.2f}s, '
                        f'readings expected={expected} actual={actual}, rejects={rejects}')
        done, actual, rejects = probe()
        if done and worker.proc.poll() is None and time.monotonic() < deadline:
            return
        time.sleep(min(0.1, max(0, deadline - time.monotonic())))


@pytest.fixture
def observed(worker):
    # Reuse the fixture's disposable DB, MQTT client ID and cleanup on failure.
    env = {**worker.env, 'PYTHONIOENCODING': 'utf-8'}
    with worker.log_path.open('wb') as out:
        worker.proc = subprocess.Popen([sys.executable, '-c', OBSERVER + 'raise SystemExit(consumer.run())'], cwd=BACKEND,
                                       env=env, stdout=out, stderr=subprocess.STDOUT)

    def ready():
        log = worker.log_path.read_bytes().decode('utf-8', errors='replace')
        healthy_log(log)
        return 'PIPELINE_READY' in log, None, None

    wait_until(worker, 'subscribe', ready, 15)
    return worker


def simulate(args, logical, attempts, *, dry=False, worker=None):
    if dry:
        output = subprocess.run(args + ['--dry-run'], cwd=ROOT, capture_output=True,
                                text=True, timeout=90, check=True).stdout
    else:
        with subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True) as sim:
            try:
                output = finish_simulator(worker, sim, args[args.index('--mode') + 1])
            finally:
                if sim.poll() is None:
                    sim.kill()
    lines = output.splitlines()
    assert lines[-1] == f'logical_messages={logical} publish_attempts={attempts}'
    if dry:
        return [json.loads(line.split(' ', 1)[1]) for line in lines[1:-1]]


def finish_simulator(worker, sim, mode):
    # CLI output is bounded to a header + summary in live mode.
    wait_until(worker, mode + ' publisher', lambda: (sim.poll() is not None, None, None), 90)
    assert sim.returncode == 0, f'{mode} simulator exit={sim.returncode}'
    return sim.communicate(timeout=5)[0]


def drained(engine, worker, count, *, name, duplicates=0, invalid=False, timeout=30):
    expected = {'accepted': count}
    if duplicates:
        expected['duplicate'] = duplicates
    codes = Counter(REJECTIONS if invalid else ())
    expected.update({f'rejected:{code}': n for code, n in codes.items()})
    ids = set()

    def probe():
        log = worker.log_path.read_bytes().decode('utf-8', errors='replace')
        # A write may be in progress. Consume only newline-terminated records.
        counts, rejects = evidence(log.rpartition('\n')[0])
        with engine.connect() as conn:
            conn.execute(text("SET LOCAL statement_timeout = '2s'"))
            rows = list(conn.scalars(text('select message_id from readings')))
        ids.clear()
        ids.update(rows)
        done = len(rows) == len(ids) == count and counts == expected and rejects == codes
        return done, len(rows), sum(rejects.values())

    wait_until(worker, name, probe, timeout, count)
    return ids


def stop_and_check(worker, expected):
    proc = worker.proc
    if proc.poll() is not None:
        pytest.fail(f'Worker exited before stop, exit={proc.returncode}')
    windows = os.name == 'nt'
    if windows:
        # CPython on Windows: only the handle of the child we just checked.
        import _winapi
        _winapi.TerminateProcess(proc._handle, WINDOWS_STOP)
    else:
        proc.terminate()
    exit_code = proc.wait(timeout=10)
    print(f'Worker stop requested, exit={exit_code}')
    log = worker.log_path.read_bytes().decode('utf-8', errors='replace')
    counts, rejects = evidence(log)
    assert counts == expected
    assert rejects == Counter({k.split(':')[1]: n for k, n in expected.items() if k.startswith('rejected:')})
    print(f'Observed worker classifications={counts}')
    observed_stats, _ = observer_statistics(log)
    print('Observed failure counters (after last successful ACK): ' + failure_report(observed_stats))
    return check_final(log, expected, windows=windows, requested=True, exit_code=exit_code)


# Helper regressions: these do not request the live worker, broker or DB fixtures.
def stats_record(counts, db_failures=0, unexpected_failures=None):
    return 'PIPELINE_STATS ' + json.dumps({
        'counts': counts, 'db_failures': db_failures, 'unexpected_failures': unexpected_failures,
    }) + '\n'


def test_helper_early_exit():
    proc = Mock()
    proc.poll.side_effect = [None, 17]
    with pytest.raises(pytest.fail.Exception, match='worker exited, exit=17'):
        wait_until(Mock(proc=proc), 'early', lambda: (False, 2, 1), 30, 4)


@pytest.mark.parametrize('missing', ['reading', 'reject', 'duplicate', 'unique_id', 'none'])
def test_helper_processing_evidence(tmp_path, missing):
    fake = Mock(log_path=tmp_path / 'observed.log')
    fake.proc.poll.return_value = None
    counts = {'accepted': 2, 'duplicate': 2, **{f'rejected:{code}': 1 for code in REJECTIONS}}
    if missing == 'duplicate':
        counts['duplicate'] = 1
    codes = REJECTIONS[:-1] if missing == 'reject' else REJECTIONS
    fake.log_path.write_text(stats_record(counts, unexpected_failures=0) + ''.join(
        f' WARNING worker reject {code} topic=test\n' for code in codes), encoding='utf-8')
    engine = MagicMock()
    rows = {'reading': ['a'], 'unique_id': ['a', 'a']}.get(missing, ['a', 'b'])
    engine.connect.return_value.__enter__.return_value.scalars.return_value = rows
    if missing == 'none':
        assert drained(engine, fake, 2, name='complete', duplicates=2, invalid=True) == {'a', 'b'}
        return
    with pytest.raises(pytest.fail.Exception, match='deadline exceeded'):
        drained(engine, fake, 2, name=missing, duplicates=2, invalid=True, timeout=0.05)
    engine.connect.assert_called()


@pytest.mark.parametrize('modern', [False, True])
def test_helper_observer(modern):
    # Synthetic SUBACK and real validation rejection. Stub only the first PUBACK write.
    prefix = f"""
from worker import consumer
class FixtureStats(consumer.Stats):
    def __init__(self):
        super().__init__()
        if {modern!r}:
            self.unexpected_failures = 0
        elif hasattr(self, 'unexpected_failures'):
            del self.unexpected_failures
consumer.Stats = FixtureStats
"""
    code = prefix + OBSERVER + """
from unittest.mock import patch
from paho.mqtt.client import CallbackAPIVersion
def callback():
    c = Client(CallbackAPIVersion.VERSION2, manual_ack=True)
    c._in_packet['packet'] = bytes([0, 1, 1])
    c._handle_suback()
    stats = consumer.Stats()
    with patch.object(c, '_send_puback', return_value=MQTT_ERR_SUCCESS):
        assert consumer.handle(None, stats, 'test', b'{}', False)
        c.ack(1, 1)
    assert consumer.handle(None, stats, 'test', b'{}', False)
    assert c.ack(2, 1) != MQTT_ERR_SUCCESS
thread = threading.Thread(target=callback)
thread.start()
thread.join()
"""
    result = subprocess.run([sys.executable, '-c', code], cwd=BACKEND, capture_output=True,
                            timeout=15, check=True, text=True)
    assert 'Traceback' not in result.stderr
    assert result.stdout.splitlines() == [
        f'PIPELINE_SUPPORTS_UNEXPECTED {int(modern)}', 'PIPELINE_READY',
        stats_record({'rejected:MISSING_FIELD': 1}, unexpected_failures=0 if modern else None).strip(),
        'PIPELINE_ERROR ack',
    ]
    observed, supports = observer_statistics(result.stdout)
    assert supports is modern
    assert observed == {'counts': {'rejected:MISSING_FIELD': 1}, 'db_failures': 0,
                        'unexpected_failures': 0 if modern else None}


@pytest.mark.parametrize('windows', [False, True])
@pytest.mark.parametrize('modern', [False, True])
def test_helper_final_matches(windows, modern):
    log = (f'PIPELINE_SUPPORTS_UNEXPECTED {int(modern)}\n'
           + stats_record({'accepted': 2}, unexpected_failures=0 if modern else None)
           + ' INFO worker ' + FINAL + "{'accepted': 2}, db_failures=0"
           + (', unexpected_failures=0' if modern else ''))
    expected = {'accepted': 2}
    stats = check_final(log, expected, windows=windows, requested=True,
                        exit_code=WINDOWS_STOP if windows else 0)
    assert stats == {'counts': expected, 'db_failures': 0, 'unexpected_failures': 0 if modern else None}
    assert failure_report(stats) == f'db_failures=0 unexpected_failures={0 if modern else "N/A"}'
    assert evidence(log)[0] == expected
    assert sum(stats['counts'].values()) == 2


@pytest.mark.parametrize('suffix', [
    "{'accepted': 1}, db_failures=0", "{'accepted': 2}, db_failures=1",
    "{'accepted': 2}", '{broken}, db_failures=0', 'invalid',
    "{'accepted': -1}, db_failures=0", "{'accepted': True}, db_failures=0",
    "{'accepted': 2.0}, db_failures=0", "{'accepted': 2}, db_failures=-1",
    "{'accepted': 2}, db_failures=True", "{'accepted': 2}, db_failures=0.0",
    "{'accepted': 2}, unexpected_failures=0", "{'accepted': 2}, db_failures=",
    "{'accepted': 2}, db_failures=0, unexpected_failures=-1",
    "{'accepted': 2}, db_failures=0, unexpected_failures=False",
    "{'accepted': 2}, db_failures=0, unexpected_failures=0.0",
    "{'accepted': 2}, db_failures=0, unexpected_failures=",
    "{'accepted': 2, 'unexpected_failures': 0}, db_failures=0",
])
def test_helper_bad_final_even_on_windows(suffix):
    with pytest.raises(pytest.fail.Exception):
        check_final(' INFO worker ' + FINAL + suffix, {'accepted': 2},
                    windows=True, requested=True, exit_code=WINDOWS_STOP)


@pytest.mark.parametrize('support_log', [
    'PIPELINE_SUPPORTS_UNEXPECTED 1\n', stats_record({'accepted': 2}, unexpected_failures=0),
])
def test_helper_missing_supported_final_field(support_log):
    with pytest.raises(pytest.fail.Exception, match='Missing or malformed unexpected_failures'):
        check_final(support_log + ' INFO worker ' + FINAL + "{'accepted': 2}, db_failures=0",
                    {'accepted': 2}, windows=True, requested=True, exit_code=WINDOWS_STOP)


@pytest.mark.parametrize('name', ['db_failures', 'unexpected_failures'])
@pytest.mark.parametrize('value', [1, 7])
def test_helper_nonzero_failures(name, value):
    stats = {'counts': {'accepted': 2}, 'db_failures': 0, 'unexpected_failures': 0}
    stats[name] = value
    log = 'PIPELINE_STATS ' + json.dumps(stats) + '\n'
    # An earlier failing snapshot must not be hidden by a later zero snapshot.
    with pytest.raises(pytest.fail.Exception, match=name + ' != 0'):
        evidence(log + stats_record({'accepted': 2}, unexpected_failures=0))
    with pytest.raises(pytest.fail.Exception, match=name + ' != 0'):
        check_final(' INFO worker ' + FINAL + "{'accepted': 2}, "
                    + f'db_failures={stats["db_failures"]}, unexpected_failures={stats["unexpected_failures"]}',
                    {'accepted': 2}, windows=False, requested=True, exit_code=0)


@pytest.mark.parametrize('name', ['counts', 'db_failures', 'unexpected_failures'])
def test_helper_missing_observer_field(name):
    stats = {'counts': {'accepted': 2}, 'db_failures': 0, 'unexpected_failures': 0}
    del stats[name]
    with pytest.raises(pytest.fail.Exception, match='Missing or malformed worker statistics fields'):
        evidence('PIPELINE_STATS ' + json.dumps(stats) + '\n')


@pytest.mark.parametrize('name', ['db_failures', 'unexpected_failures'])
@pytest.mark.parametrize('value', [-1, True, 0.0, '0', None])
def test_helper_malformed_observer_counter(name, value):
    stats = {'counts': {'accepted': 2}, 'db_failures': 0, 'unexpected_failures': 0}
    stats[name] = value
    with pytest.raises(pytest.fail.Exception, match='Missing or malformed ' + name):
        evidence('PIPELINE_SUPPORTS_UNEXPECTED 1\nPIPELINE_STATS ' + json.dumps(stats) + '\n')


@pytest.mark.parametrize('record', [
    '', '{broken}', '[]', 'null',
    '{"counts": {"accepted": -1}, "db_failures": 0, "unexpected_failures": null}',
    '{"counts": {"accepted": true}, "db_failures": 0, "unexpected_failures": null}',
    '{"counts": {"db_failures": 0}, "db_failures": 0, "unexpected_failures": null}',
])
def test_helper_malformed_observer_statistics(record):
    with pytest.raises(pytest.fail.Exception):
        evidence('PIPELINE_STATS ' + record + '\n')


@pytest.mark.parametrize('windows,requested,code,log', [
    (False, True, 0, ''), (True, False, WINDOWS_STOP, ''), (True, True, 1, ''),
    (True, True, 0, ''), (True, True, WINDOWS_STOP, 'Exception in thread paho'),
])
def test_helper_missing_final_fails(windows, requested, code, log):
    with pytest.raises(pytest.fail.Exception):
        check_final(log, {}, windows=windows, requested=requested, exit_code=code)


def test_helper_child_stop(tmp_path):
    # Exercise the real platform stop path on a disposable child, without MQTT.
    path = tmp_path / 'worker.log'
    code = """
import signal, time
def finish(*args):
    print(" INFO worker " + FINAL + "{'accepted': 1}, db_failures=0, unexpected_failures=0", flush=True)
    raise SystemExit(0)
signal.signal(signal.SIGTERM, finish)
print('PIPELINE_SUPPORTS_UNEXPECTED 1', flush=True)
print(SNAPSHOT, flush=True)
time.sleep(15)
"""
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
    with path.open('wb') as out, subprocess.Popen(
            [sys.executable, '-c', f'FINAL = {FINAL!r}\nSNAPSHOT = '
             + repr(stats_record({'accepted': 1}, unexpected_failures=0).strip()) + '\n' + code],
            env=env, stdout=out) as child:
        try:
            fake = Mock(proc=child, log_path=path)
            wait_until(fake, 'child startup', lambda: (
                'PIPELINE_STATS ' in path.read_text(encoding='utf-8').rpartition('\n')[0], None, None), 5)
            final = stop_and_check(fake, {'accepted': 1})
            if os.name == 'nt':
                assert final is None  # Forced stop cannot collect the child's final counters.
            else:
                assert final == {'counts': {'accepted': 1}, 'db_failures': 0, 'unexpected_failures': 0}
        finally:
            if child.poll() is None:
                child.kill()


@pytest.mark.parametrize('observed', ['', stats_record({'accepted': 2}, unexpected_failures=0)])
def test_helper_confirmed_windows_termination(observed, capsys):
    assert check_final(observed, {'accepted': 2}, windows=True, requested=True, exit_code=WINDOWS_STOP) is None
    assert 'db_failures=N/A unexpected_failures=N/A' in capsys.readouterr().out
    assert failure_report(None) == 'db_failures=N/A unexpected_failures=N/A'


def api_data(client, path, **params):
    response = client.get('/api/v1/' + path, params=params)
    assert response.status_code == 200
    return response.json()['data']


def history(client, device, start, end, metric='power_kw'):
    return api_data(client, f'devices/{device}/readings', metric=metric, start=start, end=end, limit=100)


def test_simulator_through_broker_worker_db_and_api(observed, broker, engine, client):
    worker = observed
    simulate(command(broker, 'normal', '2020-01-01T00:00:00Z'), 2, 2, worker=worker)
    baseline = drained(engine, worker, 2, name='normal')

    duplicate = command(broker, 'duplicate', '2020-01-01T00:10:00Z')
    replay = simulate(duplicate, 2, 4, dry=True)
    assert len(replay) == 4 and replay[::2] == replay[1::2]
    replay_ids = {p['message_id'] for p in replay}
    assert len(replay_ids) == 2 and replay_ids.isdisjoint(baseline)
    simulate(duplicate, 2, 4, worker=worker)
    assert drained(engine, worker, 4, name='duplicate', duplicates=2) == baseline | replay_ids

    # Three devices exercise all six invalid variants in one batch.
    simulate(command(broker, 'invalid', '2020-01-01T00:20:00Z', devices=3), 6, 6, worker=worker)
    assert drained(engine, worker, 4, name='invalid', duplicates=2, invalid=True) == baseline | replay_ids
    simulate(command(broker, 'late', '2020-01-01T02:00:00Z'), 2, 2, worker=worker)
    simulate(command(broker, 'out-of-order', '2020-01-01T03:00:00Z', cycles=2), 4, 4, worker=worker)
    ids = drained(engine, worker, 10, name='historical', duplicates=2, invalid=True)
    stop_and_check(worker, {'accepted': 10, 'duplicate': 2,
                            **{f'rejected:{code}': 1 for code in REJECTIONS}})
    with engine.connect() as conn:
        rows = conn.execute(text("select is_late, is_out_of_order from readings "
                                 "where metric='power_kw' order by event_time")).all()
    assert len(rows) == 5 and all(row.is_late for row in rows)
    assert rows[-2].is_out_of_order and not rows[-1].is_out_of_order
    seen = set()
    for metric in ('power_kw', 'energy_kwh'):
        items = history(client, 'A-01', '2020-01-01T00:00:00Z', '2020-01-01T04:00:00Z', metric)
        assert len(items) == 5
        assert all(i['device_id'] == 'A-01' and i['building_id'] == 'BLD-A' and i['is_late'] for i in items)
        # The late generator subtracts one hour; historical timestamps alone also look late.
        assert datetime.fromisoformat(items[2]['event_time'].replace('Z', '+00:00')) == datetime(
            2020, 1, 1, 1, 1, tzinfo=timezone.utc)
        assert [i['is_out_of_order'] for i in items] == [False, False, False, True, False]
        seen.update(i['message_id'] for i in items)
    assert seen == ids and replay_ids <= seen


def test_fresh_normal_across_buildings(observed, broker, engine, client):
    worker = observed
    minute = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    start = (minute - timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    end = (minute + timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    simulate(command(broker, 'normal', start, devices=3), 6, 6, worker=worker)
    ids = drained(engine, worker, 6, name='fresh')
    stop_and_check(worker, {'accepted': 6})
    seen = set()
    for device, building in DEVICES.items():
        for metric in ('power_kw', 'energy_kwh'):
            item, = history(client, device, start, end, metric)
            assert (item['building_id'], item['device_id'], item['metric']) == (building, device, metric)
            assert not item['is_late'] and not item['is_out_of_order']
            seen.add(item['message_id'])
    assert seen == ids


def test_load_reconciles_readings_and_alerts(observed, broker, engine, client):
    args = command(broker, 'load', LOAD_START, cycles=10, devices=3)
    payloads = simulate(args, 60, 60, dry=True)
    expected = {p['message_id'] for p in payloads}
    alerts = {p['message_id'] for p in payloads if p['metric'] == 'power_kw' and p['value'] > 10}
    assert len(payloads) == len(expected) == 60 and len(alerts) == 5
    # The db fixture seeds an empty dataset and each worker has a new client ID.
    with engine.connect() as conn:
        assert conn.scalar(text('select count(*) from readings')) == 0
        assert conn.scalar(text('select count(*) from alerts')) == 0
    worker = observed
    started = time.monotonic()
    simulate(args, 60, 60, worker=worker)
    assert drained(engine, worker, 60, name='load') == expected
    elapsed = time.monotonic() - started
    final_stats = stop_and_check(worker, {'accepted': 60})
    with engine.connect() as conn:
        stored = list(conn.scalars(text('select message_id from alerts')))
    assert len(stored) == 5 and set(stored) == alerts
    assert {a['message_id'] for a in api_data(client, 'alerts', limit=100)} == alerts
    for device in DEVICES:
        for metric in ('power_kw', 'energy_kwh'):
            items = history(client, device, LOAD_START, '2026-10-27T00:11:00Z', metric)
            assert {i['message_id'] for i in items} == {
                p['message_id'] for p in payloads if p['device_id'] == device and p['metric'] == metric}
    print(f'logical=60 attempts=60 publisher_ACK=60 configured_rate=5 readings=60 alerts=5 '
          f'elapsed_s={elapsed:.3f} readings_per_s={60 / elapsed:.2f} '
          'final_statistics: ' + failure_report(final_stats) + ' retries=N/A redelivery=N/A')


# Four real 60s waits exceed the shared QA budget with the rest of the suite.
# Run separately against isolated services. Exact boundary logic is covered in
# test_devices_alerts_contract.py::test_offline_and_stale_share_the_same_boundary.
@pytest.mark.skipif(os.getenv('APP05_LIVE_OFFLINE') != '1', reason='Set APP05_LIVE_OFFLINE=1 for 4-minute MQTT test')
def test_live_simulator_offline_and_recovery(observed, broker, engine, client, clock):
    def devices_now():
        clock.value = datetime.now(timezone.utc)
        return {d['device_id']: d for d in api_data(client, 'devices')}

    worker = observed
    args = command(broker, 'offline', None, cycles=5, devices=2)
    with subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as sim:
        try:
            drained(engine, worker, 4, name='offline start')
            first = devices_now()['A-02']
            assert first['status'] == 'online' and first['period_seconds'] == 60
            assert first['data_stale'] is False
            first_event = datetime.fromisoformat(first['latest_event_time'])
            assert timedelta(0) <= clock.value - first_event < timedelta(seconds=180)
            last = datetime.fromisoformat(first['last_seen'].replace('Z', '+00:00'))
            # A-01 continues at minutes 1, 2 and 3 while A-02 is silent.
            drained(engine, worker, 10, name='offline silence', timeout=210)
            remaining = 180 - (datetime.now(timezone.utc) - last).total_seconds()
            assert remaining < 30
            wait_until(worker, 'offline boundary',
                       lambda: ((datetime.now(timezone.utc) - last).total_seconds() >= 180, 10, 0),
                       31, 10)
            silent = devices_now()
            assert silent['A-01']['status'] == 'online'
            assert silent['A-01']['data_stale'] is False
            assert silent['A-02']['last_seen'] == first['last_seen']
            assert silent['A-02']['status'] == 'offline' and silent['A-02']['data_stale']
            output = finish_simulator(worker, sim, 'recovery')
            assert sim.returncode == 0 and 'logical_messages=14 publish_attempts=14' in output
        finally:
            if sim.poll() is None:
                sim.kill()
    drained(engine, worker, 14, name='recovery')
    recovered = devices_now()['A-02']
    assert recovered['status'] == 'online'
    assert datetime.fromisoformat(recovered['last_seen']) > last
    latest_event = datetime.fromisoformat(recovered['latest_event_time'])
    assert latest_event - first_event == timedelta(minutes=4)
    assert timedelta(0) <= clock.value - latest_event < timedelta(seconds=180)
    assert recovered['data_stale'] is False
    stop_and_check(worker, {'accepted': 14})
