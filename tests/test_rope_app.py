"""裁绳页 Flask 端到端测试：入口、提交、保留输入、收起旧单、重填与场景自测。"""
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app import db as dbmod


def seed_rope_payload(**over):
    """种子设计杆序 T(0),L(1),R(2)；边序 T→L(0)、T→R(1)。"""
    data = {
        "clearance": "20",
        "rod-h-0": "30",   # T
        "rod-h-1": "40",   # L
        "rod-h-2": "50",   # R
        "rope-0-min": "100", "rope-0-max": "200",  # T→L
        "rope-1-min": "80", "rope-1-max": "160",   # T→R
        "pair_count": "0",
    }
    data.update(over)
    return data


def plain_design(rods):
    return {"weights": [{"mass": 10, "count": 4}, {"mass": 25, "count": 2}],
            "rods": rods}


def r(rid, hangers=None):
    return {"id": rid, "weight": 0, "ornaments": [], "holes": [],
            "hangers": hangers or []}


def h(child, pos=0):
    return {"pos": pos, "child_id": child}


class RopeRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "DATABASE": os.path.join(self.tmp.name, "test-rope.sqlite"),
            "WTF_CSRF_ENABLED": False,
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def save_design(self, design):
        with self.app.app_context():
            dbmod.save_design(design)
            dbmod.save_actual({})
            dbmod.save_rope_draft(None)
            dbmod.save_rope_result(None)

    # -- 入口与页面 ---------------------------------------------------------

    def test_design_page_has_rope_entry_and_nav_link(self):
        resp = self.client.get("/design")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn('href="/rope"', body)
        self.assertIn("裁绳", body)
        # 导航也有入口
        rope = self.client.get("/rope")
        self.assertEqual(rope.status_code, 200)
        self.assertIn("裁绳测算", rope.get_data(as_text=True))

    def test_rope_get_renders_saved_seed_edges_and_js(self):
        resp = self.client.get("/rope")
        body = resp.get_data(as_text=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("裁绳与橱窗高度测算", body)
        self.assertIn("杆「T」 的绳 → 下挂杆「L」", body)
        self.assertIn("杆「T」 的绳 → 下挂杆「R」", body)
        self.assertIn('name="rope-0-min"', body)
        self.assertIn('name="rod-h-2"', body)
        self.assertIn('id="pair-template"', body)
        js = self.client.get("/static/rope.js")
        self.assertEqual(js.status_code, 200)
        self.assertIn("MAX_PAIRS", js.get_data(as_text=True))
        js.close()

    # -- 成功计算与持久化 ---------------------------------------------------

    def test_rope_post_success_shows_height_and_cut_list(self):
        resp = self.client.post("/rope", data=seed_rope_payload())
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn('id="rope-result"', body)
        self.assertIn("裁绳单", body)
        # y_L=100（绳0下限），L 底 100+40=140；y_R=80，R 底 130；T 底 30
        self.assertIn('class="hero-height">140</span>', body)
        self.assertIn('class="cut-length"><strong>100</strong></td>', body)
        self.assertIn('class="cut-length"><strong>80</strong></td>', body)
        self.assertIn("杆「L」", body)
        # 结果与草稿已落库：GET 回显数值且仍展示旧单
        got = self.client.get("/rope").get_data(as_text=True)
        self.assertIn('id="rope-result"', got)
        self.assertRegex(got, r'name="rope-0-min"[^>]*value="100"')

    # -- 填不齐：保留输入、收起旧单、提示原因 -------------------------------

    def test_incomplete_post_echoes_inputs_and_collapses_old_sheet(self):
        ok = self.client.post("/rope", data=seed_rope_payload())
        self.assertIn('id="rope-result"', ok.get_data(as_text=True))

        bad = seed_rope_payload(clearance="", **{"rope-0-min": "777",
                                                 "rope-0-max": ""})
        resp = self.client.post("/rope", data=bad)
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        # 原样保留刚填的内容
        self.assertRegex(body, r'name="rope-0-min"[^>]*value="777"')
        # 明确原因
        self.assertIn("统一净距不能为空", body)
        self.assertIn("rope-form-errors", body)
        # 旧单在本次响应中收起
        self.assertNotIn('id="rope-result"', body)
        self.assertIn("旧裁绳单已收起", body)
        # 失败后持久化的旧单也收起；草稿仍是上一次成功的合法值
        got = self.client.get("/rope").get_data(as_text=True)
        self.assertNotIn('id="rope-result"', got)
        self.assertRegex(got, r'name="rope-0-min"[^>]*value="100"')

    # -- 排不出：多处净距无法同时满足 --------------------------------------

    def test_infeasible_tight_pair_retains_inputs_and_reason(self):
        payload = seed_rope_payload(
            clearance="30",
            **{"rod-h-0": "0", "rod-h-1": "100", "rod-h-2": "100",
               "rope-0-min": "50", "rope-0-max": "50",
               "rope-1-min": "50", "rope-1-max": "50",
               "pair_count": "1", "pair-0-a": "L", "pair-0-b": "R"})
        resp = self.client.post("/rope", data=payload)
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn('id="rope-infeasible"', body)
        self.assertIn("排不出", body)
        self.assertIn("2 种", body)
        self.assertIn("差 130 mm", body)
        self.assertNotIn('id="rope-result"', body)
        # 杆对选择与数值保留（selected 回显）
        self.assertIn('value="L" selected', body)
        # GET 仍保留输入（草稿已保存），但不展示旧单/失败面板
        got = self.client.get("/rope").get_data(as_text=True)
        self.assertNotIn('id="rope-result"', got)
        self.assertNotIn('id="rope-infeasible"', got)
        self.assertRegex(got, r'name="rope-0-min"[^>]*value="50"')

    def test_multiple_clearances_unsat_end_to_end(self):
        # T→A、T→B、B→C 四杆；三对扫碰杆全部绷紧
        d = plain_design([
            r("T", [h("A"), h("B")]),
            r("A"),
            r("B", [h("C")]),
            r("C"),
        ])
        self.save_design(d)
        payload = {
            "clearance": "30",
            "rod-h-0": "0", "rod-h-1": "100", "rod-h-2": "100", "rod-h-3": "100",
            "rope-0-min": "50", "rope-0-max": "50",   # T→A
            "rope-1-min": "50", "rope-1-max": "50",   # T→B
            "rope-2-min": "50", "rope-2-max": "50",   # B→C
            "pair_count": "3",
            "pair-0-a": "A", "pair-0-b": "B",
            "pair-1-a": "B", "pair-1-b": "C",
            "pair-2-a": "A", "pair-2-b": "C",
        }
        resp = self.client.post("/rope", data=payload)
        body = resp.get_data(as_text=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('id="rope-infeasible"', body)
        self.assertIn("8 种", body)
        self.assertIn("130 mm", body)

    # -- 换上下顺序端到端 ---------------------------------------------------

    def test_orientation_swap_end_to_end_picks_better_order(self):
        # 与单元测试同一组非对称数据：最优让下占 100 的 B 在上，H=120
        d = plain_design([r("T", [h("A"), h("B")]), r("A"), r("B")])
        self.save_design(d)
        payload = {
            "clearance": "10",
            "rod-h-0": "0", "rod-h-1": "0", "rod-h-2": "100",
            "rope-0-min": "100", "rope-0-max": "1000",  # T→A
            "rope-1-min": "10", "rope-1-max": "1000",   # T→B
            "pair_count": "1", "pair-0-a": "A", "pair-0-b": "B",
        }
        resp = self.client.post("/rope", data=payload)
        body = resp.get_data(as_text=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('id="rope-result"', body)
        self.assertIn('class="hero-height">120</span>', body)
        self.assertIn("上：杆「<strong>B</strong>」", body)
        self.assertIn("下：杆「<strong>A</strong>」", body)
        self.assertIn('class="cut-length"><strong>120</strong></td>', body)  # T→A
        self.assertIn('class="cut-length"><strong>10</strong></td>', body)   # T→B
        self.assertIn("✓ 满足（≥ 10）", body)

    # -- 子杆换上级后绳长范围重填 ------------------------------------------

    def test_reparent_resets_only_changed_edge_range(self):
        # 1) 先用种子挂法成功算过一单（草稿按身份保存）
        ok = self.client.post("/rope", data=seed_rope_payload())
        self.assertIn('id="rope-result"', ok.get_data(as_text=True))

        # 2) 通过设计页保存新挂法：L 从 T 的子杆改为 R 的子杆（T→R→L）
        reparent_form = {
            "weight_a_mass": "10", "weight_a_count": "4",
            "weight_b_mass": "25", "weight_b_count": "2",
            "rod_order": "0,1,2",
            "rod-0-id": "T", "rod-0-weight": "8",
            "rod-0-orn_count": "0", "rod-0-hole_count": "0",
            "rod-0-hanger_count": "1",
            "rod-0-hanger-0-pos": "40", "rod-0-hanger-0-child_id": "R",
            "rod-1-id": "L", "rod-1-weight": "5",
            "rod-1-orn_count": "0", "rod-1-hole_count": "0",
            "rod-1-hanger_count": "0",
            "rod-2-id": "R", "rod-2-weight": "5",
            "rod-2-orn_count": "0", "rod-2-hole_count": "0",
            "rod-2-hanger_count": "1",
            "rod-2-hanger-0-pos": "0", "rod-2-hanger-0-child_id": "L",
        }
        resp = self.client.post("/design", data=reparent_form)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/plan", resp.headers["Location"])

        # 3) 裁绳页边变为 T→R（下标0，沿用旧范围 80/160）与 R→L（下标1，空白）
        body = self.client.get("/rope").get_data(as_text=True)
        self.assertIn("杆「T」 的绳 → 下挂杆「R」", body)
        self.assertIn("杆「R」 的绳 → 下挂杆「L」", body)
        self.assertRegex(body, r'name="rope-0-min"[^>]*value="80"')
        self.assertRegex(body, r'name="rope-0-max"[^>]*value="160"')
        self.assertRegex(body, r'name="rope-1-min"[^>]*value=""')
        self.assertRegex(body, r'name="rope-1-max"[^>]*value=""')
        # 设计变更后旧裁绳单已收起
        self.assertNotIn('id="rope-result"', body)

        # 4) 为重填的 R→L 绳补范围后可重新算出新单：H=220
        refill = {
            "clearance": "20",
            "rod-h-0": "30", "rod-h-1": "40", "rod-h-2": "50",  # T,L,R 杆序
            "rope-0-min": "80", "rope-0-max": "160",   # T→R
            "rope-1-min": "100", "rope-1-max": "200",  # R→L 新填
            "pair_count": "0",
        }
        done = self.client.post("/rope", data=refill)
        dbody = done.get_data(as_text=True)
        self.assertIn('id="rope-result"', dbody)
        # y_R=80；y_L=80+100=180；L 底 180+40=220
        self.assertIn('class="hero-height">220</span>', dbody)

    # -- 前置条件：无设计 / 挂法非法 ---------------------------------------

    def test_rope_empty_design_shows_prompt(self):
        self.save_design(plain_design([]))
        body = self.client.get("/rope").get_data(as_text=True)
        self.assertIn("还没有可测算的吊饰设计", body)
        self.assertIn('href="/design"', body)

    def test_rope_invalid_tree_shows_design_error(self):
        cyc = plain_design([
            r("T", [h("L")]),
            r("L", [h("T")]),
        ])
        self.save_design(cyc)
        resp = self.client.get("/rope")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn("不是一棵完整的单根树", body)
        self.assertIn("循环", body)

    def test_unknown_rod_pair_rejected(self):
        payload = seed_rope_payload(
            pair_count="1", **{"pair-0-a": "T", "pair-0-b": "NOPE"})
        resp = self.client.post("/rope", data=payload)
        body = resp.get_data(as_text=True)
        self.assertIn("不在已保存的设计中", body)
        self.assertIn("rope-form-errors", body)
        self.assertNotIn('id="rope-result"', body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
