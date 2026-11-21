"""Independent circular flight around the configured fixed center."""
import json

from gradysim.protocol.interface import IProtocol
from gradysim.protocol.messages.communication import BroadcastMessageCommand
from gradysim.protocol.messages.mobility import GotoCoordsMobilityCommand, SetSpeedMobilityCommand
from utils.common.config import CORE_CIRCLE_NODES, CORE_SPIN_DT, UAV_SPEED, circle_position


def make_core_circle_protocol(k: int) -> type:
    if type(k) is not int or not 0 <= k < CORE_CIRCLE_NODES:
        raise ValueError('Invalid circle slot')

    class CoreCircleProtocol(IProtocol):
        circle_slot = k

        def initialize(self):
            self.packets = {}
            self._core_buffer = {}
            self._current_position = circle_position(k, self.provider.current_time())
            self.provider.send_mobility_command(SetSpeedMobilityCommand(UAV_SPEED))
            self._move()
            self.provider.schedule_timer('core_beacon', self.provider.current_time() + 0.25)

        def _move(self):
            target_time = self.provider.current_time() + CORE_SPIN_DT
            self.provider.send_mobility_command(GotoCoordsMobilityCommand(*circle_position(k, target_time)))
            self.provider.schedule_timer('circle_spin', target_time)

        def handle_timer(self, timer):
            if timer == 'circle_spin':
                self._move()
            elif timer == 'core_beacon':
                self.provider.send_communication_command(BroadcastMessageCommand(json.dumps(dict(
                    msg_type='core_beacon', sender_id=self.provider.get_id(), role='circle',
                    position=list(self._current_position)))))
                self.provider.schedule_timer(timer, self.provider.current_time() + 0.25)

        def handle_telemetry(self, telemetry):
            self._current_position = tuple(telemetry.current_position)

        def handle_packet(self, message):
            pass  # Docking, routing and Pub/Sub are handled by the outer mixins.

        def finish(self):
            pass

    return CoreCircleProtocol
