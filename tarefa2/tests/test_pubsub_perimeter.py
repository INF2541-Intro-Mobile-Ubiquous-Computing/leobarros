"""Physical 30 m links, bounded floods and no satellite shortcuts."""
import json
import logging
import math
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from gradysim.protocol.messages.communication import BroadcastMessageCommand, SendMessageCommand
from gradysim.simulator.event import EventLoop
from gradysim.simulator.handler.communication import CommunicationHandler, CommunicationMedium
from gradysim.simulator.handler.timer import TimerHandler
from gradysim.simulator.simulation import SimulationBuilder, SimulationConfiguration

from src.pubsub.adapter import PubSubAdapterMixin
from src.pubsub.models import Publication, ReplicateEnvelope, Subscription, SyncEnvelope
from src.pubsub.pspeer_mixin import PSPeerMixin
from src.pubsub.radio import PubSubCommunicationHandler, SyncBroadcastCommand, ReplicateBroadcastCommand
from src.pubsub.satellite_client import PubSubSatelliteMixin
from src.pubsub.transport import PubSubTransportMixin
from utils.common.config import CORE_CIRCLE_STARTS
import test_pubsub_transport as transport_tests


class PerimeterTests(unittest.TestCase):
    setUp = transport_tests.PubSubTransportTests.setUp

    def test_every_command_caps_default_and_override_media_preserving_loss_and_delay(self):
        radio = PubSubCommunicationHandler(CommunicationMedium(transmission_range=100))
        radio.inject(EventLoop())
        commands = [BroadcastMessageCommand('x'), SendMessageCommand('x', 1),
                    SyncBroadcastCommand('x'), ReplicateBroadcastCommand('x')]
        for command in commands:
            for requested in (None, 15, 30, 60):
                with self.subTest(command=type(command).__name__, requested=requested):
                    medium = None if requested is None else CommunicationMedium(
                        transmission_range=requested, delay=.2, failure_rate=.3)
                    with patch.object(CommunicationHandler, 'handle_command') as send:
                        radio.handle_command(command, SimpleNamespace(id=0), medium)
                    actual = send.call_args.args[2]
                    self.assertEqual(actual.transmission_range, min(requested or 100, 30))
                    if medium:
                        self.assertEqual((actual.delay, actual.failure_rate), (.2, .3))
                        self.assertEqual(medium.transmission_range, requested)

    def run_ring(self, failed=False, hop_limit=8):
        publication = Publication('ring', 'T1', 0, 'C', .3, {'value': 7})
        subscription = Subscription(0, 'T1', {'C'})

        class Core(PubSubAdapterMixin, transport_tests.test_protocol(0, .3, False)):
            def handle_timer(self, timer):
                if timer == 'send_test':
                    self.select_pspeer(0)
                    self.subscribe_pubsub('T1', {'C'})
                    self.publish_pubsub(publication)
                # Static geometry: no beacons needed for connectionless floods.

        class Peer(PSPeerMixin, Core):
            pspeer_slot = 0

        class Radio(PubSubCommunicationHandler):
            def __init__(self):
                super().__init__(CommunicationMedium(transmission_range=60),
                                 failure_candidates=(1,) if failed else (),
                                 failure_interval=.25, failure_duration=.15)
                self.sent = []
                self.links = []

            def handle_command(self, command, sender, medium=None):
                if isinstance(command, (SyncBroadcastCommand, ReplicateBroadcastCommand)):
                    self.sent.append((sender.id, json.loads(command.message)))
                super().handle_command(command, sender, medium)

            def _transmit_message(self, message, source, destination, medium):
                distance = math.dist(source.node.position, destination.node.position)
                if distance <= medium.transmission_range:
                    self.links.append((source.node.id, destination.node.id, distance))
                return super()._transmit_message(message, source, destination, medium)

        builder = SimulationBuilder(SimulationConfiguration(duration=.49))
        for slot, position in enumerate(CORE_CIRCLE_STARTS):
            builder.add_node(Peer if slot in (0, 3, 6) else Core, position)
        radio = Radio()
        builder.add_handler(TimerHandler())
        builder.add_handler(radio)
        simulation = builder.build()
        logging.getLogger().setLevel(logging.CRITICAL)
        with patch('src.pubsub.transport.PUBSUB_FLOOD_MAX_HOPS', hop_limit):
            simulation.start_simulation()
        nodes = [simulation.get_node(n).protocol_encapsulator.protocol for n in range(9)]
        return nodes, radio, publication, subscription

    def test_ring_sync_and_replicate_reach_peers_only_via_adjacent_core(self):
        for failed in (False, True):
            with self.subTest(failed=failed):
                nodes, radio, publication, subscription = self.run_ring(failed)
                for slot in (0, 3, 6):
                    service = nodes[slot].pspeer_service
                    self.assertEqual(service._topics.get_history('T1'), (publication,))
                    self.assertEqual(service.get_subscription(0, 'T1'), subscription)
                self.assertTrue(radio.links)
                for source, destination, distance in radio.links:
                    self.assertLessEqual(distance, 30)
                    self.assertIn((source - destination) % 9, (1, 8))
                # One transmission per node and flood, including the originating peer.
                keys = [(node, p['flood_id']) for node, p in radio.sent]
                self.assertEqual(len(keys), len(set(keys)))
                # Equal-time events can deliver the longer path first; a node
                # receiving at the hop limit applies but does not retransmit.
                self.assertLessEqual(len(keys), (8 if failed else 9) * 2)
                self.assertGreaterEqual(len(keys), 14)
                if failed:
                    self.assertFalse(any(node == 1 for node, _ in radio.sent))
                    # Reaches peer 3 by the opposite side of the ring (6 links).
                    self.assertTrue(any(node == 3 and p['hops'] >= 7 for node, p in radio.sent))

    def test_hop_limit_stops_flood_before_remote_peers(self):
        nodes, radio, _, _ = self.run_ring(hop_limit=2)
        for slot in (3, 6):
            self.assertEqual(nodes[slot].pspeer_service._topics.get_history('T1'), ())
            self.assertIsNone(nodes[slot].pspeer_service.get_subscription(0, 'T1'))
        self.assertTrue(all(p['hops'] <= 2 for _, p in radio.sent))

    def test_satellite_does_not_apply_or_relay_flood(self):
        satellite = Mock(relay_pubsub_floods=PubSubSatelliteMixin.relay_pubsub_floods)
        PubSubTransportMixin._receive_pubsub_flood(satellite, {'msg_type': 'pubsub_sync'})
        satellite.handle_pubsub.assert_not_called()
        satellite.provider.send_communication_command.assert_not_called()

    def test_invalid_floods_do_not_poison_deduplication_or_relay(self):
        node = PubSubTransportMixin()
        node.provider = Mock()
        node.handle_pubsub = Mock()
        node._pubsub_flood_seen = set()
        packet = dict(msg_type='pubsub_sync', source_id=0, flood_id='test', hops=1,
                      payload=SyncEnvelope(0, (Subscription(0, 'T1', {'C'}),), 1).to_dict())
        for overrides in ({'hops': 0}, {'hops': 9}, {'hops': True}, {'source_id': 2},
                          {'flood_id': ''}, {'payload': ReplicateEnvelope(
                              0, Publication('p', 'T1', 0, 'C', 0, {})).to_dict()}):
            node._receive_pubsub_flood(dict(packet, **overrides))
        self.assertEqual(node._pubsub_flood_seen, set())
        node.provider.send_communication_command.assert_not_called()
        node.handle_pubsub.assert_not_called()
        node._receive_pubsub_flood(packet)
        node._receive_pubsub_flood(packet)
        node.handle_pubsub.assert_called_once()
        node.provider.send_communication_command.assert_called_once()
