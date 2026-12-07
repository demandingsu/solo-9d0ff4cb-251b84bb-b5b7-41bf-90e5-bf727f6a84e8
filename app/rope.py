"""裁绳长度与橱窗最小高度求解（纯整数差分约束 + 杆对定向枚举）。

几何模型（全部尺寸为整毫米；纵向坐标 ``y`` 自顶杆杆线向下为正，顶杆 ``y=0``）：

- 横杆树的每条挂点边 ``p -> c`` 就是一条“下挂绳”，绳长即两杆杆线的纵向间距
  ``L_e = y[c] - y[p]``；教师填写可剪范围 ``[lo_e, hi_e]``，故
  ``lo_e <= y[c] - y[p] <= hi_e``。绳长改变时，子杆及其下整支一起升降，
  正好对应树上的路径求和。
- 每根杆 ``r`` 连纸饰向下占的高度为 ``d_r``（教师填写），该杆这支的最低点为
  ``y[r] + d_r``；整件从顶杆量到最低点的总高为 ``H = max_r(y[r] + d_r)``。
- 统一净距 ``G``：对教师选出的扫碰杆对 ``{a, b}``（最多 12 对），若 ``u`` 在上、
  ``v`` 在下，则上方杆连纸饰的最低点到下方杆须留足净距：
  ``y[v] - (y[u] + d[u]) >= G``，即 ``y[v] >= y[u] + d[u] + G``。
- 每对杆哪根在上都行：``k`` 对共 ``2^k`` 种定向（``k <= 12``，最多 4096 种）。
- 固定一种定向后，所有约束都是 ``y[v] >= y[u] + w`` 形式的差分约束。
  从顶杆做最长路 Bellman-Ford：无正环时收敛得到的距离就是满足全部约束的
  最小（逐点最低）纵向坐标，此时的 ``H`` 即该定向下的最小总高；
  有正环说明该定向排不出。最后在全部定向中取 ``H`` 最小者，
  裁绳单即 ``L_e = y[c] - y[p]``。

全程整数运算，无浮点误差。
"""
from __future__ import annotations

from typing import Any

from .solver import validate_design

MAX_PAIRS = 12


# ---------------------------------------------------------------------------
# 横杆树视图
# ---------------------------------------------------------------------------

def build_tree(design: dict) -> dict:
    """从已保存设计中提取挂法树：边按杆在 design.rods 中的顺序、挂点顺序排列。"""
    rods = list(design.get("rods") or [])
    by_id = {r["id"]: r for r in rods if isinstance(r, dict) and r.get("id")}
    ids = [r["id"] for r in rods if isinstance(r, dict) and r.get("id")]

    edges: list[dict] = []
    children: dict[str, list[str]] = {rid: [] for rid in ids}
    parent: dict[str, str] = {}
    for rod in rods:
        if not isinstance(rod, dict) or not rod.get("id"):
            continue
        pid = rod["id"]
        for h in rod.get("hangers", []) if isinstance(rod.get("hangers"), list) else []:
            if not isinstance(h, dict):
                continue
            cid = h.get("child_id")
            if not cid or cid not in by_id:
                continue
            edges.append({"parent": pid, "child": cid, "pos": h.get("pos")})
            children.setdefault(pid, []).append(cid)
            parent[cid] = pid

    roots = [rid for rid in ids if rid not in parent]
    root = roots[0] if roots else (ids[0] if ids else None)
    return {
        "ids": ids,
        "by_id": by_id,
        "edges": edges,
        "children": children,
        "parent": parent,
        "root": root,
    }


# ---------------------------------------------------------------------------
# 表单解析
# ---------------------------------------------------------------------------

def _required_int(form: Any, name: str, label: str, errors: list[str],
                  minimum: int | None = None) -> int | None:
    raw = form.get(name, "")
    if raw is None or str(raw).strip() == "":
        errors.append(f"{label}不能为空。")
        return None
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        errors.append(f"{label}必须是整毫米，当前填写为“{raw}”。")
        return None
    if minimum is not None and value < minimum:
        errors.append(f"{label}须为不小于 {minimum} 的整数（毫米）。")
    return value


