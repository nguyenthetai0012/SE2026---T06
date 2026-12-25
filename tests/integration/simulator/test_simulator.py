import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.simulator.simulator import DEFAULT_REGISTRY, generate, read_registry


class SimulatorTests(unittest.TestCase):
    def setUp(self):
        self.devices = read_registry(DEFAULT_REGISTRY)
        self.start = datetime(2026, 10, 27, tzinfo=timezone.utc)

    def batches(self, mode, cycles=5):
        return list(generate(self.devices, mode, 42, self.start, cycles))

    def test_normal_is_deterministic_and_energy_matches_power(self):
        batches = self.batches('normal', 2)
        self.assertEqual(batches, self.batches('normal', 2))
        self.assertEqual(len(batches[0]), 6)
        for i in range(0, 6, 2):
            topic, power, _ = batches[0][i]
            _, energy, _ = batches[0][i + 1]
            a, b = json.loads(power), json.loads(energy)
            self.assertEqual(topic, f"campus/v1/{a['building_id']}/{a['device_id']}/readings")
            self.assertNotIn('interval_start', a)
            self.assertEqual(b['interval_start'], '2026-10-27T00:00:00Z')
            self.assertAlmostEqual(b['value'], a['value'] / 60, places=8)
            self.assertNotEqual(a['message_id'], b['message_id'])

    def test_duplicate_preserves_bytes_and_id(self):
        batch = self.batches('duplicate', 1)[0]
        for i in range(0, len(batch), 2):
            self.assertEqual(batch[i][:2], batch[i + 1][:2])
            self.assertTrue(batch[i][2])
            self.assertFalse(batch[i + 1][2])

    def test_invalid_late_and_out_of_order(self):
        invalid = self.batches('invalid', 1)[0]
        self.assertNotIn('value', json.loads(invalid[0][1]))
        self.assertIsInstance(json.loads(invalid[1][1])['value'], str)
        topic, raw, _ = invalid[3]
        payload = json.loads(raw)
        self.assertEqual(topic, f"campus/v1/{payload['building_id']}/{payload['device_id']}/readings")
        self.assertNotIn(payload['device_id'], {d['device_id'] for d in self.devices})
        self.assertTrue(any(topic != f"campus/v1/{p['building_id']}/{p['device_id']}/readings"
                            for topic, raw, _ in invalid[:5] for p in [json.loads(raw)]))
        self.assertGreater(len(invalid[5][1]), 4096)
        late = json.loads(self.batches('late', 1)[0][0][1])
        self.assertEqual(late['event_time'], '2026-10-26T23:01:00Z')
        batches = self.batches('out-of-order', 2)
        first, second = [json.loads(batch[0][1]) for batch in batches]
        self.assertGreater(first['event_time'], second['event_time'])
        self.assertNotEqual(first['message_id'], second['message_id'])

    def test_unknown_device_avoids_all_registered_ids_including_disabled(self):
        registry = json.loads(DEFAULT_REGISTRY.read_text(encoding='utf-8'))
        registry['devices'].append({**registry['devices'][0], 'device_id': 'UNKNOWN', 'enabled': False})
        registry['devices'].append({**registry['devices'][0], 'device_id': 'UNKNOWN_1', 'enabled': False})
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'registry.json'
            path.write_text(json.dumps(registry), encoding='utf-8')
            devices, registered_ids = read_registry(path, include_all_ids=True)
        self.assertNotIn('UNKNOWN', {d['device_id'] for d in devices})
        batch = list(generate(devices, 'invalid', 42, self.start, 1,
                              known_device_ids=registered_ids))[0]
        topic, raw, _ = batch[3]
        payload = json.loads(raw)
        self.assertEqual(payload['device_id'], 'UNKNOWN_2')
        self.assertNotIn(payload['device_id'], registered_ids)
        self.assertEqual(topic, f"campus/v1/{payload['building_id']}/{payload['device_id']}/readings")

    def test_offline_stops_both_metrics_then_resumes(self):
        batches = self.batches('offline')
        ids = [[json.loads(item[1])['device_id'] for item in batch] for batch in batches]
        self.assertEqual(ids[0].count('A-02'), 2)
        self.assertTrue(all('A-02' not in ids[i] and len(ids[i]) == 4 for i in (1, 2, 3)))
        self.assertEqual(ids[4].count('A-02'), 2)
        self.assertEqual(self.start + timedelta(minutes=5), datetime(2026, 10, 27, 0, 5, tzinfo=timezone.utc))

    def test_load_profile_has_60_unique_readings_and_five_threshold_crossings(self):
        batches = self.batches('load', 10)
        self.assertEqual(len(batches), 10)
        thresholds = {d['device_id']: d['power_threshold_kw'] for d in self.devices}
        self.assertEqual(thresholds, {'A-01': 10, 'A-02': 10, 'B-01': 10})
        ids = set()
        crossings = 0
        for batch in batches:
            self.assertEqual(len(batch), 6)
            pairs = set()
            for _, raw, fresh in batch:
                self.assertTrue(fresh)
                p = json.loads(raw)
                ids.add(p['message_id'])
                pairs.add((p['device_id'], p['metric']))
                if p['metric'] == 'power_kw' and p['value'] > thresholds[p['device_id']]:
                    crossings += 1
            self.assertEqual(pairs, {(d, m) for d in thresholds for m in ('power_kw', 'energy_kwh')})
        self.assertEqual(len(ids), 60)
        self.assertEqual(crossings, 5)

    def test_reject_insufficient_offline_cycles(self):
        with self.assertRaises(ValueError):
            self.batches('offline', 4)


