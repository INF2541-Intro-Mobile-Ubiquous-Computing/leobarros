"""Verify circular geometry and real movement while the radio is unavailable."""
import logging
import math
import unittest

from gradysim.simulator.handler.communication import CommunicationMedium
from gradysim.simulator.handler.mobility import MobilityHandler
from gradysim.simulator.handler.timer import TimerHandler
from gradysim.simulator.simulation import SimulationBuilder, SimulationConfiguration
from src.pubsub.radio import PubSubCommunicationHandler
from src.uav import make_core_rim
from utils.common import config
import test_pubsub_transport as transport_tests


class CircleTopologyTests(unittest.TestCase):
    setUp = transport_tests.PubSubTransportTests.setUp

    def test_nine_perimeter_nodes_and_three_equidistant_peers(self):
        starts = config.CORE_CIRCLE_STARTS
        self.assertEqual(len(starts), 9)
        for position in starts:
            self.assertAlmostEqual(math.dist(position[:2], config.OBSTACLE_CENTER), config.CORE_RADIUS)
        for axis in (0, 1):
            self.assertAlmostEqual(sum(p[axis] for p in starts) / 9, config.OBSTACLE_CENTER[axis])
        peers = [starts[k] for k in config.PSPEER_SLOTS]
        for i in range(3):
            self.assertAlmostEqual(math.dist(peers[i], peers[(i + 1) % 3]),
                                   math.sqrt(3) * config.CORE_RADIUS)

    def test_rotation_keeps_geometry_during_radio_outage_without_leader(self):
        snapshots = {}
        builder = SimulationBuilder(SimulationConfiguration(duration=32))
        for k, start in enumerate(config.CORE_CIRCLE_STARTS):
            class Observed(make_core_rim(k, routing='swcore', circle=True)):
                def initialize(self):
                    super().initialize()
                    for time in (0.9, 30.5, 31.5):
                        self.provider.schedule_timer('sample_circle', time)

                def handle_timer(self, timer):
                    if timer == 'sample_circle':
                        time = round(self.provider.current_time(), 1)
                        snapshots[time, self.circle_slot] = self._current_position
                    else:
                        super().handle_timer(timer)
            builder.add_node(Observed, start)
        radio = PubSubCommunicationHandler(CommunicationMedium(transmission_range=config.COMM_RANGE),
                                          failure_candidates=(0,))
        builder.add_handler(TimerHandler())
        builder.add_handler(MobilityHandler())
        builder.add_handler(radio)
        simulation = builder.build()
        logging.getLogger().setLevel(logging.CRITICAL)
        simulation.start_simulation()
        self.assertEqual(len(snapshots), 27)
        self.assertEqual(radio.outages, [dict(node=0, start=30.0, end=31.0)])
        for (time, slot), position in snapshots.items():
            self.assertLess(math.dist(position, config.circle_position(slot, time)), 0.2)
            self.assertAlmostEqual(math.dist(position[:2], config.OBSTACLE_CENTER),
                                   config.CORE_RADIUS, delta=0.02)
        for time in (0.9, 30.5, 31.5):
            for axis in (0, 1):
                self.assertAlmostEqual(sum(snapshots[time, k][axis] for k in range(9)) / 9,
                                       config.OBSTACLE_CENTER[axis], delta=0.02)
