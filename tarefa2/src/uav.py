"""
UAV protocol factories for the core + satellite topology.

Public API
----------
make_core_hub(routing)      → hub leader class (with viz if enabled)
make_core_rim(k, routing)   → rim follower class k=0..7 (with viz)
make_random_uav(routing)    → randomly moving core node (random topology)
make_satellite(face)        → satellite class for face ∈ {N,E,S,W}
"""
from typing import List, Tuple

from utils.viz_templates.uav_viz_template import UAVVizMixin
from utils.viz_templates.constants import COLOR_CORE_HUB, COLOR_CORE_RIM, COLOR_SATELLITE
from gradysim.simulator.extension.visualization_controller import VisualizationController
from utils.viz_templates.constants import VIZ_NODE_SIZE

from src.core_hub import CoreHubProtocol
from src.core_rim import make_core_rim_protocol
from src.core_circle import make_core_circle_protocol
from src.dock_mixin import CoreDockMixin
from src.neighbor_mixin import NeighborMixin
from src.satellite import make_satellite_protocol
from src.random_uav import RandomUAVProtocol

from src.flooding_mixin import FloodingMixin
from src.dtn_mixin import DTNMixin
from src.geocasting_mixin import GeocastingMixin
from src.swcore_mixin import SWCoreMixin
from src.pubsub.pspeer_mixin import PSPeerMixin
from src.pubsub.transport import PubSubTransportMixin
from src.pubsub.adapter import PubSubAdapterMixin
from src.pubsub.satellite_client import PubSubSatelliteMixin
from src.pubsub.sensor_publications import SensorPublicationMixin
from src.pubsub.core_publications import CorePublicationMixin
from src.pubsub.dynamic_subscriptions import DynamicSubscriptionMixin
from src.pubsub.mesh_routing import MeshRoutingMixin
from utils.common.config import PSPEER_COLOR


_ROUTING_MIXINS = {
    "flooding":   FloodingMixin,
    "dtn":        DTNMixin,
    "geocasting": GeocastingMixin,
    "swcore":     SWCoreMixin,
}


def _routing_mixin(name: str, pubsub: bool = False) -> type:
    if pubsub:
        if name != 'swcore':
            raise ValueError('Pub/Sub transport requires swcore routing')
        class PubSubSWCore(DynamicSubscriptionMixin, CorePublicationMixin, PubSubAdapterMixin,
                           MeshRoutingMixin, PubSubTransportMixin, SWCoreMixin):
            pass
        return PubSubSWCore
    try:
        return _ROUTING_MIXINS[name.lower()]
    except (AttributeError, KeyError) as exc:
        choices = ", ".join(sorted(_ROUTING_MIXINS))
        raise ValueError(f"Unknown routing strategy {name!r}; choose {choices}") from exc


# ---------------------------------------------------------------------------
# Hub viz mixin
# ---------------------------------------------------------------------------

class HubVizMixin:
    def initialize(self) -> None:
        super().initialize()
        self._vc = VisualizationController(self)
        self._vc.resize_nodes(VIZ_NODE_SIZE)
        self.provider.schedule_timer("hub_repaint", self.provider.current_time() + 1)

    def handle_timer(self, timer: str) -> None:
        super().handle_timer(timer)
        if timer == "hub_repaint":
            self._vc.paint_node(self.provider.get_id(), COLOR_CORE_HUB)
            self.provider.schedule_timer("hub_repaint", self.provider.current_time() + 1)


class RimVizMixin:
    def _paint_rim(self) -> None:
        color = PSPEER_COLOR if getattr(self, "is_pspeer", False) else COLOR_CORE_RIM
        self._vc.paint_node(self.provider.get_id(), color)

    def initialize(self) -> None:
        super().initialize()
        self._vc = VisualizationController(self)
        self._vc.resize_nodes(VIZ_NODE_SIZE)
        self._paint_rim()
        self.provider.schedule_timer("rim_repaint", self.provider.current_time() + 1)

    def handle_timer(self, timer: str) -> None:
        super().handle_timer(timer)
        if timer == "rim_repaint":
            self._paint_rim()
            self.provider.schedule_timer("rim_repaint", self.provider.current_time() + 1)