class PublishTimingTests(unittest.TestCase):
    def run_cli(self, mode, cycles, second=30, connect=0, ack=0, jump=0, extra=(),
                generation=(), failure=None):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import MagicMock, patch
        import src.simulator.simulator as sim
        elapsed = [0.]
        offset = [0.]
        origin = datetime(2026, 12, 21, 12, 0, second, tzinfo=timezone.utc)
        class Clock(datetime):
            @classmethod
            def now(cls, tz):
                return origin + timedelta(seconds=elapsed[0] + offset[0])
        def advance(seconds):
            elapsed[0] += seconds
        client = MagicMock()
        client.connect.side_effect = lambda *a, **kw: advance(connect)
        original_generate = sim.generate
        def generate(*args, **kwargs):
            for index, batch in enumerate(original_generate(*args, **kwargs)):
                if index < len(generation):
                    advance(generation[index])
                yield batch
        self.publish_times = []
        self.sent = []
        def publish(topic, raw, **kwargs):
            self.sent.append((Clock.now(timezone.utc), topic, json.loads(raw)))
            self.publish_times.append(elapsed[0])
            if failure == 'publish':
                raise OSError('publish failed')
            receipt = MagicMock()
            def wait(timeout):
                advance(ack)
                offset[0] += jump
            receipt.wait_for_publish.side_effect = wait
            receipt.is_published.return_value = failure != 'noack'
            return receipt
        client.publish.side_effect = publish
        mqtt = MagicMock()
        mqtt.Client.return_value = client
        modules = {'paho': MagicMock(), 'paho.mqtt': MagicMock(), 'paho.mqtt.client': mqtt}
        modules['paho'].mqtt = modules['paho.mqtt']
        modules['paho.mqtt'].client = mqtt
        with (patch.object(sim, 'datetime', Clock), patch.object(sim.time, 'sleep', advance),
              patch.object(sim.time, 'monotonic', lambda: elapsed[0]),
              patch.object(sim, 'generate', generate), patch.dict('sys.modules', modules), redirect_stdout(io.StringIO())):
            sim.main(['--mode', mode, '--cycles', str(cycles), *extra])
        return elapsed[0]

    def test_normal_publish_age(self):
        for cycles, second, connect in [(1, 0, 0), (4, 30, 0), (5, 59, 2)]:
            with self.subTest(cycles=cycles):
                self.run_cli('normal', cycles, second, connect, ack=1)
                for i, (wall, _, payload) in enumerate(self.sent):
                    event = datetime.fromisoformat(payload['event_time'])
                    self.assertEqual((wall-event).total_seconds(), (second+connect)%60 + i%6)
                    if 'interval_start' in payload:
                        self.assertEqual(event-datetime.fromisoformat(payload['interval_start']), timedelta(minutes=1))

    def test_swapped_and_late(self):
        self.run_cli('out-of-order', 2)
        self.assertLess(self.sent[6][2]['event_time'], self.sent[0][2]['event_time'])
        for wall, _, payload in self.sent:
            self.assertLessEqual(datetime.fromisoformat(payload['event_time']), wall)
        self.run_cli('late', 1)
        self.assertEqual((self.sent[0][0]-datetime.fromisoformat(self.sent[0][2]['event_time'])).total_seconds(), 3630)

    def test_batch_completion_boundaries(self):
        for cycles, delay, ack, expected_end in [(2, 5, 9, 114), (2, 6, 9, 114), (1, 6, 9, 60),
                                                 (2, 59, 0, 60)]:
            with self.subTest(cycles=cycles, delay=delay, ack=ack):
                end = self.run_cli('normal', cycles, ack=ack, generation=(delay,))
                self.assertEqual(end, expected_end)
                self.assertEqual(self.publish_times[::6], [delay, 60][:cycles])
                self.assertEqual(len(self.sent), 6 * cycles)
                events = [datetime.fromisoformat(row['event_time']) for _, _, row in self.sent[::6]]
                if cycles == 2:
                    self.assertEqual(events[1] - events[0], timedelta(minutes=1))

    def test_deadline_failures(self):
        cases = [
            (2, (7,), 9, 6, 'slot 1 exceeded deadline after ACK: overtime_s=1.0'),
            (1, (7,), 9, 6, 'slot 1 exceeded deadline after ACK: overtime_s=1.0'),
            (1, (15,), 9, 5, 'slot 1 expired before publish: overtime_s=0.0'),
            (2, (60,), 0, 0, 'slot 1 expired before publish: overtime_s=0.0'),
            (2, (61,), 0, 0, 'slot 1 expired before publish: overtime_s=1.0'),
            (2, (0, 121), 0, 6, 'slot 2 expired before publish: overtime_s=1.0'),
        ]
        for cycles, generation, ack, count, reason in cases:
            with self.subTest(cycles=cycles, generation=generation):
                with self.assertRaises(RuntimeError) as caught:
                    self.run_cli('normal', cycles, generation=generation, ack=ack)
                self.assertEqual(str(caught.exception),
                                 f'{reason}; attempted={count} confirmed={count} '
                                 f'unconfirmed=0 unattempted={cycles * 6 - count}')
                self.assertEqual(len(self.sent), count)

    def test_clock_guards(self):
        for jump, reason in [(-90, 'wall clock discontinuity'), (90, 'wall clock discontinuity'),
                             (-1, 'event would be in the future')]:
            with self.subTest(jump=jump):
                with self.assertRaisesRegex(RuntimeError, reason + '; attempted=1 confirmed=1'):
                    self.run_cli('normal', 1, second=0, jump=jump)
                self.assertEqual(len(self.sent), 1)

    def test_transport_failure_counters(self):
        for failure in ['publish', 'noack']:
            with self.subTest(failure=failure):
                with self.assertRaisesRegex(RuntimeError, 'attempted=1 confirmed=0 unconfirmed=1 unattempted=5'):
                    self.run_cli('normal', 1, failure=failure)
                self.assertEqual(len(self.sent), 1)

    def test_invalid_and_recovery(self):
        self.run_cli('invalid', 1)
        self.assertEqual(len(self.sent), 6)
        self.assertEqual(self.sent[2][2]['event_time'], 'not-a-timestamp')
        self.run_cli('offline', 5)
        readings = [(wall, row) for wall, _, row in self.sent if row['device_id'] == 'A-02']
        self.assertEqual(len(readings), 4)
        self.assertEqual(readings[2][0]-readings[0][0], timedelta(minutes=4))
        self.assertEqual(readings[2][0]-datetime.fromisoformat(readings[2][1]['event_time']), timedelta(seconds=30))

    def test_fixed_load(self):
        args = ['--start','2026-10-27T00:00:00Z','--seed','42','--rate','5']
        self.assertAlmostEqual(self.run_cli('load', 10, extra=args), 12)
        rows = [payload for _, _, payload in self.sent]
        self.assertEqual(len({p['message_id'] for p in rows}), 60)
        self.assertEqual(sum(p['metric']=='power_kw' and p['value']>10 for p in rows), 5)
        self.run_cli('load', 10, extra=args)
        self.assertEqual(rows, [p for _, _, p in self.sent])


if __name__ == '__main__':
    unittest.main()
