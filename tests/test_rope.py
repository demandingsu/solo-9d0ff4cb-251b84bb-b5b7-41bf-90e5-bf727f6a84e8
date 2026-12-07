"""裁绳求解器与表单解析测试（纯整数运算，不依赖 Flask）。

重点覆盖任务要求的两类自测场景：
- 换上下顺序：同一对扫碰杆，杆的向下占高不同时，最优定向会翻转；
- 多处净距无法同时满足：多对杆 + 绷紧绳长范围导致全部 2^k 定向无解。
另用小规模穷举（绳长整数网格 × 定向）交叉验证求解器的最优值。
"""
import itertools
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.rope import (
    MAX_PAIRS,
    build_tree,
    draft_from_data,
    enumerate_orientations,
    parse_rope_form,
    solve_rope,
    view_from_draft,
)
from app.seed import seed_design


class FormStub(dict):
    def get(self, key, default=None):
        return self[key] if key in self else default


def rod(rid, hangers=None):
    return {"id": rid, "weight": 0, "ornaments": [], "holes": [],
            "hangers": hangers or []}


def hanger(child, pos=0):
    return {"pos": pos, "child_id": child}


def make_design(rods):
    return {"weights": [{"mass": 10, "count": 4}, {"mass": 25, "count": 2}],
            "rods": rods}


def make_data(design, *, height=None, gap=10, ranges=None, pairs=None):
    """按当前设计的边/杆顺序构造提交数据；ranges/height 按杆号或(父,子)身份给出。"""
    tree = build_tree(design)
    height = height or {}
    ranges = ranges or {}
    return {
        "clearance": gap,
        "rod_h": [int(height.get(rid, 0)) for rid in tree["ids"]],
        "rope_min": [ranges[(e["parent"], e["child"])][0] for e in tree["edges"]],
        "rope_max": [ranges[(e["parent"], e["child"])][1] for e in tree["edges"]],
        "pairs": pairs or [],
    }


def verify_result(design, data, result):
    """独立核对 ok 结果：裁绳在范围内、坐标满足树与全部净距、总高与报告一致。"""
    tree = build_tree(design)
    ids = tree["ids"]
    y = result["positions"]
    drop = {rid: data["rod_h"][i] for i, rid in enumerate(ids)}
    range_by_edge = {i: (data["rope_min"][i], data["rope_max"][i])
                     for i in range(len(tree["edges"]))}
    for i, e in enumerate(tree["edges"]):
        cut = y[e["child"]] - y[e["parent"]]
        lo, hi = range_by_edge[i]
        assert lo <= cut <= hi, f"绳 {e} 裁长 {cut} 超出 [{lo},{hi}]"
        assert result["cuts"][i]["cut"] == cut
    for p in result["pair_layout"]:
        u, v = p["upper"], p["lower"]
        assert y[v] - (y[u] + drop[u]) >= data["clearance"], \
            f"杆对 {p['a']}↔{p['b']} 净距不足"
    h = max(y[r] + drop[r] for r in ids)
    assert h == result["min_height"]
    assert result["bottoms"][result["lowest_rod"]] == h
    return h


def brute_force_min_height(design, data):
    """小规模穷举：枚举每条绳的整数长度与每种杆对定向，返回最小总高。"""
    tree = build_tree(design)
    ids = tree["ids"]
    root = tree["root"]
    drop = {rid: data["rod_h"][i] for i, rid in enumerate(ids)}
    edge_ranges = [(data["rope_min"][i], data["rope_max"][i])
                   for i in range(len(tree["edges"]))]
    cut_by_edge_index = [(e["parent"], e["child"]) for e in tree["edges"]]
    best = None
    for cuts in itertools.product(*[range(lo, hi + 1) for lo, hi in edge_ranges]):
        cut_map = {key: cuts[i] for i, key in enumerate(cut_by_edge_index)}
        y = {root: 0}
        stack = [root]
        while stack:
            p = stack.pop()
            for c in tree["children"][p]:
                y[c] = y[p] + cut_map[(p, c)]
                stack.append(c)
        for mask in range(1 << len(data["pairs"])):
            satisfied = True
            for j, pair in enumerate(data["pairs"]):
                a, b = pair["a"], pair["b"]
                upper, lower = (a, b) if ((mask >> j) & 1) == 0 else (b, a)
                if y[lower] - (y[upper] + drop[upper]) < data["clearance"]:
                    satisfied = False
                    break
            if satisfied:
                height = max(y[r] + drop[r] for r in ids)
                best = height if best is None else min(best, height)
    return best


