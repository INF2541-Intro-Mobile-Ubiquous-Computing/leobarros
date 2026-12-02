import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from src.pubsub.models import Publication, Region, Subscription
from src.pubsub.metrics_observer import RecoveryObserver
from utils.metrics.pubsub import PubSubMetrics, collecting, observe, distribution


def publication(ident, origin=1, topic='T1'):
    return Publication(ident, topic, origin, Region.N, 0, {})


class MetricsTests(unittest.TestCase):
    def test_mdr_requires_all_subscribers_and_keeps_lost_publications(self):
        m = PubSubMetrics()
        for node in (2, 3):
            m.subscription(Subscription(node, 'T1', {Region.N}))
        a, b = publication('a'), publication('b')
        m.publication(a, 1)
        m.publication(b, 2)
        m.publication(publication('no-subs', topic='T2'), 3)
        m.receipt(2, a, 4)
        self.assertEqual(m.summary()['mdr_percent'], 0)
        m.receipt(3, a, 5)
        m.receipt(3, a, 6)  # duplicate has no effect
        result = m.summary()
        self.assertEqual((result['mdr_percent'], result['fully_delivered'], result['no_subscribers']), (50, 1, 1))
        self.assertEqual(result['latency_seconds']['mean'], 3.5)
        self.assertEqual(result['deliveries'], 2)

    def test_history_eligibility_filter_changes_and_retry_deduplication(self):
        m = PubSubMetrics()
        a = publication('a')
        m.publication(a, 1)
        m.publication(a, 8)
        m.subscription(Subscription(2, 'T1', {Region.S}))
        self.assertEqual(m.summary()['eligible_publications'], 0)
        m.subscription(Subscription(2, 'T1', {Region.N}))
        m.subscription(Subscription(2, 'T1', {Region.S}))
        self.assertEqual(m.summary()['eligible_publications'], 1)
        m.receipt(2, a, 10)
        self.assertEqual(m.summary()['latency_seconds']['mean'], 9)
        self.assertEqual(m.summary()['mdr_percent'], 100)

    def test_order_is_per_publisher_topic_and_receiving_subscriber(self):
        m = PubSubMetrics()
        for node in (1, 2, 3, 9):
            m.node_role(node, True)
        messages = [publication('a'), publication('b'), publication('c', origin=9)]
        for i, message in enumerate(messages):
            m.publication(message, i)
        for i in (1, 2, 0):
            m.receipt(2, messages[i], 3)
        m.receipt(3, messages[0], 4)
        self.assertEqual(m.summary()['out_of_order_percent'], 25)
        self.assertEqual(distribution(list(range(1, 101))), dict(count=100, mean=50.5, p95=95, p99=99))

    def test_transport_hops_report_and_export(self):
        m = PubSubMetrics()
        for hops in (0, 1, 2, 3):
            m.transport_delivery(hops)
        with tempfile.TemporaryDirectory() as folder, self.assertLogs(level='INFO') as log:
            result = m.report(str(Path(folder) / 'result.json'))
            self.assertEqual(json.loads((Path(folder) / 'result.json').read_text()), result)
        self.assertEqual(result['transport_hops'], dict(count=4, mean=1.5, p95=3, p99=3))
        self.assertTrue(any('Transport hops: mean=1.500' in line for line in log.output))

    def test_run_scope_cleanup_and_five_info_lines_with_empty_data(self):
        m = PubSubMetrics()
        with self.assertRaises(RuntimeError):
            with collecting(m):
                observe('publication', publication('a'), 1)
                raise RuntimeError()
        observe('publication', publication('b'), 2)
        self.assertEqual(len(m.publications), 1)
        with tempfile.TemporaryDirectory() as folder, self.assertLogs(level='INFO') as log:
            result = PubSubMetrics().report(str(Path(folder) / 'result.json'))
            self.assertEqual(json.loads((Path(folder) / 'result.json').read_text()), result)
        self.assertEqual(len(log.output), 5)
        self.assertIsNone(result['transport_hops']['mean'])
        self.assertTrue(any('Transport hops: mean=N/A' in line for line in log.output))
        self.assertIsNone(result['mdr_percent'])
        self.assertIsNone(result['recovery_seconds']['mean'])

    def test_recovery_waits_for_both_route_and_subscription_state(self):
        m = PubSubMetrics()
        radio = SimpleNamespace(outages=[dict(node=1, start=30, end=31)],
                                is_unavailable=lambda n: n == 1)
        observer = RecoveryObserver(radio, m)
        def peer(versions):
            service = SimpleNamespace(_subscription_versions=versions,
                                      _subscriptions=SimpleNamespace(_subscriptions={}))
            return SimpleNamespace(pspeer_service=service, _mesh_rt={5: {'path': (2, 3, 5)}},
                                   _client_subscriptions={})
        a, b = peer({'key': (1, 2)}), peer({})
        subscriber = SimpleNamespace(_client_subscriptions={'T1': True})
        observer.nodes = {n: SimpleNamespace(protocol_encapsulator=SimpleNamespace(protocol=p))
                          for n, p in ((2, a), (4, b), (5, subscriber))}
        observer.previous_paths = {(2, 5): (2, 1, 5)}
        observer.loop = SimpleNamespace(current_time=30.75, schedule_event=lambda *args: None)
        observer.sample()
        self.assertEqual(m.recoveries[0]['route_recovered_at'], 30.75)
        self.assertEqual(m.summary()['unresolved_outages'], 1)
        b.pspeer_service._subscription_versions = dict(a.pspeer_service._subscription_versions)
        observer.loop.current_time = 30.8
        observer.sample()
        self.assertAlmostEqual(m.summary()['recovery_seconds']['mean'], .8)
        self.assertEqual(m.summary()['unresolved_outages'], 0)
