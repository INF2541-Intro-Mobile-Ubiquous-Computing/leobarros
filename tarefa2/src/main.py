"""
Simulation entry point — core + satellite topology.

Run with:
    python -m src.main
    python -m src.main --no-viz
    python -m src.main --routing-strategy geocasting
    python -m src.main --force-regen
    python -m src.main --topology star
    python -m src.main --pubsub --no-viz
"""
import logging
import argparse
import random
from utils.metrics.pubsub import PubSubMetrics, collecting
from src.pubsub.metrics_observer import RecoveryObserver
from src.pubsub.radio import PubSubCommunicationHandler
from utils.common.config import REAL_TIME 

from gradysim.simulator.handler.communication import (
    CommunicationHandler,
    CommunicationMedium,
)
from gradysim.simulator.handler.mobility import MobilityHandler
from gradysim.simulator.handler.timer import TimerHandler
from gradysim.simulator.handler.visualization import (
    VisualizationHandler,
    VisualizationConfiguration,
)
from gradysim.simulator.simulation import SimulationBuilder, SimulationConfiguration

from utils.common.config import (
    COMM_RANGE,
    SIMULATION_DURATION,
    FLIGHT_ALT,
    SENSOR_POSITIONS,
    OBSTACLE_CENTER,
    CORE_RIM_NODES,
    CORE_HUB_START,
    CORE_RIM_STARTS,
    CORE_CIRCLE_NODES,
    CORE_CIRCLE_STARTS,
    FACE_NAMES,
    NUM_UAVS,
    NUM_RANDOM_UAVS,
    RANDOM_SEED,
    PUBSUB_ENABLED,
    PSPEER_SLOTS,
    LOG_LEVEL,
    random_uav_starts,
    SAT_OUTER_DIST,
    SENSOR_FIELD_X,
    SENSOR_FIELD_Y,
    sat_start,
    _log_derived,
)