class BasicGeometryTests(unittest.TestCase):
    def test_single_root_height_is_its_own_drop(self):
        d = make_design([rod("T")])
        res = solve_rope(d, make_data(d, height={"T": 40}, gap=5))
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["min_height"], 40)
        self.assertEqual(res["root_id"], "T")
        self.assertEqual(res["positions"], {"T": 0})
        self.assertEqual(res["cuts"], [])
        self.assertEqual(res["lowest_rod"], "T")

    def test_single_edge_uses_shortest_rope_and_counts_child_drop(self):
        d = make_design([rod("T", [hanger("L")]), rod("L")])
        data = make_data(d, height={"T": 10, "L": 40},
                         ranges={("T", "L"): (100, 200)})
        res = solve_rope(d, data)
        self.assertEqual(res["status"], "ok")
        # y_L = 100（取下限）；最低点 L：100 + 40 = 140；T 自身底 10
        self.assertEqual(res["min_height"], 140)
        self.assertEqual(res["cuts"][0]["cut"], 100)
        self.assertEqual(res["positions"], {"T": 0, "L": 100})
        verify_result(d, data, res)

    def test_chain_accumulates_rope_lengths_and_subtree_moves_together(self):
        # T -> A -> C；最短绳分别 50/10；C 下占 5
        d = make_design([
            rod("T", [hanger("A")]),
            rod("A", [hanger("C")]),
            rod("C"),
        ])
        data = make_data(d, height={"C": 5}, gap=0,
                         ranges={("T", "A"): (50, 60), ("A", "C"): (10, 20)})
        res = solve_rope(d, data)
        self.assertEqual(res["status"], "ok")
        self.assertEqual([c["cut"] for c in res["cuts"]], [50, 10])
        self.assertEqual(res["positions"]["A"], 50)
        self.assertEqual(res["positions"]["C"], 60)
        self.assertEqual(res["min_height"], 65)
        verify_result(d, data, res)

    def test_rope_cut_inside_range_when_pair_forces_extra_length(self):
        # 对称绳范围 [100,200]：A 下占 0、B 下占 10、净距 20。
        # A 在上时需 y_B >= y_A + 20 → B 绳由下限 100 拉长到 120；
        # B 在上时 H 同为 130，平局按确定性次序取 A 在上（mask 0）。
        d = make_design([rod("T", [hanger("A"), hanger("B")]),
                         rod("A"), rod("B")])
        data = make_data(d, height={"A": 0, "B": 10}, gap=20,
                         ranges={("T", "A"): (100, 200), ("T", "B"): (100, 200)},
                         pairs=[{"a": "A", "b": "B"}])
        res = solve_rope(d, data)
        self.assertEqual(res["status"], "ok")
        verify_result(d, data, res)
        self.assertEqual(res["mask"], 0)
        self.assertEqual(res["pair_layout"][0]["upper"], "A")
        cuts = {c["child"]: c["cut"] for c in res["cuts"]}
        self.assertEqual(cuts["A"], 100)
        self.assertEqual(cuts["B"], 120)   # 净距迫使 B 绳加长 20
        self.assertEqual(res["pair_layout"][0]["clearance"], 20)
        self.assertEqual(res["min_height"], 130)