def parse_pairs(form: Any, ids: list[str], errors: list[str]) -> list[dict]:
    """解析动态杆对行；整行全空跳过，只填一根/引用未知杆/同杆/重复均报错。"""
    raw_count = form.get("pair_count", "0") or "0"
    try:
        count = max(0, int(str(raw_count).strip()))
    except (TypeError, ValueError):
        count = 0

    pairs: list[dict] = []
    seen: set[tuple[str, str]] = set()
    id_set = set(ids)
    for i in range(count):
        a = str(form.get(f"pair-{i}-a", "") or "").strip()
        b = str(form.get(f"pair-{i}-b", "") or "").strip()
        if not a and not b:
            continue
        row_no = i + 1
        if not a or not b:
            errors.append(f"扫碰杆对第 {row_no} 行需要同时选择两根杆。")
            continue
        if a not in id_set:
            errors.append(f"扫碰杆对第 {row_no} 行的杆“{a}”不在已保存的设计中。")
        if b not in id_set:
            errors.append(f"扫碰杆对第 {row_no} 行的杆“{b}”不在已保存的设计中。")
        if a == b:
            errors.append(f"扫碰杆对第 {row_no} 行不能把同一根杆“{a}”选两次。")
        key = tuple(sorted((a, b)))
        if key in seen:
            errors.append(f"扫碰杆对“{a} ↔ {b}”重复填写，同一对只需选一次。")
        seen.add(key)
        if a in id_set and b in id_set and a != b:
            pairs.append({"a": a, "b": b})

    if count > MAX_PAIRS:
        errors.append(f"转动扫碰杆对最多选择 {MAX_PAIRS} 对，当前提交了 {count} 行。")
    if len(pairs) > MAX_PAIRS:
        errors.append(f"转动扫碰杆对最多 {MAX_PAIRS} 对，当前有效杆对有 {len(pairs)} 对。")
    return pairs


def parse_rope_form(form: Any, design: dict) -> tuple[dict, list[str]]:
    """把裁绳页表单解析为按下标对齐的 data（与当前设计的杆/边顺序一致）。"""
    errors: list[str] = []
    tree = build_tree(design)
    ids = tree["ids"]
    edges = tree["edges"]

    clearance = _required_int(form, "clearance", "统一净距", errors, minimum=0)

    rod_h: list[int | None] = []
    for i, rid in enumerate(ids):
        rod_h.append(_required_int(
            form, f"rod-h-{i}", f"杆“{rid}”连纸饰向下占的高度", errors, minimum=0))

    rope_min: list[int | None] = []
    rope_max: list[int | None] = []
    for i, e in enumerate(edges):
        label = f"绳“{e['parent']}→{e['child']}”可剪长度范围"
        lo = _required_int(form, f"rope-{i}-min", f"{label}下限", errors, minimum=0)
        hi = _required_int(form, f"rope-{i}-max", f"{label}上限", errors, minimum=0)
        rope_min.append(lo)
        rope_max.append(hi)
        if lo is not None and hi is not None and lo > hi:
            errors.append(
                f"绳“{e['parent']}→{e['child']}”的范围下限 {lo} mm 大于上限 {hi} mm。")

    pairs = parse_pairs(form, ids, errors)

    data = {
        "clearance": clearance if clearance is not None else 0,
        "rod_h": [h if h is not None else 0 for h in rod_h],
        "rope_min": [v if v is not None else 0 for v in rope_min],
        "rope_max": [v if v is not None else 0 for v in rope_max],
        "pairs": pairs,
    }
    return data, errors


def draft_from_data(design: dict, data: dict) -> dict:
    """把下标对齐的提交数据转成按杆号/边身份存储的草稿（设计改挂法后可精确对齐）。"""
    tree = build_tree(design)
    return {
        "clearance": data["clearance"],
        "rod_heights": {rid: data["rod_h"][i] for i, rid in enumerate(tree["ids"])},
        "rope_ranges": [
            {"parent": e["parent"], "child": e["child"],
             "min": data["rope_min"][i], "max": data["rope_max"][i]}
            for i, e in enumerate(tree["edges"])
        ],
        "pairs": [{"a": p["a"], "b": p["b"]} for p in data["pairs"]],
    }