from src.sensor import make_sensor
from utils.common.logging_config import configure_logging
from src.uav import make_core_hub, make_core_rim, make_random_uav, make_satellite


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Resolve CLI options without changing shared configuration values."""
    parser = argparse.ArgumentParser(description="GrADySim core+satellite UAV simulation")
    parser.add_argument(
        "--no-viz",
        action="store_true",
        default=False,
        help="disable the browser visualisation",
    )
    parser.add_argument(
        "--force-regen",
        action="store_true",
        default=False,
        help="Force regeneration of sensor positions",
    )
    parser.add_argument(
        "--routing-strategy",
        choices=("flooding", "dtn", "geocasting", "swcore"),
        default="flooding",
        help="Global UAV routing protocol (applied to core nodes)",
    )
    parser.add_argument(
        "--topology",
        choices=("random", "star", "circle"),
        default="random",
        help=(
            "random: 9 UAVs moving randomly inside the obstacle area (default); "
            "star: rotating hub + 8 rim formation; circle: 9 rotating perimeter nodes"
        ),
    )
    parser.add_argument(
        "--pubsub",
        action="store_true",
        default=PUBSUB_ENABLED,
        help=(
            "enable Pub/Sub configuration; overrides --topology with circle and "
            "--routing-strategy with swcore"
        ),
    )
    args = parser.parse_args(argv)
    if args.pubsub:
        if (len(PSPEER_SLOTS) != 3
                or any(type(slot) is not int or not 0 <= slot < CORE_CIRCLE_NODES
                       for slot in PSPEER_SLOTS)
                or len(set(PSPEER_SLOTS)) != 3):
            parser.error("PSPEER_SLOTS must contain exactly three distinct valid rim indices")
        args.topology = "circle"
        args.routing_strategy = "swcore"
    return args


def main() -> None:
    args = parse_args()
    configure_logging(LOG_LEVEL)
    random.seed(RANDOM_SEED)

    # ── Simulation config ──────────────────────────────────────────────────
    config  = SimulationConfiguration(duration=SIMULATION_DURATION,
                                        real_time=REAL_TIME,)
    builder = SimulationBuilder(config)

    _log_derived(circle=args.topology == 'circle')
    logging.debug(f"Obstacle center:   {OBSTACLE_CENTER}")
    logging.debug(f"Sensors placed:    {len(SENSOR_POSITIONS)}")
    if args.topology == "circle":
        logging.info('[TOPOLOGY] The core has %s nodes evenly spaced on a rotating circle, with no central node.', CORE_CIRCLE_NODES)
    elif args.topology == "star":
        logging.debug(f"UAVs:              {NUM_UAVS}  (1 hub + {CORE_RIM_NODES} rim + 4 satellites)")
    else:
        logging.debug(f"UAVs:              {NUM_RANDOM_UAVS + len(FACE_NAMES)}  "
                     f"({NUM_RANDOM_UAVS} random + {len(FACE_NAMES)} satellites)")
    logging.debug(f"Topology:          {args.topology}")
    logging.debug(f"Routing strategy:  {args.routing_strategy}")
    if args.pubsub:
        logging.debug("Pub/Sub enabled: circle + swcore; sensor contacts and seeded core publication timers.")

    viz = not args.no_viz

    # ── Sensors (static nodes) ─────────────────────────────────────────────
    failure_candidates = []
    for sensor_name, sensor_pos in SENSOR_POSITIONS.items():
        builder.add_node(make_sensor(sensor_name), sensor_pos)

    if args.topology == "circle":
        for k, start in enumerate(CORE_CIRCLE_STARTS):
            CircleClass = make_core_rim(k, routing=args.routing_strategy, viz=viz,
                                       pspeer=args.pubsub and k in PSPEER_SLOTS,
                                       pubsub=args.pubsub, circle=True)
            node_id = builder.add_node(CircleClass, start)
            if args.pubsub and k not in PSPEER_SLOTS:
                failure_candidates.append(node_id)
    elif args.topology == "star":
        # ── Core hub ───────────────────────────────────────────────────────
        HubClass = make_core_hub(routing=args.routing_strategy, viz=viz, pubsub=args.pubsub)
        logging.debug(f"Hub start: {CORE_HUB_START}")
        hub_id = builder.add_node(HubClass, CORE_HUB_START)
        if args.pubsub:
            failure_candidates.append(hub_id)

        # ── Core rim nodes 0..7 ────────────────────────────────────────────
        for k in range(CORE_RIM_NODES):
            RimClass = make_core_rim(k=k, routing=args.routing_strategy, viz=viz,
                                    pspeer=args.pubsub and k in PSPEER_SLOTS, pubsub=args.pubsub)
            logging.debug(f"Rim{k} start: {CORE_RIM_STARTS[k]}")
            rim_id = builder.add_node(RimClass, CORE_RIM_STARTS[k])
            if args.pubsub and k not in PSPEER_SLOTS:
                failure_candidates.append(rim_id)
    else:
        # ── Random core UAVs roaming inside the obstacle zone ──────────────
        for i, start in enumerate(random_uav_starts()):
            RandClass = make_random_uav(routing=args.routing_strategy, viz=viz)
            logging.debug(f"Random{i} start: {start}")
            builder.add_node(RandClass, start)

    # ── Satellites N, E, S, W ─────────────────────────────────────────────
    for face in FACE_NAMES:
        SatClass = make_satellite(
            face=face, viz=viz, swcore=args.routing_strategy == "swcore", pubsub=args.pubsub,
            pspeer_id=None
        )
        start = sat_start(face, start_away=args.pubsub)
        logging.debug(f"Sat-{face} start: {start}")
        builder.add_node(SatClass, start)

    # ── Scene bounds for visualisation ────────────────────────────────────
    if viz:
        padding = 20
        # Include the satellite outer turnaround points
        outer = SAT_OUTER_DIST + 10
        cx, cy = OBSTACLE_CENTER
        viz_config = VisualizationConfiguration(
            x_range=(cx - outer - padding, cx + outer + padding),
            y_range=(cy - outer - padding, cy + outer + padding),
            z_range=(0, FLIGHT_ALT + 20),
            open_browser=True,
        )

    # ── Handlers ───────────────────────────────────────────────────────────
    builder.add_handler(TimerHandler())
    builder.add_handler(MobilityHandler())
    medium = CommunicationMedium(transmission_range=COMM_RANGE)
    radio = (PubSubCommunicationHandler(medium, failure_candidates=failure_candidates)
             if args.pubsub else CommunicationHandler(medium))
    builder.add_handler(radio)
    metrics = PubSubMetrics() if args.pubsub else None
    if metrics is not None:
        builder.add_handler(RecoveryObserver(radio, metrics))
    if viz:
        builder.add_handler(VisualizationHandler(viz_config))

    # ── Run ────────────────────────────────────────────────────────────────
    with collecting(metrics):
        simulation = builder.build()
        # GrADyS-SIM installs its formatter and resets the root level during build.
        configure_logging(LOG_LEVEL)
        simulation.start_simulation()
    if metrics is not None:
        metrics.report()

    logging.info("Simulation complete.")


if __name__ == "__main__":
    main()
