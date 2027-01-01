"""Grenzen der Aussagen: Alles, was README, App und Preset-Hilfetexte über Gleichstandsregel, Bypass-Endpunkt, Barbell-Budgets, α* jenseits des Sweeps, die β_c-Form und die Mittelwerte sagen."""

import random
import statistics

import pytest

import haer_algorithm as A
import haer_constants as C
import haer_evaluation as ev
import haer_scenario as S
from test_evaluation import _alpha_deltas, _diverse_instances_for_alpha_mean


def _adj(inst):
    return A.adjacency(inst.n, inst.edges)


@pytest.fixture(scope="module")
def city():
    return _adj(S.generate(10, 0.2, "grid", 35))


@pytest.fixture(scope="module")
def ba():
    return _adj(S.barabasi_albert_instance(150, 2, 4, 35))


def _relabel(adj, perm):
    out = [[] for _ in adj]
    for u, nbrs in enumerate(adj):
        out[perm[u]] = sorted(perm[v] for v in nbrs)
    return out


def _numberings(n, count=200):
    for s in range(count):
        perm = list(range(n))
        random.Random(s).shuffle(perm)
        yield perm


def _over_numberings(before, after):
    """(Mittel vorher, Mittel nachher, Zahl der Anstiege, Zahl der Rückgänge) von R über 200 Nummerierungen der Knoten."""
    b, a = [], []
    for perm in _numberings(len(before)):
        b.append(ev.robustness_R(_relabel(before, perm)))
        a.append(ev.robustness_R(_relabel(after, perm)))
    return statistics.mean(b), statistics.mean(a), sum(y - x > 1e-12 for x, y in zip(b, a)), sum(x - y > 1e-12 for x, y in zip(b, a))


def _approx(x, abs_tol=0.0005):
    return pytest.approx(x, abs=abs_tol)


def test_standard_city_network_is_not_connected(city):
    assert sorted(A.components(city), reverse=True) == [97, 1, 1, 1]


@pytest.mark.parametrize("strategy, mean_after, rise, fall", [("random", 0.189, 162, 38), ("bypass", 0.186, 155, 44), ("schneider", 0.204, 195, 5)])
def test_r_change_on_the_city_network_depends_on_the_tie_rule(city, strategy, mean_after, rise, fall):
    new = ev.apply_strategy(city, strategy, 8, 150, 35)[0]
    before, after, up, down = _over_numberings(city, new)
    assert before == _approx(0.181) and after == _approx(mean_after)
    assert (up, down) == (rise, fall)


@pytest.mark.parametrize("strategy, trials, mean_after", [("random", 150, 0.123), ("schneider", 400, 0.142)])
def test_r_gain_on_the_scale_free_network_over_numberings(ba, strategy, trials, mean_after):
    new = ev.apply_strategy(ba, strategy, 8, trials, 35)[0]
    before, after, up, down = _over_numberings(ba, new)
    assert before == _approx(0.114) and after == _approx(mean_after)
    assert (up, down) == (200, 0)


@pytest.mark.parametrize("budget, alpha", [(8, 31.0), (20, 54.0)])
def test_scale_free_bypass_only_adds_edges_at_the_first_target(ba, budget, alpha):
    degrees = [len(a) for a in ba]
    assert max(degrees) == degrees[0] == 28 and degrees.count(28) == 1
    new, added = A.harden_critical_bypass(ba, budget)
    assert len(added) == budget and all(0 in edge for edge in added)
    for perm in list(_numberings(len(ba), 10)):
        assert ev.robustness_R(_relabel(new, perm)) == ev.robustness_R(_relabel(ba, perm))
    assert ev.critical_alpha(new) is None                                                  # über dem Sweep bis 20
    assert A.critical_tolerance(new, [ev.highest_load_node(new)], range(20, 70)) == alpha


@pytest.mark.parametrize("k", [3, 4, 5, 8, 12, 20])
def test_barbell_keeps_an_articulation_point_up_to_budget_k_minus_1(k):
    adj = _adj(S.barbell_instance(k))
    for budget in range(1, k):
        low = A.low_link(A.harden_critical_bypass(adj, budget)[0])
        assert not low.bridges and low.articulation
    low = A.low_link(A.harden_critical_bypass(adj, k)[0])
    assert not low.bridges and not low.articulation