def view_from_draft(design: dict, draft: dict | None) -> dict:
    """把身份存储的草稿对齐到当前设计下标；当前挂法里不存在的新边/新杆留空。

    子杆换了上一级后，边身份 ``(新上级, 子杆)`` 在旧草稿中没有对应记录，
    该绳的长度范围自然为空，要求教师重填。
    """
    tree = build_tree(design)
    draft = draft or {}
    heights = draft.get("rod_heights") or {}
    range_map = {
        (r.get("parent"), r.get("child")): r
        for r in draft.get("rope_ranges") or []
        if isinstance(r, dict)
    }
    id_set = set(tree["ids"])
    pairs: list[dict] = []
    for p in draft.get("pairs") or []:
        if not isinstance(p, dict):
            continue
        a, b = p.get("a"), p.get("b")
        if a in id_set and b in id_set and a != b:
            pairs.append({"a": a, "b": b})

    scalars: dict[str, Any] = {"clearance": draft.get("clearance")}
    rod_h: list[Any] = []
    for i, rid in enumerate(tree["ids"]):
        h = heights.get(rid)
        rod_h.append(h)
        scalars[f"rod-h-{i}"] = h
    rope_min: list[Any] = []
    rope_max: list[Any] = []
    for i, e in enumerate(tree["edges"]):
        rec = range_map.get((e["parent"], e["child"]))
        lo = rec.get("min") if rec else None
        hi = rec.get("max") if rec else None
        rope_min.append(lo)
        rope_max.append(hi)
        scalars[f"rope-{i}-min"] = lo
        scalars[f"rope-{i}-max"] = hi
    return {
        "scalars": scalars,
        "rod_h": rod_h,
        "rope_min": rope_min,
        "rope_max": rope_max,
        "pairs": pairs,
    }


def view_from_data(design: dict, data: dict) -> dict:
    return view_from_draft(design, draft_from_data(design, data))


# ---------------------------------------------------------------------------
# 差分约束最长路（下标数组版热路径）
# ---------------------------------------------------------------------------

def _longest_paths_indexed(n: int, edges: list[tuple[int, int, int]]
                            ) -> tuple[list[int | None], list[int] | None]:
    """最长路 Bellman-Ford。

    ``edges`` 每项 ``(u_idx, v_idx, w)`` 表示约束 ``y[v] >= y[u] + w``，
    源点固定为下标 0（顶杆），距离 0，其余为负无穷。
    收敛返回 ``(dist, None)``；存在正环返回 ``(dist, 环上的 edge 下标列表)``。
    """
    dist: list[int | None] = [None] * n
    pred: list[int] = [-1] * n  # 每个节点最后一次松弛所用边的下标
    dist[0] = 0

    for _pass in range(n):
        changed = False
        for ei, (u, v, w) in enumerate(edges):
            du = dist[u]
            if du is None:
                continue
            cand = du + w
            dv = dist[v]
            if dv is None or cand > dv:
                dist[v] = cand
                pred[v] = ei
                changed = True
        if not changed:
            return dist, None

    # V 轮后仍有边可松弛 ⇒ 正环；沿前驱指针找回环上的边下标
    for ei, (u, v, w) in enumerate(edges):
        du = dist[u]
        if du is None:
            continue
        dv = dist[v]
        if dv is None or dist[v] < du + w:
            cycle_edge_idx = _cycle_from_pred(n, edges, pred, v)
            return dist, cycle_edge_idx or [ei]
    return dist, None


def _cycle_from_pred(n: int, edges: list[tuple[int, int, int]],
                     pred: list[int], start: int) -> list[int]:
    """从可松弛边的目标节点出发，沿前驱走 V 步入环，再绕环收集边下标。"""
    cur = start
    for _ in range(n):
        ei = pred[cur]
        if ei < 0:
            return []
        cur = edges[ei][0]  # 该约束边的尾节点 = 前驱节点
    cycle_start = cur
    cycle: list[int] = []
    seen: set[int] = set()
    while cur not in seen:
        seen.add(cur)
        ei = pred[cur]
        if ei < 0:
            break
        cycle.append(ei)
        cur = edges[ei][0]
        if cur == cycle_start:
            return cycle
    return cycle