class SatVizMixin:
    def initialize(self) -> None:
        super().initialize()
        self._vc = VisualizationController(self)
        self._vc.resize_nodes(VIZ_NODE_SIZE)
        self.provider.schedule_timer("sat_repaint", self.provider.current_time() + 1)

    def handle_timer(self, timer: str) -> None:
        super().handle_timer(timer)
        if timer == "sat_repaint":
            self._vc.paint_node(self.provider.get_id(), COLOR_SATELLITE)
            self.provider.schedule_timer("sat_repaint", self.provider.current_time() + 1)


# ---------------------------------------------------------------------------
# Factories
# ---------------------------------------------------------------------------

def make_core_hub(routing: str = "flooding", viz: bool = False, pubsub: bool = False) -> type:
    """
    Return a hub (leader) protocol class.

    MRO (most-derived first):
        [HubVizMixin,] CoreDockMixin, RoutingMixin, CoreHubProtocol
    """
    RoutingMixin = _routing_mixin(routing, pubsub=pubsub)

    if viz:
        class _HubViz(HubVizMixin, NeighborMixin, CoreDockMixin, RoutingMixin, CoreHubProtocol):
            pass
        _HubViz.__name__ = f"CoreHub_{routing}_viz"
        return _HubViz

    class _Hub(NeighborMixin, CoreDockMixin, RoutingMixin, CoreHubProtocol):
        pass
    _Hub.__name__ = f"CoreHub_{routing}"
    return _Hub


def make_core_rim(k: int, routing: str = "flooding", viz: bool = False,
                  pspeer: bool = False, pubsub: bool = False, circle: bool = False) -> type:
    """
    Return a rim (follower) protocol class for slot k.

    MRO (most-derived first):
        [RimVizMixin,] CoreDockMixin, RoutingMixin, CoreRimProtocol_k
    """
    RoutingMixin = _routing_mixin(routing, pubsub=pubsub)
    BaseRim = make_core_circle_protocol(k) if circle else make_core_rim_protocol(k)
    if pspeer:
        class PeerRim(PSPeerMixin, BaseRim):
            pspeer_slot = k
        BaseRim = PeerRim

    if viz:
        class _RimViz(RimVizMixin, NeighborMixin, CoreDockMixin, RoutingMixin, BaseRim):
            pass
        _RimViz.__name__ = f"CoreRim{k}_{routing}_viz"
        return _RimViz

    class _Rim(NeighborMixin, CoreDockMixin, RoutingMixin, BaseRim):
        pass
    _Rim.__name__ = f"CoreRim{k}_{routing}"
    return _Rim


def make_random_uav(routing: str = "flooding", viz: bool = False) -> type:
    """
    Return a randomly moving core node class (random topology).

    MRO (most-derived first):
        [RimVizMixin,] CoreDockMixin, RoutingMixin, RandomUAVProtocol
    """
    RoutingMixin = _routing_mixin(routing)

    if viz:
        class _RandViz(RimVizMixin, NeighborMixin, CoreDockMixin, RoutingMixin, RandomUAVProtocol):
            pass
        _RandViz.__name__ = f"RandomUAV_{routing}_viz"
        return _RandViz

    class _Rand(NeighborMixin, CoreDockMixin, RoutingMixin, RandomUAVProtocol):
        pass
    _Rand.__name__ = f"RandomUAV_{routing}"
    return _Rand


def make_satellite(face: str, viz: bool = False, swcore: bool = False, pubsub: bool = False,
                   pspeer_id: int | None = None) -> type:
    """
    Return a satellite protocol class for the given face.

    Satellites do NOT use routing mixins; ``swcore`` only enables the
    connect/disconnect/ack behaviour the SwCore core nodes rely on.
    ``pubsub`` adds the contact-only application transport, without core routing.
    """
    BaseSat = make_satellite_protocol(face, swcore=swcore, start_away=pubsub)
    if pubsub:
        if not swcore:
            raise ValueError('Satellite Pub/Sub requires swcore')
        class PubSubSat(DynamicSubscriptionMixin, SensorPublicationMixin, PubSubSatelliteMixin, BaseSat):
            sensor_origin_region = face
            initial_pspeer_id = pspeer_id
        BaseSat = PubSubSat

    if viz:
        class _SatViz(SatVizMixin, BaseSat):
            pass
        _SatViz.__name__ = f"Satellite_{face}_viz"
        return _SatViz

    return BaseSat
