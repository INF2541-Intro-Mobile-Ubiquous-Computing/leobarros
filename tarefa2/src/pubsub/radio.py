"""Range-limited radio with temporary node outages, shared by all packet types."""
from dataclasses import replace
import logging
import math
import random

from gradysim.protocol.messages.communication import BroadcastMessageCommand
from gradysim.simulator.handler.communication import CommunicationHandler, CommunicationDestination

from utils.common.config import (COMM_RANGE, PUBSUB_FAILURE_INTERVAL,
                                 PUBSUB_FAILURE_DURATION, PUBSUB_FAILURE_SEED)


class OutageDestination(CommunicationDestination):
    """Check receiver availability at arrival, including delayed packets."""

    def __init__(self, node, radio):
        super().__init__(node)
        self.radio = radio

    def receive_message(self, message, source):
        if not self.radio.is_unavailable(self.node.id):
            super().receive_message(message, source)
        else:
            logging.debug('[RADIO_DROP] receiver=%s unavailable at arrival', self.node.id)


class SyncBroadcastCommand(BroadcastMessageCommand):
    """One local SYNC hop; transport handles bounded core flooding."""


class ReplicateBroadcastCommand(BroadcastMessageCommand):
    """Publication replication, separate from subscription synchronization."""


class PubSubCommunicationHandler(CommunicationHandler):
    def __init__(self, communication_medium=None, *, failure_candidates=(),
                 failure_interval=PUBSUB_FAILURE_INTERVAL,
                 failure_duration=PUBSUB_FAILURE_DURATION, failure_seed=PUBSUB_FAILURE_SEED):
        if communication_medium is None:
            super().__init__()
        else:
            super().__init__(communication_medium)
        if (not math.isfinite(failure_interval) or not math.isfinite(failure_duration)
                or not 0 < failure_duration < failure_interval):
            raise ValueError('Failure duration must be positive and shorter than the interval')
        self.failure_candidates = tuple(failure_candidates)
        self.failure_interval = failure_interval
        self.failure_duration = failure_duration
        self._failure_rng = random.Random(failure_seed)
        self._windows = []
        self.outages = []  # observation only; never consulted by routing

    def inject(self, event_loop):
        super().inject(event_loop)
        if self.failure_candidates:
            self._schedule_outage(event_loop.current_time + self.failure_interval)

    def _schedule_outage(self, start):
        window = dict(node=self._failure_rng.choice(self.failure_candidates),
                      start=start, end=start + self.failure_duration)
        self._windows.append(window)

        def begin():
            self.outages.append(dict(window))
            logging.info('[NODE_UNAVAILABLE] Core Node %s cannot send or receive for %.1f simulated second(s); routes must avoid it.',
                         window['node'], self.failure_duration,
                         extra={'radio_outage': dict(window, event='started')})
            self._schedule_outage(start + self.failure_interval)

        def end():
            logging.info('[NODE_RESTORED] Core Node %s can communicate again; routing advertisements resume normally.',
                         window['node'], extra={'radio_outage': dict(window, event='ended')})

        self._event_loop.schedule_event(start, begin, 'radio outage start')
        self._event_loop.schedule_event(window['end'], end, 'radio outage end')

    def is_unavailable(self, node_id):
        now = self._event_loop.current_time
        return any(w['node'] == node_id and w['start'] <= now < w['end'] for w in self._windows)

    def register_node(self, node):
        super().register_node(node)
        self._destinations[node.id] = OutageDestination(node, self)

    def handle_command(self, command, sender, medium=None):
        if self.is_unavailable(sender.id):
            logging.debug('[RADIO_DROP] sender=%s unavailable', sender.id)
            return
        # No command, including explicit per-command media, can bypass the cap.
        # Preserve a shorter requested range, delay and loss characteristics.
        medium = medium if medium is not None else self.default_medium
        medium = replace(medium, transmission_range=min(medium.transmission_range, COMM_RANGE, 30.0))
        return super().handle_command(command, sender, medium)