def test_barbell_k8_r_rises_once_the_articulation_point_is_gone():
    adj = _adj(S.barbell_instance(8))
    assert ev.robustness_R(A.harden_critical_bypass(adj, 7)[0]) == _approx(0.25)
    assert ev.robustness_R(A.harden_critical_bypass(adj, 8)[0]) == _approx(0.2773)


def _bypass_at_the_other_end(adj, b):
    """Wie `harden_critical_bypass`, aber der Umweg setzt am kleineren Endpunkt u der belasteten Kante an."""
    nbrs = [set(a) for a in adj]
    for _ in range(b):
        _, load, _ = A.betweenness_brandes([sorted(s) for s in nbrs])
        for (u, v), _load in A._ranked_by_load(load.items()):
            candidates = sorted(w for w in nbrs[u] if w != v and w not in nbrs[v])
            if candidates:
                nbrs[v].add(candidates[0])
                nbrs[candidates[0]].add(v)
                break
    return [sorted(s) for s in nbrs]


@pytest.mark.parametrize("budget, r_doc, alpha_doc, r_other, alpha_other", [(8, 0.2058, 3.6, 0.2125, 2.8), (20, 0.2015, 9.4, 0.2251, 5.2)])
def test_bypass_depends_on_the_chosen_endpoint(city, budget, r_doc, alpha_doc, r_other, alpha_other):
    documented = A.harden_critical_bypass(city, budget)[0]
    other = _bypass_at_the_other_end(city, budget)
    assert ev.robustness_R(documented) == _approx(r_doc) and ev.critical_alpha(documented) == _approx(alpha_doc)
    assert ev.robustness_R(other) == _approx(r_other) and ev.critical_alpha(other) == _approx(alpha_other)


@pytest.mark.parametrize("network, trials, replaced, total", [("city", 150, 39, 144), ("ba", 400, 116, 296)])
def test_swaps_replace_this_many_edges(request, network, trials, replaced, total):
    adj = request.getfixturevalue(network)
    new = A.harden_schneider(adj, trials, 35)[0]
    before = {(u, v) for u in range(len(adj)) for v in adj[u] if u < v}
    after = {(u, v) for u in range(len(new)) for v in new[u] if u < v}
    assert (len(before - after), len(before)) == (replaced, total)


def _beta_c_with_excess_degree(adj):
    degrees = [len(a) for a in adj]
    k1, k2 = statistics.mean(degrees), statistics.mean(d * d for d in degrees)
    return C.MU_FOR_BETA_C * k1 / (k2 - k1)


@pytest.mark.parametrize("strategy", ["random", "bypass", "schneider"])
def test_the_other_beta_c_form_changes_values_but_not_directions(city, strategy):
    new = ev.apply_strategy(city, strategy, 8, 150, 35)[0]
    assert _beta_c_with_excess_degree(city) == _approx(0.1367, 0.00005)
    simple = A.epidemic_threshold_prediction(new, C.MU_FOR_BETA_C) - A.epidemic_threshold_prediction(city, C.MU_FOR_BETA_C)
    other = _beta_c_with_excess_degree(new) - _beta_c_with_excess_degree(city)
    assert (simple > 1e-12, simple < -1e-12) == (other > 1e-12, other < -1e-12)


def test_alpha_mean_over_24_mixed_instances():
    deltas = _alpha_deltas("bypass", _diverse_instances_for_alpha_mean(24))
    assert len(deltas) == 22 and statistics.mean(deltas) == _approx(1.2, 0.05)


def test_alpha_mean_over_80_mixed_instances():
    instances = _diverse_instances_for_alpha_mean(80)
    deltas = _alpha_deltas("bypass", instances)
    assert len(deltas) == 75 and statistics.mean(deltas) == _approx(1.9, 0.05)
    assert (sum(d > 1e-9 for d in deltas), sum(d < -1e-9 for d in deltas)) == (39, 8)
    for strategy, sd in (("random", 2.1), ("schneider", 2.9)):
        other = _alpha_deltas(strategy, instances)
        assert statistics.mean(other) == _approx(0.3, 0.05) and statistics.pstdev(other) == _approx(sd, 0.05)