class OrientationSwapTests(unittest.TestCase):
    """任务指定自测：换上下顺序。"""

    def _asymmetric_design(self):
        return make_design([rod("T", [hanger("A"), hanger("B")]),
                            rod("A"), rod("B")])

    def test_tall_upper_rod_is_chosen_as_upper_order(self):
        # A 下占 0、绳下限 100；B 下占 100、绳下限 10；净距 10。
        # A 在上：H=210；B 在上：H=120 → 择优让“下占大的 B”在上。
        d = self._asymmetric_design()
        data = make_data(
            d, height={"T": 0, "A": 0, "B": 100}, gap=10,
            ranges={("T", "A"): (100, 1000), ("T", "B"): (10, 1000)},
            pairs=[{"a": "A", "b": "B"}])

        eo = enumerate_orientations(d, data)
        self.assertEqual(eo["status"], "ok")
        masks = {m["mask"]: m for m in eo["masks"]}
        self.assertTrue(masks[0]["feasible"])
        self.assertTrue(masks[1]["feasible"])
        self.assertEqual(masks[0]["orientation"][0]["upper"], "A")
        self.assertEqual(masks[0]["height"], 210)   # A 在上
        self.assertEqual(masks[1]["orientation"][0]["upper"], "B")
        self.assertEqual(masks[1]["height"], 120)   # B 在上

        res = solve_rope(d, data)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["mask"], 1)
        self.assertEqual(res["min_height"], 120)
        layout = res["pair_layout"][0]
        self.assertEqual((layout["a"], layout["b"]), ("A", "B"))
        self.assertEqual((layout["upper"], layout["lower"]), ("B", "A"))
        self.assertEqual(layout["clearance"], 10)
        cuts = {c["child"]: c["cut"] for c in res["cuts"]}
        self.assertEqual(cuts["A"], 120)   # y_A = y_B(10) + d_B(100) + G(10)
        self.assertEqual(cuts["B"], 10)
        verify_result(d, data, res)

    def test_swapping_drop_heights_flips_chosen_order(self):
        # 把两根杆的下占高与绳下限对调：最优顺序应翻转为 A 在上。
        d = self._asymmetric_design()
        data = make_data(
            d, height={"T": 0, "A": 100, "B": 0}, gap=10,
            ranges={("T", "A"): (10, 1000), ("T", "B"): (100, 1000)},
            pairs=[{"a": "A", "b": "B"}])
        res = solve_rope(d, data)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["mask"], 0)
        self.assertEqual(res["min_height"], 120)
        self.assertEqual(res["pair_layout"][0]["upper"], "A")
        self.assertEqual(res["pair_layout"][0]["lower"], "B")
        cuts = {c["child"]: c["cut"] for c in res["cuts"]}
        self.assertEqual(cuts["A"], 10)
        self.assertEqual(cuts["B"], 120)
        verify_result(d, data, res)

    def test_unnatural_order_against_fixed_tree_rope_is_rejected(self):
        # 顶杆 T 与子杆 A 成一对；绳长固定 50，净距 80，A 下占 100。
        # 自然顺序 T 在上也差 30 mm；A 在上更不可能 → 两种顺序都排不出。
        d = make_design([rod("T", [hanger("A")]), rod("A")])
        data = make_data(d, height={"T": 0, "A": 100}, gap=80,
                         ranges={("T", "A"): (50, 50)},
                         pairs=[{"a": "T", "b": "A"}])
        eo = enumerate_orientations(d, data)
        self.assertTrue(all(not m["feasible"] for m in eo["masks"]))
        res = solve_rope(d, data)
        self.assertEqual(res["status"], "infeasible")
        self.assertEqual(res["mask_count"], 2)
        self.assertTrue(any("差 30 mm" in x for x in res["details"]))


