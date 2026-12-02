"""Run isolated Pub/Sub duration experiments and retain every native metric.

From tarefa2: ../.venv/Scripts/python.exe tests/run_duration_experiments.py
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def worker(duration, seed, output):
    sys.path.insert(0, str(ROOT))
    from utils.common import config
    # Set before importing protocols: several capture configuration at import.
    config.SIMULATION_DURATION = duration
    config.REAL_TIME = False
    config.PUBSUB_SEED = seed
    config.PUBSUB_FAILURE_SEED = seed
    config.LOG_LEVEL = 'WARNING'
    from src import main
    from utils.metrics.pubsub import PubSubMetrics

    class SavedMetrics(PubSubMetrics):
        def report(self, path=None):
            return super().report(str(output))

    main.PubSubMetrics = SavedMetrics
    sys.argv = ['main', '--pubsub', '--no-viz']
    main.main()


def consolidate(folder, runs, metadata):
    groups = []
    for duration in sorted({r['duration_seconds'] for r in runs}):
        selected = [r for r in runs if r['duration_seconds'] == duration]
        values = [r['metrics']['mdr_percent'] for r in selected]
        groups.append(dict(duration_seconds=duration, runs=len(selected),
                           mdr_mean=statistics.mean(values),
                           mdr_stdev=statistics.stdev(values) if len(values) > 1 else None,
                           mdr_min=min(values), mdr_max=max(values),
                           mdr_pooled=100 * sum(r['metrics']['fully_delivered'] for r in selected)
                           / sum(r['metrics']['eligible_publications'] for r in selected)))
    (folder / 'resultados-consolidados.json').write_text(
        json.dumps(dict(metadata=metadata, by_duration=groups, runs=runs), indent=2,
                   ensure_ascii=False, allow_nan=False), encoding='utf-8')
    best = max(groups, key=lambda g: g['mdr_mean'])
    baseline = next((g for g in groups if g['duration_seconds'] == 300), None)
    lines = [
        'TAREFA 2 — EXPERIMENTOS DE DURAÇÃO (27/11/2026)',
        '',
        f'Execuções concluídas: {len(runs)}. Melhor duração observada por MDR médio: '
        f'{best["duration_seconds"]:g} s ({best["mdr_mean"]:.3f}%).',
        'Resultado exploratório restrito às durações e sementes testadas.',
        '',
        'MÉTODO',
        'Cenário real de src.main: Pub/Sub, circle, SwCore, sem visualização.',
        'Cada execução usa um processo novo. Apenas duração, sementes Pub/Sub e de falhas,',
        'velocidade de execução e nível de log são substituídos em memória.',
        'REAL_TIME=False remove a espera de relógio; as unidades continuam sendo segundos simulados.',
        'Tráfego, mobilidade, sensores, alcance, buffers e intervalos seguem config-usada.py.txt.',
        'As mesmas sementes são pareadas entre durações; não são repetições idênticas.',
        'PUBSUB_SEED e PUBSUB_FAILURE_SEED variam juntas. RANDOM_SEED e SENSOR_SEED ficam em 2056.',
        'PYTHONHASHSEED=0. Código e configuração originais não são editados pelo executor.',
        'Hashes SHA-256 dos fontes, versões e horários UTC constam no JSON consolidado.',
        '',
        'MDR = 100 * publicações integralmente entregues / publicações elegíveis.',
        'Elegibilidade inclui novas assinaturas que solicitam histórico durante a execução.',
        'Publicação sem assinantes é excluída. Uma entrega individual não basta para completar uma publicação.',
        'Publicações e assinaturas continuam até o corte: não há período extra de drenagem.',
        'Alongar a simulação altera também a carga e o conjunto de destinatários esperados.',
        '',
        'CONSOLIDAÇÃO POR DURAÇÃO',
        'Duração(s) | N | MDR médio(%) | Desvio amostral(pp) | Mínimo(%) | Máximo(%) | MDR agrupado(%)',
    ]
    for g in groups:
        sd = f'{g["mdr_stdev"]:.3f}' if g['mdr_stdev'] is not None else 'N/A'
        lines.append(f'{g["duration_seconds"]:g} | {g["runs"]} | {g["mdr_mean"]:.3f} | '
                     f'{sd} | {g["mdr_min"]:.3f} | {g["mdr_max"]:.3f} | {g["mdr_pooled"]:.3f}')
    lines += ['', 'MDR médio: média aritmética das execuções; MDR agrupado: razão das somas.',
              'Desvio entre sementes é descritivo, não intervalo de confiança.', '',
              'MÉTRICAS POR EXECUÇÃO',
              'Duração | Semente | Publicações | Elegíveis | Completas | MDR(%) | Entregas | Fora de ordem(%) | '
              'Latência média/p95/p99(s) | Hops média/p95/p99 | Recuperação média/p95/p99(s) | '
              'Falhas/recuperadas/não resolvidas | Tempo real(s)']
    def dist(d):
        return '/'.join('N/A' if d[k] is None else f'{d[k]:.3f}' for k in ('mean', 'p95', 'p99'))
    for r in runs:
        m = r['metrics']
        lines.append(f'{r["duration_seconds"]:g} | {r["seed"]} | {m["publications"]} | '
                     f'{m["eligible_publications"]} | {m["fully_delivered"]} | {m["mdr_percent"]:.3f} | '
                     f'{m["deliveries"]} | {m["out_of_order_percent"]:.3f} | '
                     f'{dist(m["latency_seconds"])} | {dist(m["transport_hops"])} | '
                     f'{dist(m["recovery_seconds"])} | '
                     f'{m["outages"]}/{m["recovery_seconds"]["count"]}/{m["unresolved_outages"]} | '
                     f'{r["wall_seconds"]:.2f}')
    lines += ['', 'INTERPRETAÇÃO']
    if baseline:
        lines.append(f'A melhor média difere da referência de 300 s em '
                     f'{best["mdr_mean"] - baseline["mdr_mean"]:+.3f} pontos percentuais.')
        by_key = {(r['duration_seconds'], r['seed']): r['metrics'] for r in runs}
        for seed in metadata['seeds']:
            before = by_key.get((300, seed))
            after = by_key.get((best['duration_seconds'], seed))
            if before and after:
                lines.append(f'Semente {seed}: 300 s = {before["mdr_percent"]:.3f}%; '
                             f'{best["duration_seconds"]:g} s = {after["mdr_percent"]:.3f}%; '
                             f'diferença = {after["mdr_percent"] - before["mdr_percent"]:+.3f} pp.')
    if len(groups) > 1:
        increasing = all(a['mdr_mean'] < b['mdr_mean'] for a, b in zip(groups, groups[1:]))
        lines.append('A média de MDR cresceu em todas as durações testadas.' if increasing else
                     'A média de MDR não cresceu estritamente em todas as durações testadas.')
    lines.append(f'Para priorizar MDR neste cenário, usar {best["duration_seconds"]:g} s como '
                 'duração de avaliação entre as opções ensaiadas, considerando o maior custo de execução.')
    pending = [(r, outage) for r in runs for outage in r['metrics']['recovery_details']
               if outage['pairs'] and outage['recovered_at'] is None]
    if pending:
        lines.append('Recuperações pendentes no encerramento (início da falha / corte da simulação):')
        for r, outage in pending:
            lines.append(f'  Semente {r["seed"]}: {outage["start"]:g} / '
                         f'{r["duration_seconds"]:g} s; fim previsto da indisponibilidade '
                         f'{outage["end"]:g} s.')
        lines.append('Falhas iniciadas no próprio corte não dispõem de janela para observar recuperação.')
        lines.append('A inclusão de eventos no instante exato do corte pode variar com a ordem dos eventos.')
    lines += ['A melhor duração é a melhor entre as testadas; não demonstra um ótimo global.',
              'Três sementes por duração não permitem afirmar significância estatística ou garantia universal.',
              'Latência e hops descrevem somente entregas observadas; não incluem perdas como valores infinitos.',
              'Recuperação mede rotas e sincronização de assinaturas, não confirmação fim a fim.',
              'Percentis são os nativos de cada execução; não foram promediados como percentis globais.',
              'A avaliação histórica de 59,091% é uma execução arquivada; a referência deste lote é a nova média de 300 s.',
              '', 'REPRODUÇÃO (a partir de tarefa2; destino deve ser novo)',
              '../.venv/Scripts/python.exe -B tests/run_duration_experiments.py '
              '--durations ' + ' '.join(f'{d:g}' for d in metadata['durations']) +
              ' --seeds ' + ' '.join(str(s) for s in metadata['seeds']) + ' --output docs/novo-experimento',
              '', 'Arquivos duration-*_seed-*.json: métricas nativas completas, incluindo cada falha.',
              'resultados-consolidados.json: todas as execuções, agregados e proveniência.',
              'Validação: término sem erro, contagens coerentes, latências contadas por entrega e MDR recalculado.',
              '']
    (folder / 'RESUMO_RESULTADOS.txt').write_text('\n'.join(lines), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--durations', type=float, nargs='+', default=[150, 300, 600, 1200])
    parser.add_argument('--seeds', type=int, nargs='+', default=[2056, 2057, 2058])
    parser.add_argument('--output', type=Path, default=ROOT / 'docs' / 'experimentos-duracao-2026-11-27')
    parser.add_argument('--worker', action='store_true')
    args = parser.parse_args()
    if any(not 0 < d < float('inf') for d in args.durations):
        parser.error('Durations must be finite and positive')
    if args.worker:
        worker(args.durations[0], args.seeds[0], args.output)
        return
    folder = args.output.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    sources = sorted([*ROOT.glob('src/**/*.py'), *ROOT.glob('utils/**/*.py')])
    metadata = dict(started_utc=datetime.now(timezone.utc).isoformat(),
                    python=sys.version, gradysim=importlib.metadata.version('gradysim'),
                    durations=args.durations, seeds=args.seeds, pythonhashseed='0',
                    overrides={'REAL_TIME': False, 'LOG_LEVEL': 'WARNING',
                               'PUBSUB_SEED': 'seed', 'PUBSUB_FAILURE_SEED': 'seed'},
                    fixed_seeds={'RANDOM_SEED': 2056, 'SENSOR_SEED': 2056},
                    source_sha256={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                   for p in sources})
    (folder / 'config-usada.py.txt').write_bytes((ROOT / 'utils/common/config.py').read_bytes())
    runs = []
    for duration in args.durations:
        for seed in args.seeds:
            name = f'duration-{duration:g}_seed-{seed}'
            target = folder / (name + '.json')
            command = [sys.executable, '-B', str(Path(__file__).resolve()), '--worker',
                       '--durations', str(duration), '--seeds', str(seed), '--output', str(target)]
            started = time.perf_counter()
            with (folder / (name + '.log')).open('w', encoding='utf-8') as log:
                subprocess.run(command, cwd=ROOT, env=dict(os.environ, PYTHONHASHSEED='0'),
                               stdout=log, stderr=subprocess.STDOUT, check=True)
            metrics = json.loads(target.read_text(encoding='utf-8'))
            assert metrics['fully_delivered'] <= metrics['eligible_publications'] <= metrics['publications']
            assert metrics['latency_seconds']['count'] == metrics['deliveries']
            assert abs(metrics['mdr_percent'] - 100 * metrics['fully_delivered']
                       / metrics['eligible_publications']) < 1e-9
            runs.append(dict(duration_seconds=duration, seed=seed,
                             wall_seconds=time.perf_counter() - started, metrics=metrics))
            consolidate(folder, runs, metadata)
            print(f'{name}: MDR={metrics["mdr_percent"]:.3f}% ({runs[-1]["wall_seconds"]:.1f}s wall)', flush=True)
    metadata['finished_utc'] = datetime.now(timezone.utc).isoformat()
    consolidate(folder, runs, metadata)


if __name__ == '__main__':
    main()
