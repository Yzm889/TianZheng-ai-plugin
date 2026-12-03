"""measure.py —— 用"包围盒沿墙投影"量天正构件的真实尺寸。

为什么不用 Explode（真机实测否定了原方案）：
    参考实现（进程内 .NET DLL）靠炸开对象验证几何。但 AutoCAD 的 ActiveX/COM
    接口**根本没有 Explode 方法** —— 在 AutoCAD 2022 + T30 上逐个类探测，
    TDbOpening / TDbWall / AcDbBlockReference / AcDbPolyline 全部
    `hasattr(obj, "Explode") == False`。所以纯 COM 下这条路不存在，不能假装能用。

改成什么（真机实测可行）：
    天正门窗的包围盒恰好是"宽度 × 符号深度"，深度与宽度是固定比例。
    在 Drawing31_copy.dwg 上实测 4 个 TDbOpening：

        handle  沿墙    垂直墙   比值
        4C4     1000    975      0.975
        4C5      900    877.5    0.975
        4C6     1800    1755     0.975
        4C7     1200    1170     0.975   （竖墙，自动判为竖直方向）

    所以：**把包围盒投影到宿主墙方向，沿墙跨度就是真实宽度**，垂直方向是
    符号深度。这正好解开 opening_library.py 记录的"bbox 分不清宽高"的死结 ——
    分不清是因为不知道墙方向；知道墙方向就分得清。

    宿主墙方向优先用"最近的 TDbWall"自动判定，也可以用 wall_dir 显式指定。

安全性：本模块**完全只读**，不创建、不删除、不修改任何对象。
"""
from __future__ import annotations

import math
from typing import Any, Sequence

from .acad_conn import AcadError, _active_document, _com, call_with_retry
from .inspect_deep import _bbox, _entity_by_handle, _object_name

# 认定"这一边是宽度"的经验下限：小于它更可能是墙厚/框厚。
MIN_WIDTH = 300.0

# 自动找宿主墙时最多扫描多少实体，避免大图纸上量一个洞口扫全图。
MAX_SCAN = 5000

# 天正平面门窗符号深度的实测比例（深度 / 宽度）。只用来说明"看起来正常"，
# 不参与宽度判定 —— 判定靠投影，不靠这个常数。
MEASURED_DEPTH_RATIO = 0.975


# --------------------------------------------------------------------------- #
# 纯几何（不碰 COM，可单测）
# --------------------------------------------------------------------------- #
def _unit2(vec: Sequence[float]) -> tuple[float, float] | None:
    n = math.hypot(float(vec[0]), float(vec[1]))
    if n < 1e-9:
        return None
    return (float(vec[0]) / n, float(vec[1]) / n)


def bbox_corners(bbox: dict[str, Any]) -> list[tuple[float, float]]:
    """包围盒四角（xy 平面）。"""
    lo, hi = bbox.get("min"), bbox.get("max")
    if not lo or not hi:
        return []
    x0, y0, x1, y1 = float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1])
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def project_bbox(bbox: dict[str, Any],
                 wall_dir: Sequence[float] | None = None) -> dict[str, Any]:
    """把包围盒投影到墙方向，返回沿墙/垂直墙跨度。纯函数。

    没给 wall_dir 时退化为"包围盒长边 / 短边"，并标记 confidence=low。
    """
    corners = bbox_corners(bbox)
    if not corners:
        return {"ok": False, "error": "bbox has no usable min/max"}
    size_w = float(bbox["max"][0]) - float(bbox["min"][0])
    size_h = float(bbox["max"][1]) - float(bbox["min"][1])

    out: dict[str, Any] = {
        "bbox_size": [round(size_w, 2), round(size_h, 2)],
        "wall_dir": list(wall_dir) if wall_dir else None,
    }
    d = _unit2(wall_dir) if wall_dir else None
    if d:
        along = [p[0] * d[0] + p[1] * d[1] for p in corners]
        across = [p[0] * -d[1] + p[1] * d[0] for p in corners]
        along_extent = max(along) - min(along)
        across_extent = max(across) - min(across)
        # 浮点噪声清理
        along_extent = round(along_extent, 4)
        across_extent = round(across_extent, 4)
        out.update({
            "along_wall": along_extent,
            "across_wall": across_extent,
            "inferred_width": along_extent,
            "inferred_width_source": "bbox_projection_along_wall",
            "confidence": "high" if along_extent >= MIN_WIDTH else "low",
            "symbol_depth": across_extent,
            "depth_ratio": (round(across_extent / along_extent, 4)
                            if along_extent > 1e-9 else None),
        })
        if along_extent < MIN_WIDTH:
            out["notes"] = [
                "along-wall extent %.1f mm is below %.0f mm; this may not be an "
                "opening, or the wall direction is wrong" % (along_extent, MIN_WIDTH)
            ]
        return out

    # 没有墙向：只能报长边，且明确说不可靠
    longest = max(size_w, size_h)
    out.update({
        "inferred_width": round(longest, 2),
        "inferred_width_source": "bbox_long_edge",
        "confidence": "low",
        "notes": [
            "wall_dir unknown: the bounding box is 'width x symbol depth' and its "
            "long edge is only a guess (low confidence). Supply wall_dir or make "
            "sure a host Tianzheng wall is near the entity."
        ],
    })
    return out


def wall_direction_from_record(wall: dict[str, Any]) -> tuple[float, float] | None:
    """从墙体记录推墙方向：优先端点，其次包围盒长边。纯函数。"""
    p1, p2 = wall.get("start"), wall.get("end")
    if p1 and p2:
        d = _unit2((float(p2[0]) - float(p1[0]), float(p2[1]) - float(p1[1])))
        if d:
            return d
    box = wall.get("bbox")
    if not box:
        return None
    w = float(box["max"][0]) - float(box["min"][0])
    h = float(box["max"][1]) - float(box["min"][1])
    if w < 1e-9 and h < 1e-9:
        return None
    return (1.0, 0.0) if w >= h else (0.0, 1.0)