class MultiClearanceTests(unittest.TestCase):
    """任务指定自测：多处净距无法同时满足。"""

    def _three_branch_design(self):
        # 受每杆至多 2 子限制：T 下挂 A、B；B 再下挂 C（A/B/C 与 T 共 4 杆）
        return make_design([
            rod("T", [hanger("A"), hanger("B")]),
            rod("A"),
            rod("B", [hanger("C")]),
            rod("C"),
        ])

    def test_three_pairs_tight_ropes_all_orders_fail(self):
        d = self._three_branch_design()
        data = make_data(
            d, height={"T": 0, "A": 100, "B": 100, "C": 100}, gap=30,
            ranges={("T", "A"): (50, 50), ("T", "B"): (50, 50),
                    ("B", "C"): (50, 50)},
            pairs=[{"a": "A", "b": "B"}, {"a": "B", "b": "C"},
                   {"a": "A", "b": "C"}])
        eo = enumerate_orientations(d, data)
        self.assertEqual(eo["status"], "ok")
        self.assertEqual(len(eo["masks"]), 8)
        self.assertTrue(all(not m["feasible"] for m in eo["masks"]))

        res = solve_rope(d, data)
        self.assertEqual(res["status"], "infeasible")
        self.assertEqual(res["pair_count"], 3)
        self.assertEqual(res["mask_count"], 8)
        self.assertIn("8 种", res["reason"])
        joined = "\n".join(res["details"])
        # 每对每方向需要 130 mm，而绷紧路径最多提供 0/50/-50
        self.assertIn("130 mm", joined)
        self.assertTrue(any("差 130 mm" in x for x in res["details"]))

    def test_two_pairs_can_be_satisfied_together(self):
        d = self._three_branch_design()
        data = make_data(
            d, height={"T": 0, "A": 10, "B": 10, "C": 10}, gap=20,
            ranges={("T", "A"): (0, 500), ("T", "B"): (0, 500),
                    ("B", "C"): (0, 500)},
            pairs=[{"a": "A", "b": "B"}, {"a": "B", "b": "C"}])
        res = solve_rope(d, data)
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(len(res["pair_layout"]), 2)
        for p in res["pair_layout"]:
            self.assertGreaterEqual(p["clearance"], 20)
        verify_result(d, data, res)

    def test_twelve_pairs_max_enumeration_performance(self):
        # 32 杆链 + 12 对：4096 种定向，最坏形状也应在数秒内完成
        rods = [rod(f"T{i}", [hanger(f"T{i + 1}")]) for i in range(31)]
        rods.append(rod("T31"))
        d = make_design(rods)
        t = build_tree(d)
        self.assertEqual(len(t["ids"]), 32)
        self.assertEqual(len(t["edges"]), 31)
        pairs = [{"a": f"T{i}", "b": f"T{(i + 7) % 32}"} for i in range(MAX_PAIRS)]
        data = make_data(d, height={f"T{i}": 1 for i in range(32)}, gap=1,
                         ranges={(e["parent"], e["child"]): (0, 100000)
                                 for e in t["edges"]},
                         pairs=pairs)
        t0 = time.time()
        res = solve_rope(d, data)
        elapsed = time.time() - t0
        self.assertIn(res["status"], ("ok", "infeasible"))
        self.assertEqual(res["mask_count"], 1 << MAX_PAIRS)
        self.assertLess(elapsed, 5.0, f"12 对枚举耗时 {elapsed:.2f}s 过长")


class BruteForceCrossCheckTests(unittest.TestCase):
    """小规模穷举与求解器最优值逐项一致。"""

    def _case(self, name, d, data):
        with self.subTest(case=name):
            solver_h = solve_rope(d, data)
            self.assertEqual(solver_h["status"], "ok", solver_h)
            brute_h = brute_force_min_height(d, data)
            self.assertIsNotNone(brute_h)
            self.assertEqual(solver_h["min_height"], brute_h)
            verify_result(d, data, solver_h)

    def test_sibling_pairs_small_grid(self):
        d = make_design([rod("T", [hanger("A"), hanger("B")]),
                         rod("A"), rod("B")])
        data = make_data(d, height={"T": 2, "A": 5, "B": 7}, gap=3,
                          ranges={("T", "A"): (10, 12), ("T", "B"): (20, 22)},
                          pairs=[{"a": "A", "b": "B"}])
        self._case("sibling", d, data)

    def test_chain_with_ancestor_pair(self):
        d = make_design([rod("T", [hanger("A")]),
                         rod("A", [hanger("C")]), rod("C")])
        data = make_data(d, height={"T": 1, "A": 2, "C": 4}, gap=2,
                         ranges={("T", "A"): (5, 7), ("A", "C"): (1, 3)},
                         pairs=[{"a": "T", "b": "C"}])
        self._case("chain-pair", d, data)

    def test_no_pairs_grid(self):
        d = make_design([rod("T", [hanger("A"), hanger("B")]),
                         rod("A"), rod("B")])
        data = make_data(d, height={"T": 0, "A": 8, "B": 3}, gap=0,
                          ranges={("T", "A"): (4, 6), ("T", "B"): (9, 11)})
        self._case("no-pairs", d, data)


