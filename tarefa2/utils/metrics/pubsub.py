"""Read-only, run-scoped Pub/Sub measurements independent of log verbosity."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import logging
import math
from pathlib import Path
from statistics import mean

from src.pubsub.subscription_store import matches

_current = ContextVar('pubsub_metrics', default=None)


@contextmanager
def collecting(collector):
    token = _current.set(collector)
    try:
        yield
    finally:
        _current.reset(token)


def observe(kind, *args):
    collector = _current.get()
    if collector is not None:
        getattr(collector, kind)(*args)


def distribution(values):
    values = sorted(values)
    def percentile(p):
        return values[max(0, math.ceil(p * len(values)) - 1)] if values else None
    return dict(count=len(values), mean=mean(values) if values else None,
                p95=percentile(.95), p99=percentile(.99))


class PubSubMetrics:
    def __init__(self):
        self.subscriptions = {}
        self.publications = {}
        self.receipts = set()
        self.latest_order = {}
        self.latencies = []
        self.core_nodes = set()
        self.out_of_order = 0
        self.out_of_order_deliveries = 0
        self.recoveries = []
        self.transport_hops = []

    def node_role(self, node_id, is_core):
        """Register endpoint roles for core-to-core ordering measurements only."""
        if is_core:
            self.core_nodes.add(node_id)
        else:
            self.core_nodes.discard(node_id)

    def transport_delivery(self, hops):
        """Observe a unique addressed transport packet reaching its destination."""
        self.transport_hops.append(hops)

    def subscription(self, subscription):
        self.subscriptions[subscription.subscriber_id, subscription.topic] = subscription
        # A new/changed filter requests matching unread history too.
        for record in self.publications.values():
            if matches(subscription, record['publication']):
                record['expected'].add(subscription.subscriber_id)

    def publication(self, publication, now):
        if publication.message_id in self.publications:
            return
        self.publications[publication.message_id] = dict(
            publication=publication, inserted=now, order=len(self.publications),
            expected={s.subscriber_id for s in self.subscriptions.values() if matches(s, publication)},
            delivered=set())

    def receipt(self, subscriber, publication, now):
        record = self.publications.get(publication.message_id)
        key = (subscriber, publication.message_id)
        if record is None or key in self.receipts:
            return
        self.receipts.add(key)
        record['delivered'].add(subscriber)
        self.latencies.append(now - record['inserted'])
        # Keep all receipts for MDR and latency. Only ordering is core-to-core;
        # the origin is the publisher, not the PSPeer forwarding the delivery.
        if subscriber in self.core_nodes and publication.origin_id in self.core_nodes:
            self.out_of_order_deliveries += 1
            stream = (subscriber, publication.origin_id, publication.topic)
            previous = self.latest_order.get(stream, -1)
            self.out_of_order += record['order'] < previous
            self.latest_order[stream] = max(previous, record['order'])

    def summary(self):
        eligible = [r for r in self.publications.values() if r['expected']]
        complete = sum(r['expected'] <= r['delivered'] for r in eligible)
        recovered = [r['recovered_at'] - r['start'] for r in self.recoveries
                     if r.get('recovered_at') is not None]
        affected = [r for r in self.recoveries if r['pairs']]
        return dict(publications=len(self.publications), eligible_publications=len(eligible),
                    no_subscribers=len(self.publications) - len(eligible), fully_delivered=complete,
                    mdr_percent=100 * complete / len(eligible) if eligible else None,
                    deliveries=len(self.receipts), out_of_order=self.out_of_order,
                    out_of_order_scope='core_to_core',
                    out_of_order_deliveries=self.out_of_order_deliveries,
                    out_of_order_percent=(100 * self.out_of_order / self.out_of_order_deliveries
                                          if self.out_of_order_deliveries else None),
                    latency_seconds=distribution(self.latencies),
                    transport_hops=distribution(self.transport_hops),
                    recovery_seconds=distribution(recovered),
                    outages=len(self.recoveries), affected_outages=len(affected),
                    unresolved_outages=sum(r.get('recovered_at') is None for r in affected),
                    unaffected_outages=len(self.recoveries) - len(affected),
                    recovery_sampling_seconds=0.05, recovery_details=self.recoveries)

    def report(self, path='.cache/pubsub-metrics.json'):
        result = self.summary()
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2, allow_nan=False), encoding='utf-8')
        def fmt(value):
            return 'N/A' if value is None else f'{value:.3f}'
        logging.info('[PUBSUB METRICS] MDR: %s%% (%s/%s publications reached all eligible subscribers; %s without subscribers excluded).',
                     fmt(result['mdr_percent']), result['fully_delivered'], result['eligible_publications'], result['no_subscribers'])
        logging.info('[PUBSUB METRICS] Out-of-order delivery: %s%% (%s/%s core-to-core deliveries; per publisher/topic).',
                     fmt(result['out_of_order_percent']), self.out_of_order, self.out_of_order_deliveries)
        latency = result['latency_seconds']
        logging.info('[PUBSUB METRICS] End-to-end latency: mean=%s s, p95=%s s, p99=%s s (%s deliveries).',
                     fmt(latency['mean']), fmt(latency['p95']), fmt(latency['p99']), latency['count'])
        recovery = result['recovery_seconds']
        hops = result['transport_hops']
        logging.info('[PUBSUB METRICS] Transport hops: mean=%s (%s addressed messages received; local dispatch = 0 hops).',
                     fmt(hops['mean']), hops['count'])
        logging.info('[PUBSUB METRICS] Route and subscription recovery: mean=%s s, p95=%s s, p99=%s s; %s recovered, %s unresolved, %s without affected delivery paths (sampling 0.05 s).',
                     fmt(recovery['mean']), fmt(recovery['p95']), fmt(recovery['p99']), recovery['count'],
                     result['unresolved_outages'], result['unaffected_outages'])
        return result