# ---------------------------------------------------------------------------
# 树上任意两杆的绳长路径差分上下界（用于无解原因诊断）
# ---------------------------------------------------------------------------

def path_diff_bounds_with_ranges(tree: dict, ranges_by_edge: dict[int, tuple[int, int]],
                                 u: str, v: str) -> tuple[int, int]:
    """仅考虑树绳长范围时，``y[v] - y[u]`` 的可行区间 ``[lo, hi]``。

    绳范围按 edge 在 ``tree["edges"]`` 中的下标从 ``ranges_by_edge`` 取。
    沿 u→v 的唯一树路径，每条绳变量只出现一次：向下经过父→子取 ``+L∈[lo,hi]``，
    向上经过子→父取 ``-L∈[-hi,-lo]``。
    """
    if u == v:
        return 0, 0
    parent = tree["parent"]
    edges = tree["edges"]
    edge_index_by_child: dict[str, int] = {}
    for i, e in enumerate(edges):
        edge_index_by_child[e["child"]] = i

    ancestors: dict[str, int] = {}
    cur = u
    while cur is not None:
        ancestors[cur] = 0
        cur = parent.get(cur)

    lca = v
    while lca not in ancestors:
        lca = parent.get(lca)
        if lca is None:
            return 0, 0

    lo_sum = hi_sum = 0

    # u → LCA：自下而上，对边 (p, c=cur) 的绳长 L 贡献 -L ∈ [-hi, -lo]
    cur = u
    while cur != lca:
        i = edge_index_by_child[cur]
        lo, hi = ranges_by_edge[i]
        lo_sum += -hi
        hi_sum += -lo
        cur = parent[cur]

    # LCA → v：自上而下，对边 (p, c=cur) 贡献 +L ∈ [lo, hi]
    path_down: list[str] = []
    cur = v
    while cur != lca:
        path_down.append(cur)
        cur = parent[cur]
    for child in reversed(path_down):
        i = edge_index_by_child[child]
        lo, hi = ranges_by_edge[i]
        lo_sum += lo
        hi_sum += hi

    return lo_sum, hi_sum


# ---------------------------------------------------------------------------
# 主求解
# ---------------------------------------------------------------------------

def _validate_data_shape(design: dict, data: dict) -> list[str]:
    errors: list[str] = []
    tree = build_tree(design)
    if not isinstance(data, dict):
        return ["裁绳输入格式不正确。"]
    g = data.get("clearance")
    if not isinstance(g, int) or g < 0:
        errors.append("统一净距须为非负整数（毫米）。")
    rh = data.get("rod_h")
    if not isinstance(rh, list) or len(rh) != len(tree["ids"]) or \
            any(not isinstance(h, int) or h < 0 for h in rh):
        errors.append("每根杆连纸饰向下占的高度都须填写为非负整数（毫米）。")
    rmin, rmax = data.get("rope_min"), data.get("rope_max")
    n_edges = len(tree["edges"])
    if not isinstance(rmin, list) or len(rmin) != n_edges or \
            any(not isinstance(x, int) or x < 0 for x in rmin):
        errors.append("每条下挂绳的长度下限都须填写为非负整数（毫米）。")
    if not isinstance(rmax, list) or len(rmax) != n_edges or \
            any(not isinstance(x, int) or x < 0 for x in rmax):
        errors.append("每条下挂绳的长度上限都须填写为非负整数（毫米）。")
    elif isinstance(rmin, list) and len(rmin) == n_edges:
        for i, (lo, hi) in enumerate(zip(rmin, rmax)):
            if lo > hi:
                errors.append(f"绳“{tree['edges'][i]['parent']}→{tree['edges'][i]['child']}”"
                              "长度范围下限大于上限。")
    pairs = data.get("pairs")
    if not isinstance(pairs, list) or len(pairs) > MAX_PAIRS:
        errors.append(f"扫碰杆对最多 {MAX_PAIRS} 对。")
    else:
        ids = set(tree["ids"])
        seen = set()
        for p in pairs:
            if not isinstance(p, dict) or p.get("a") not in ids or p.get("b") not in ids \
                    or p["a"] == p["b"]:
                errors.append("存在无效的扫碰杆对。")
            key = tuple(sorted((p.get("a"), p.get("b"))))
            if key in seen:
                errors.append("存在重复的扫碰杆对。")
            seen.add(key)
    return errors