class FormParseTests(unittest.TestCase):
    def _seed_like_form(self, **over):
        d = make_design([rod("T", [hanger("L")]), rod("L")])
        form = FormStub({
            "clearance": "20",
            "rod-h-0": "30",
            "rod-h-1": "40",
            "rope-0-min": "100",
            "rope-0-max": "200",
            "pair_count": "0",
        })
        form.update(over)
        return d, form

    def test_valid_form_parses_aligned_data(self):
        d, form = self._seed_like_form(
            pair_count="1", **{"pair-0-a": "T", "pair-0-b": "L"})
        data, errors = parse_rope_form(form, d)
        self.assertEqual(errors, [])
        self.assertEqual(data["clearance"], 20)
        self.assertEqual(data["rod_h"], [30, 40])
        self.assertEqual((data["rope_min"], data["rope_max"]), ([100], [200]))
        self.assertEqual(data["pairs"], [{"a": "T", "b": "L"}])

    def test_missing_clearance_and_height_reported(self):
        d, form = self._seed_like_form(clearance="", **{"rod-h-1": ""})
        _data, errors = parse_rope_form(form, d)
        self.assertTrue(any("统一净距不能为空" in e for e in errors))
        self.assertTrue(any("杆“L”" in e and "高度" in e for e in errors))

    def test_range_min_greater_than_max(self):
        d, form = self._seed_like_form(**{"rope-0-min": "200", "rope-0-max": "100"})
        _data, errors = parse_rope_form(form, d)
        self.assertTrue(any("范围下限 200 mm 大于上限 100 mm" in e for e in errors))

    def test_negative_and_non_integer_rejected(self):
        d, form = self._seed_like_form(clearance="-5", **{"rod-h-0": "abc"})
        _data, errors = parse_rope_form(form, d)
        self.assertTrue(any("净距" in e and "不小于 0" in e for e in errors))
        self.assertTrue(any("杆“T”" in e and "整毫米" in e for e in errors))

    def test_pair_validation_cases(self):
        d, _ = self._seed_like_form()
        # 只选一根
        form = FormStub({"clearance": "1", "rod-h-0": "1", "rod-h-1": "1",
                         "rope-0-min": "1", "rope-0-max": "2",
                         "pair_count": "1", "pair-0-a": "T", "pair-0-b": ""})
        _d2, errors = parse_rope_form(form, d)
        self.assertTrue(any("同时选择两根杆" in e for e in errors))
        # 未知杆 / 同杆 / 重复
        for extra, needle in [
            ({"pair-0-a": "X", "pair-0-b": "L"}, "不在已保存的设计中"),
            ({"pair-0-a": "T", "pair-0-b": "T"}, "同一根杆"),
        ]:
            f = FormStub({"clearance": "1", "rod-h-0": "1", "rod-h-1": "1",
                          "rope-0-min": "1", "rope-0-max": "2",
                          "pair_count": "1", "pair-0-a": "T", "pair-0-b": "L"})
            f.update(extra)
            _d3, errs = parse_rope_form(f, d)
            self.assertTrue(any(needle in e for e in errs), (extra, errs))
        # 重复对（两行同一对，顺序相反也算重复）
        f = FormStub({"clearance": "1", "rod-h-0": "1", "rod-h-1": "1",
                      "rope-0-min": "1", "rope-0-max": "2",
                      "pair_count": "2",
                      "pair-0-a": "T", "pair-0-b": "L",
                      "pair-1-a": "L", "pair-1-b": "T"})
        _d4, errs = parse_rope_form(f, d)
        self.assertTrue(any("重复填写" in e for e in errs))

    def test_more_than_12_pairs_rejected(self):
        d = make_design([rod("T"), rod("L")])
        form = FormStub({
            "clearance": "1", "rod-h-0": "1", "rod-h-1": "1",
            "pair_count": str(MAX_PAIRS + 1),
        })
        for i in range(MAX_PAIRS + 1):
            form[f"pair-{i}-a"] = "T" if i % 2 == 0 else "L"
            form[f"pair-{i}-b"] = "L" if i % 2 == 0 else "T"
        _data, errors = parse_rope_form(form, d)
        self.assertTrue(any(f"最多选择 {MAX_PAIRS} 对" in e for e in errors))

    def test_blank_pair_row_is_skipped(self):
        d, form = self._seed_like_form(pair_count="2",
                                       **{"pair-0-a": "", "pair-0-b": "",
                                          "pair-1-a": "T", "pair-1-b": "L"})
        data, errors = parse_rope_form(form, d)
        self.assertEqual(errors, [])
        self.assertEqual(len(data["pairs"]), 1)


