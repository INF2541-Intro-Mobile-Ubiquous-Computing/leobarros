"""Outages block the real radio; routing must recover without failure notifications."""
import logging
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from gradysim.protocol.messages.communication import SendMessageCommand, BroadcastMessageCommand
from gradysim.simulator.event import EventLoop
from gradysim.simulator.handler.communication import CommunicationMedium
from gradysim.simulator.handler.timer import TimerHandler
from gradysim.simulator.simulation import SimulationBuilder, SimulationConfiguration
from src import main
from src.pubsub.models import FetchEnvelope
from src.pubsub.radio import PubSubCommunicationHandler, SyncBroadcastCommand
import test_mesh_routing as mesh_tests
import test_pubsub_transport as transport_tests


def advance(loop, until):
    while loop.peek_event() and loop.peek_event().timestamp <= until:
        loop.pop_event().callback()


class RadioOutageTests(unittest.TestCase):
    setUp = transport_tests.PubSubTransportTests.setUp

    def test_periodicity_seed_and_exact_window_boundaries(self):
        selections = []
        for _ in range(2):
            loop = EventLoop()
            radio = PubSubCommunicationHandler(failure_candidates=(3, 7, 9))
            radio.inject(loop)
            observations = []
            for when in (29.99, 30, 30.999, 31):
                loop.schedule_event(when, lambda: observations.append(any(
                    radio.is_unavailable(n) for n in (3, 7, 9))))
            advance(loop, 91)
            self.assertEqual(observations, [False, True, True, False])
            self.assertEqual([w['start'] for w in radio.outages], [30, 60, 90])
            self.assertTrue(all(w['end'] - w['start'] == 1 for w in radio.outages))
            selections.append([w['node'] for w in radio.outages])
        self.assertEqual(*selections)

    def test_blocks_sends_and_arrivals_including_delayed_and_sync_packets(self):
        loop = EventLoop()
        radio = PubSubCommunicationHandler(CommunicationMedium(transmission_range=30, delay=0.2),
                                          failure_candidates=(1,))
        radio.inject(loop)
        nodes = [SimpleNamespace(id=n, position=(0, 0, 0), protocol_encapsulator=Mock())
                 for n in (0, 1)]
        for node in nodes:
            radio.register_node(node)
        def send(when, sender, command):
            loop.schedule_event(when, lambda: radio.handle_command(command, nodes[sender]))
        send(29.9, 0, SendMessageCommand('in-flight', 1))
        send(30.2, 1, SendMessageCommand('blocked-send', 0))
        send(30.2, 0, BroadcastMessageCommand('blocked-broadcast'))
        send(30.2, 0, SyncBroadcastCommand('blocked-sync'))
        send(31.1, 0, SendMessageCommand('after', 1))
        send(31.1, 1, SendMessageCommand('back', 0))
        advance(loop, 32)
        nodes[0].protocol_encapsulator.handle_packet.assert_called_once_with('back')
        nodes[1].protocol_encapsulator.handle_packet.assert_called_once_with('after')

    def test_real_radio_reroutes_and_delivers_before_failed_relay_returns(self):
        snapshots = {}
        class Core(mesh_tests.Core):
            def initialize(self):
                super().initialize()
                self.is_pspeer = self.provider.get_id() == 4
                if self.provider.get_id() == 0:
                    for when in (29.9, 30.9, 31.4):
                        self.provider.schedule_timer('inspect', when)
            def handle_timer(self, timer):
                if timer == 'inspect':
                    now = round(self.provider.current_time(), 1)
                    snapshots[now] = self._mesh_rt[4]['path']
                    self.send_pubsub(4, FetchEnvelope(0, 0, str(now)))
                else:
                    super().handle_timer(timer)
        builder = SimulationBuilder(SimulationConfiguration(duration=32))
        for pos in ((0, 0, 0), (25, 0, 0), (0, 25, 0), (25, 25, 0), (50, 25, 0)):
            builder.add_node(Core, pos)
        radio = PubSubCommunicationHandler(CommunicationMedium(transmission_range=26), failure_candidates=(1,))
        builder.add_handler(TimerHandler())
        builder.add_handler(radio)
        sim = builder.build()
        logging.getLogger().setLevel(logging.CRITICAL)
        sim.start_simulation()
        self.assertEqual(snapshots, {29.9: (0, 1, 3, 4), 30.9: (0, 2, 3, 4), 31.4: (0, 1, 3, 4)})
        peer = sim.get_node(4).protocol_encapsulator.protocol
        self.assertTrue({'29.9', '30.9', '31.4'} <= {m.topic for _, m in peer.received})
        self.assertEqual(radio.outages, [dict(node=1, start=30.0, end=31.0)])

    def test_scenario_excludes_peers_sensors_and_satellites(self):
        with (patch('sys.argv', ['main', '--pubsub', '--no-viz']),
              patch.object(main, 'SimulationBuilder') as builder):
            builder.return_value.add_node.side_effect = range(100, 200)
            main.main()
        radio = next(c.args[0] for c in builder.return_value.add_handler.call_args_list
                     if isinstance(c.args[0], PubSubCommunicationHandler))
        hub = 100 + len(main.SENSOR_POSITIONS)
        self.assertEqual(radio.failure_candidates,
                         tuple([hub] + [hub + 1 + k for k in range(main.CORE_RIM_NODES)
                                        if k not in main.PSPEER_SLOTS]))

    def test_invalid_failure_timing_is_rejected(self):
        for interval, duration in ((0, 1), (30, 0), (1, 1), (30, float('nan'))):
            with self.assertRaises(ValueError):
                PubSubCommunicationHandler(failure_interval=interval, failure_duration=duration)