def _constraint_text(rec: tuple, tree: dict, data: dict,
                      orient_meta: dict | None = None) -> str:
    """把一条差分约束记录翻译成课堂可读的中文。"""
    u, v, w, meta = rec
    kind = meta.get("kind")
    if kind == "rope_lo":
        e = tree["edges"][meta["edge"]]
        return f"绳「{e['parent']}→{e['child']}」至少剪 {w} mm"
    if kind == "rope_hi":
        e = tree["edges"][meta["edge"]]
        return f"绳「{e['parent']}→{e['child']}」至多剪 {-w} mm"
    if kind == "pair":
        j = meta["pair"] + 1
        return (f"扫碰第 {j} 对「{meta['a']}↔{meta['b']}」取「{meta['upper']}」在上时，"
                f"「{meta['upper']}」最低点到「{meta['lower']}」须留净距 "
                f"{data['clearance']} mm（杆下占 {meta['need'] - data['clearance']} mm），"
                f"即杆线间距至少 {meta['need']} mm")
    return f"{u}→{v} 约束 {w}"


def enumerate_orientations(design: dict, data: dict) -> dict:
    """公开的逐定向评估：返回每种杆对上下次序的可行性与该次序最优坐标。

    供自测与调试“换上下顺序”使用；``solve_rope`` 在其上取全局最优。
    """
    design_errors = validate_design(design)
    if design_errors:
        return {"status": "design_error", "errors": design_errors}
    tree = build_tree(design)
    if not tree["ids"]:
        return {"status": "empty"}
    input_errors = _validate_data_shape(design, data)
    if input_errors:
        return {"status": "input_error", "errors": input_errors}
    best, mask_results = _enumerate(tree, data)
    return {"status": "ok", "tree": tree, "best_mask": best["mask"] if best else None,
            "masks": mask_results}