class DraftIdentityTests(unittest.TestCase):
    """草稿按 (父,子) 身份对齐：子杆换上级后新绳范围留空待重填。"""

    def test_view_matches_unchanged_edge_and_blanks_reparented_edge(self):
        # 旧挂法：T -> L, T -> R
        old = make_design([rod("T", [hanger("L"), hanger("R")]),
                           rod("L"), rod("R")])
        data = make_data(old, height={"T": 1, "L": 2, "R": 3}, gap=5,
                         ranges={("T", "L"): (100, 200), ("T", "R"): (80, 160)},
                         pairs=[{"a": "L", "b": "R"}])
        draft = draft_from_data(old, data)
        view_old = view_from_draft(old, draft)
        self.assertEqual(view_old["scalars"]["rope-0-min"], 100)
        self.assertEqual(view_old["scalars"]["rope-1-min"], 80)
        self.assertEqual(view_old["pairs"], [{"a": "L", "b": "R"}])

        # 新挂法：T -> R -> L（L 换了上一级）
        new = make_design([rod("T", [hanger("R")]),
                           rod("L"),
                           rod("R", [hanger("L")])])
        view_new = view_from_draft(new, draft)
        # 新设计边顺序：(T,R) 下标 0 仍命中旧草稿 80/160；(R,L) 下标 1 无记录 → 空
        self.assertEqual([(e["parent"], e["child"]) for e in build_tree(new)["edges"]],
                         [("T", "R"), ("R", "L")])
        self.assertEqual(view_new["scalars"]["rope-0-min"], 80)
        self.assertEqual(view_new["scalars"]["rope-0-max"], 160)
        self.assertIsNone(view_new["scalars"]["rope-1-min"])
        self.assertIsNone(view_new["scalars"]["rope-1-max"])
        # 杆高按杆号保留；杆对仍有效
        self.assertEqual(view_new["scalars"]["rod-h-1"], 2)  # L 在 rods 下标 1
        self.assertEqual(view_new["pairs"], [{"a": "L", "b": "R"}])


class SeedIntegrationTests(unittest.TestCase):
    def test_seed_design_rope_plan_is_solvable(self):
        d = seed_design()
        t = build_tree(d)
        # 种子：T->L、T->R；给宽松范围与合理杆高、一对 L/R
        data = make_data(d, height={"T": 20, "L": 60, "R": 70}, gap=15,
                         ranges={("T", "L"): (120, 260), ("T", "R"): (90, 220)},
                         pairs=[{"a": "L", "b": "R"}])
        res = solve_rope(d, data)
        self.assertEqual(res["status"], "ok", res)
        verify_result(d, data, res)


if __name__ == "__main__":
    unittest.main(verbosity=2)