def nearest_wall(opening_bbox: dict[str, Any],
                 walls: Sequence[dict[str, Any]]) -> tuple[dict[str, Any] | None, float | None]:
    """按 xy 包围盒间隙找最近的墙。纯函数。"""
    olo, ohi = opening_bbox.get("min"), opening_bbox.get("max")
    if not olo or not ohi:
        return None, None
    ox0, oy0, ox1, oy1 = float(olo[0]), float(olo[1]), float(ohi[0]), float(ohi[1])
    best, best_d = None, None
    for w in walls:
        box = w.get("bbox")
        if not box:
            continue
        wlo, whi = box.get("min"), box.get("max")
        if not wlo or not whi:
            continue
        dx = max(0.0, max(wlo[0] - ox1, ox0 - whi[0]))
        dy = max(0.0, max(wlo[1] - oy1, oy0 - whi[1]))
        d = math.hypot(dx, dy)
        if best_d is None or d < best_d:
            best, best_d = w, d
    return best, best_d


# --------------------------------------------------------------------------- #
# COM
# --------------------------------------------------------------------------- #
def _collect_walls(doc: Any, limit: int = MAX_SCAN) -> list[dict[str, Any]]:
    walls: list[dict[str, Any]] = []
    try:
        total = int(doc.ModelSpace.Count)
    except Exception:  # noqa: BLE001
        return walls
    for i in range(min(total, limit)):
        try:
            ent = call_with_retry(lambda idx=i: doc.ModelSpace.Item(idx),
                                  attempts=4, delay=0.2)
        except Exception:  # noqa: BLE001
            continue
        name = _object_name(ent) or ""
        if "Wall" not in name:
            continue
        rec: dict[str, Any] = {"handle": str(getattr(ent, "Handle", "")),
                               "object_name": name}
        box = _bbox(ent)
        if box:
            rec["bbox"] = box
        for key, attrs in (("start", ("StartPoint",)),
                           ("end", ("EndPoint",))):
            for attr in attrs:
                try:
                    pt = getattr(ent, attr)
                    rec[key] = [round(float(pt[0]), 4), round(float(pt[1]), 4)]
                    break
                except Exception:  # noqa: BLE001
                    continue
        walls.append(rec)
    return walls


def measure_entity(handle: str, wall_dir: Sequence[float] | None = None,
                   auto_wall: bool = True, timeout: float = 120.0) -> dict[str, Any]:
    """量实体真实尺寸：包围盒投影到宿主墙方向。完全只读。

    wall_dir 省略且 auto_wall=True 时，自动找最近的 TDbWall 推方向。
    """
    return _com(_measure_impl, str(handle),
                tuple(float(v) for v in wall_dir) if wall_dir else None,
                bool(auto_wall), timeout=timeout)


def _measure_impl(handle: str, wall_dir: tuple[float, ...] | None,
                  auto_wall: bool) -> dict[str, Any]:
    doc = _active_document()
    return _measure_in_doc(doc, handle, wall_dir, auto_wall)


def _measure_in_doc(doc: Any, handle: str,
                    wall_dir: tuple[float, ...] | None = None,
                    auto_wall: bool = True,
                    walls: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """在**已持有 doc 的工作线程内**直接测量，不再二次进 _com 队列。

    为什么要拆出这一层：`_com` 把调用排到唯一的 STA worker 上。如果
    `template_clone._scan_impl`（本身已在 worker 里）再调 `measure_entity`
    就会自己等自己，直接死锁。批量扫描时还必须复用同一份 walls，否则每个
    门窗都要重扫一遍模型空间。
    """
    ent = _entity_by_handle(doc, handle)
    if ent is None:
        raise AcadError(f"handle {handle} not found in ModelSpace")

    box = _bbox(ent)
    if not box:
        raise AcadError(f"handle {handle} has no bounding box")

    result: dict[str, Any] = {
        "ok": True,
        "handle": str(getattr(ent, "Handle", "")),
        "object_name": _object_name(ent),
        "bbox": box,
    }

    direction: tuple[float, float] | None = _unit2(wall_dir) if wall_dir else None
    if direction and wall_dir:
        result["wall_dir_source"] = "given"
    elif auto_wall:
        wall_list = walls if walls is not None else _collect_walls(doc)
        host, dist = nearest_wall(box, wall_list)
        if host:
            result["host_wall"] = {
                "handle": host.get("handle"),
                "object_name": host.get("object_name"),
                "distance": round(dist, 2) if dist is not None else None,
            }
            direction = wall_direction_from_record(host)
            if direction:
                result["wall_dir_source"] = "auto_nearest_wall"
        if not wall_list:
            result["notes_auto"] = ["no TDbWall found in ModelSpace to derive a direction"]
    else:
        result["wall_dir_source"] = "none"

    projected = project_bbox(box, direction)
    result.update(projected)
    result["wall_dir"] = list(direction) if direction else None
    result["read_only"] = True

    notes = list(result.get("notes") or [])
    ratio = projected.get("depth_ratio")
    if ratio is not None and abs(ratio - MEASURED_DEPTH_RATIO) > 0.12:
        notes.append(
            "depth/width ratio %.3f differs from the measured Tianzheng value %.3f; "
            "check that wall_dir really follows the host wall"
            % (ratio, MEASURED_DEPTH_RATIO)
        )
    if notes:
        result["notes"] = notes
    return result
