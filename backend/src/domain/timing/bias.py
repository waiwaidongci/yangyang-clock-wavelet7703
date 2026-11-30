"""以检定台为零点的台差估计。

每条换台记录给出同一机芯在两台 ``s``、``t`` 上的均值差 ``d`` 与误差上限
``ε``（约定 ``d = 均值_t − 均值_s``），于是台差 ``b_x``（检定台为 0）满足

::

    d − ε ≤ b_t − b_s ≤ d + ε

写成差分约束的标准形式 ``b_v − b_u ≤ w``：

* ``b_t − b_s ≤ d + ε``        —— 有向边 ``s → t``，权 ``d + ε``
* ``b_s − b_t ≤ ε − d``        —— 有向边 ``t → s``，权 ``ε − d``

固定检定台 ``b_R = 0`` 后，任一可达台 ``x`` 的台差可行域是闭区间：

* 上界 = 原图上 ``R → x`` 的最短路（沿途权值之和）；
* 下界 = 负的原图上 ``x → R`` 最短路，等价于反向图上 ``R → x`` 最短路取负。

图上与检定台不连通的台没有任何约束路径，台差解不出，记为待定。若约束
自相矛盾（出现负环），整个系统无解，除检定台零点外一律待定。最短路用
Bellman–Ford：台架数量有限，且需要显式判别负环，不依赖第三方图算法库。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Mapping

from src.domain.timing.interval import Interval
from src.domain.timing.models import Transfer

ZERO = Decimal(0)


def _edges(transfers):
    """把换台记录展开成 (源, 目标, 权) 差分约束边及其反向边。"""
    edges = []
    nodes = set()
    for transfer in transfers:
        s, t = transfer.source_bench, transfer.target_bench
        d, eps = transfer.mean_diff, transfer.tolerance
        nodes.add(s)
        nodes.add(t)
        edges.append((s, t, d + eps))
        edges.append((t, s, eps - d))
    return nodes, edges


def _bellman_ford(nodes, edges, source):
    """返回 (最短路距离, 可达集合, 是否存在可达负环)。

    不可达节点的距离保持 ``None``。完整松弛 ``|V|−1`` 轮后若还能松弛，
    说明存在从源点可达的负环，约束系统不相容。
    """
    dist = {node: None for node in nodes}
    if source not in dist:
        return dist, frozenset(), False
    dist[source] = ZERO
    for _ in range(len(nodes) - 1):
        changed = False
        for u, v, weight in edges:
            if dist[u] is None:
                continue
            candidate = dist[u] + weight
            if dist[v] is None or candidate < dist[v]:
                dist[v] = candidate
                changed = True
        if not changed:
            break
    negative_cycle = False
    for u, v, weight in edges:
        if dist[u] is not None and (dist[v] is None or dist[u] + weight < dist[v]):
            negative_cycle = True
            break
    reachable = frozenset(node for node, value in dist.items() if value is not None)
    return dist, reachable, negative_cycle


@dataclass(frozen=True)
class BiasResult:
    """台差估计结果。

    ``intervals`` 仅包含能解出可行区间的台；``unknown`` 中的台台差待定。
    检定台恒为零点 ``[0, 0]``。``consistent=False`` 表示换台约束互相矛盾。
    """

    reference: str
    intervals: Mapping[str, Interval]
    unknown: frozenset[str] = field(default_factory=frozenset)
    consistent: bool = True

    def interval_of(self, bench: str) -> Interval | None:
        """返回某台的台差可行区间；解不出时为 ``None``（调用方按待定处理）。"""
        return self.intervals.get(bench)


def estimate_bias(transfers, reference_bench: str) -> BiasResult:
    """根据换台记录估计各台相对检定台的台差可行区间。"""
    nodes, edges = _edges(transfers)
    nodes.add(reference_bench)
    reversed_edges = [(v, u, weight) for u, v, weight in edges]

    upper, reachable, neg_cycle_forward = _bellman_ford(nodes, edges, reference_bench)
    # 反向图最短路 W 给出下界约束 b_R - b_x ≤ W，即 b_x ≥ -W。
    rev_dist, _, neg_cycle_reverse = _bellman_ford(nodes, reversed_edges, reference_bench)

    intervals: dict[str, Interval] = {reference_bench: Interval.point(ZERO)}
    unknown: set[str] = set()
    consistent = not (neg_cycle_forward or neg_cycle_reverse)

    for bench in nodes:
        if bench == reference_bench:
            continue
        if not consistent or bench not in reachable or upper[bench] is None or rev_dist[bench] is None:
            unknown.add(bench)
            continue
        low = -rev_dist[bench]
        high = upper[bench]
        if low > high:
            # 理论上负环检测会先拦住；兜底再判一次，避免吐出空区间。
            unknown.add(bench)
            continue
        intervals[bench] = Interval(low, high)

    return BiasResult(
        reference=reference_bench,
        intervals=intervals,
        unknown=frozenset(unknown),
        consistent=consistent,
    )