def _enumerate(tree: dict, data: dict) -> tuple[dict | None, list[dict]]:
    """枚举全部 ``2^k`` 种杆对定向，返回 (全局最优候选, 每个定向的评估明细)。"""
    ids = tree["ids"]
    root = tree["root"]
    index_of = {rid: i for i, rid in enumerate(ids)}
    n = len(ids)
    gap = data["clearance"]
    drop = {rid: data["rod_h"][i] for i, rid in enumerate(ids)}
    ranges_by_edge = {i: (data["rope_min"][i], data["rope_max"][i])
                      for i in range(len(tree["edges"]))}
    pairs = data["pairs"]
    k = len(pairs)
    mask_count = 1 << k

    mask_results: list[dict] = []
    best: dict | None = None

    # 每个杆对的两种定向，先用“仅树绳长范围”的路径差分上下界做精确剪枝：
    # 若该定向下需要的杆线间距超过挂绳路径能提供的最大间距，该定向组合必无解。
    orient_tree_ok: list[tuple[bool, bool]] = []
    for pair in pairs:
        a, b = pair["a"], pair["b"]
        oks = []
        for upper, lower in ((a, b), (b, a)):
            need = drop[upper] + gap
            _lo, hi_max = path_diff_bounds_with_ranges(tree, ranges_by_edge, upper, lower)
            oks.append(hi_max >= need)
        orient_tree_ok.append((oks[0], oks[1]))

    for mask in range(mask_count):
        orientation: list[dict] = []
        for j, pair in enumerate(pairs):
            a, b = pair["a"], pair["b"]
            bit = (mask >> j) & 1
            upper, lower = (a, b) if bit == 0 else (b, a)
            need = drop[upper] + gap
            orientation.append({
                "pair_index": j, "a": a, "b": b,
                "upper": upper, "lower": lower,
                "drop_upper": drop[upper], "need": need, "bit": bit,
            })

        if any(not orient_tree_ok[j][o["bit"]] for j, o in enumerate(orientation)):
            mask_results.append({"mask": mask, "feasible": False,
                                 "cycle": [], "orientation": orientation,
                                 "pruned_by_tree": True})
            continue

        records: list[tuple] = []   # (u_id, v_id, w, meta)，顺序与 bf_edges 对齐
        bf_edges: list[tuple[int, int, int]] = []

        def add_constraint(u: str, v: str, w: int, meta: dict) -> None:
            records.append((u, v, w, meta))
            bf_edges.append((index_of[u], index_of[v], w))

        # 树绳长区间：lo <= y[c]-y[p] <= hi
        for i, e in enumerate(tree["edges"]):
            lo, hi = ranges_by_edge[i]
            p, c = e["parent"], e["child"]
            add_constraint(p, c, lo, {"kind": "rope_lo", "edge": i})
            add_constraint(c, p, -hi, {"kind": "rope_hi", "edge": i})

        for j, o in enumerate(orientation):
            add_constraint(o["upper"], o["lower"], o["need"], {
                "kind": "pair", "pair": j, "a": o["a"], "b": o["b"],
                "upper": o["upper"], "lower": o["lower"],
                "need": o["need"], "bit": o["bit"],
            })

        dist_idx, cycle_idx = _longest_paths_indexed(n, bf_edges)
        if cycle_idx is not None or dist_idx is None:
            cycle_records = [records[ei] for ei in (cycle_idx or []) if ei < len(records)]
            mask_results.append({"mask": mask, "feasible": False,
                                 "cycle": cycle_records, "orientation": orientation})
            continue

        # 以顶杆为零点做平移归一（正常可行解下 dist[root] 已是 0）
        base = dist_idx[index_of[root]] or 0
        y = {rid: int(dist_idx[i] - base) for i, rid in enumerate(ids)}
        height = max(y[rid] + drop[rid] for rid in ids)
        cuts = [int(y[e["child"]] - y[e["parent"]]) for e in tree["edges"]]

        mask_results.append({"mask": mask, "feasible": True, "height": height,
                             "y": y, "cuts": cuts, "orientation": orientation})
        if best is None or height < best["height"]:
            best = {"mask": mask, "height": height, "y": y, "cuts": cuts,
                    "orientation": orientation}

    return best, mask_results


def solve_rope(design: dict, data: dict | None = None) -> dict:
    """求解裁绳单与最小总高。

    返回：
      ok:         ``{"status":"ok","min_height", "root_id", "gap",
                     "positions", "bottoms", "lowest_rod",
                     "cuts":[...], "rod_rows":[...], "pair_layout":[...],
                     "mask", "mask_count", "orientation":[...]}``
      input_error / design_error: ``{"status", "errors":[...]}``
      infeasible: ``{"status":"infeasible","reason", "details":[...], ...}``
    """
    design_errors = validate_design(design)
    if design_errors:
        return {"status": "design_error", "errors": design_errors}

    tree = build_tree(design)
    if not tree["ids"]:
        return {"status": "empty"}
    if data is None:
        return {"status": "input_error", "errors": ["缺少裁绳输入，请先填写表单。"]}

    input_errors = _validate_data_shape(design, data)
    if input_errors:
        return {"status": "input_error", "errors": input_errors}

    ids = tree["ids"]
    root = tree["root"]
    gap = data["clearance"]
    drop = {rid: data["rod_h"][i] for i, rid in enumerate(ids)}
    ranges_by_edge = {i: (data["rope_min"][i], data["rope_max"][i])
                      for i in range(len(tree["edges"]))}
    pairs = data["pairs"]
    k = len(pairs)
    mask_count = 1 << k

    best, mask_results = _enumerate(tree, data)

    if best is None:
        return _infeasible_result(tree, data, mask_results, mask_count,
                                  ranges_by_edge)

    y = best["y"]
    min_height = best["height"]
    lowest_rod = ids[0]
    for rid in ids[1:]:
        if y[rid] + drop[rid] > y[lowest_rod] + drop[lowest_rod]:
            lowest_rod = rid

    cuts = [
        {"index": i + 1, "parent": e["parent"], "child": e["child"],
         "lo": ranges_by_edge[i][0], "hi": ranges_by_edge[i][1],
         "cut": best["cuts"][i]}
        for i, e in enumerate(tree["edges"])
    ]
    rod_rows = [
        {"id": rid, "y": y[rid], "drop": drop[rid],
         "bottom": y[rid] + drop[rid], "lowest": rid == lowest_rod}
        for rid in ids
    ]
    pair_layout = []
    for o in best["orientation"]:
        u, v = o["upper"], o["lower"]
        line_gap = y[v] - y[u]
        clearance = line_gap - drop[u]
        pair_layout.append({
            "index": o["pair_index"] + 1, "a": o["a"], "b": o["b"],
            "upper": u, "lower": v,
            "drop_upper": drop[u], "gap": gap, "need": o["need"],
            "line_gap": line_gap, "clearance": clearance,
            "ok": clearance >= gap,
        })

    return {
        "status": "ok",
        "min_height": min_height,
        "root_id": root,
        "gap": gap,
        "rod_count": len(ids),
        "edge_count": len(tree["edges"]),
        "pair_count": k,
        "mask": best["mask"],
        "mask_count": mask_count,
        "positions": y,
        "bottoms": {rid: y[rid] + drop[rid] for rid in ids},
        "drops": drop,
        "lowest_rod": lowest_rod,
        "cuts": cuts,
        "rod_rows": rod_rows,
        "pair_layout": pair_layout,
        "orientation": best["orientation"],
    }


