"""Simulation instrumentation only: inspect state, never change protocol decisions."""
from gradysim.simulator.handler.interface import INodeHandler


class RecoveryObserver(INodeHandler):
    def __init__(self, radio, metrics):
        self.radio = radio
        self.metrics = metrics
        self.nodes = {}
        self.previous_paths = {}

    @staticmethod
    def get_label():
        return 'pubsub_recovery_observer'

    def register_node(self, node):
        self.nodes[node.id] = node

    def inject(self, event_loop):
        self.loop = event_loop
        event_loop.schedule_event(0.05, self.sample, 'observe recovery')

    def sample(self):
        now = self.loop.current_time
        protocols = {n: node.protocol_encapsulator.protocol for n, node in self.nodes.items()}
        peers = {n: p for n, p in protocols.items() if hasattr(p, 'pspeer_service')}
        subscribers = {n for n, p in protocols.items() if getattr(p, '_client_subscriptions', {})}
        paths = {(peer, sub): p._mesh_rt.get(sub, {}).get('path', ())
                 for peer, p in peers.items() for sub in subscribers if sub != peer}
        for outage in self.radio.outages[len(self.metrics.recoveries):]:
            pairs = [list(pair) for pair, path in self.previous_paths.items()
                     if outage['node'] in path[1:-1]]
            self.metrics.recoveries.append(dict(outage, pairs=pairs,
                                                route_recovered_at=None, recovered_at=None))
        states = [(dict(p.pspeer_service._subscription_versions),
                   dict(p.pspeer_service._subscriptions._subscriptions)) for p in peers.values()]
        synchronized = bool(states) and all(state == states[0] for state in states[1:])
        for record in self.metrics.recoveries:
            if not record['pairs'] or record['recovered_at'] is not None:
                continue
            restored = all(paths.get(tuple(pair)) and not any(self.radio.is_unavailable(n)
                           for n in paths[tuple(pair)]) for pair in record['pairs'])
            if restored:
                if record['route_recovered_at'] is None:
                    record['route_recovered_at'] = now
                if synchronized:
                    record['recovered_at'] = now
        self.previous_paths = paths
        self.loop.schedule_event(round(now + 0.05, 8), self.sample, 'observe recovery')