def _infeasible_result(tree: dict, data: dict, mask_results: list[dict],
                       mask_count: int, ranges_by_edge: dict) -> dict:
    details: list[str] = []
    pairs = data["pairs"]
    gap = data["clearance"]
    drop = {rid: data["rod_h"][i] for i, rid in enumerate(tree["ids"])}

    # 1) 逐对逐方向：仅看树绳长路径能提供的最大杆线间距，先给出数值化硬冲突
    for j, p in enumerate(pairs):
        a, b = p["a"], p["b"]
        for upper, lower in ((a, b), (b, a)):
            need = drop[upper] + gap
            _lo, hi_max = path_diff_bounds_with_ranges(
                tree, ranges_by_edge, upper, lower)
            if hi_max < need:
                details.append(
                    f"杆对「{a} ↔ {b}」若让「{upper}」在上方：需要两杆杆线间距至少 "
                    f"{need} mm（上方杆「{upper}」连纸饰下占 {drop[upper]} mm ＋ 统一净距 "
                    f"{gap} mm）；但沿「{upper} → {lower}」的挂绳路径把每条绳放到最长后，"
                    f"杆线间距最多只有 {hi_max} mm，仍差 {need - hi_max} mm。")

    # 2) 多对相互制约：取一个失败定向的正环，翻译为约束链
    cycle_texts: list[str] = []
    for m in mask_results:
        if m.get("feasible"):
            continue
        cycle = m.get("cycle") or []
        if len(cycle) >= 3:
            chain = " → ".join(_constraint_text(rec, tree, data) for rec in cycle)
            total = sum(rec[2] for rec in cycle)
            text = f"某种上下次序下形成冲突环（约束权重合计 {total:+d} mm）：{chain}。"
            if text not in cycle_texts:
                cycle_texts.append(text)
        if len(cycle_texts) >= 2:
            break
    details.extend(cycle_texts)

    if details:
        reason = (f"已枚举全部 {mask_count} 种杆对上下顺序，仍排不出："
                  "净距要求与绳长范围相互冲突，具体原因如下。")
    else:
        reason = (f"已枚举全部 {mask_count} 种杆对上下顺序，在给定绳长范围、"
                  "每根杆向下占高与统一净距下，没有一种排布能同时满足所有扫碰净距。")
        details.append("请放宽相关绳长的长度上限、减小杆连纸饰向下占高或统一净距，"
                       "也可以减少或取消部分扫碰杆对后再算。")

    return {
        "status": "infeasible",
        "reason": reason,
        "details": details,
        "pair_count": len(pairs),
        "mask_count": mask_count,
    }
