"""template_clone.py —— 模板克隆：用"复制已有天正对象"代替"调天正命令"。

为什么这样做（借鉴 CodexAutoCadMcpBridge 的思路，但用纯 COM 实现，无需编译 DLL）：
  天正的 HZQT / MC 是界面命令，靠 PostCommand + 键盘输入驱动时极易崩溃
  （实测 MC 在 AutoCAD 2022 上三次崩于 885F217Dh）。而天正对象本身是可以正常
  复制、移动、缩放、旋转的普通 AcDbEntity —— 只要图纸里已经有同类对象，就可以
  把它当成"模板"，Copy 一份再 Move/Scale 到目标位置，全程不碰任何对话框。

需要在图里先有一份模板（用户手动插一次，或用 clone_template_scan 找到现成的）。
"""
from __future__ import annotations

import math
from typing import Any

from .acad_conn import (AcadError, _active_document, _attach_app, _com,
                        allow_foreign_document, doc_name, is_owned_document)


def _bbox(ent: Any) -> tuple[float, float, float, float] | None:
    try:
        mn, mx = ent.GetBoundingBox()
        return (float(mn[0]), float(mn[1]), float(mx[0]), float(mx[1]))
    except Exception:
        return None


# 墙厚合理上限（mm）。门窗包围盒里短的那一边若小于它，就当墙厚看，
# 长的那一边才是宽度 —— 这是"能确定宽度"的唯一几何判据。
OPENING_THIN_MAX = 260.0


def _opening_width_hint(box: tuple[float, float, float, float] | None):
    """从包围盒猜门窗宽度。返回 (宽度或 None, 依据)。

    实测（2026-11-18）：天正门窗的包围盒常常是"宽 × 高"，短边不是墙厚，
    这时不能猜，必须让用户登记，否则会把高度当宽度。

    2026-12-03 更新：短边 > OPENING_THIN_MAX 时不再直接判"必须人工登记"，
    改由 `_scan_impl` 用 measure 的沿墙投影实测（实测 4/4 全部测准）。
    这里的 `ambiguous` 只是"bbox 分不清"，调用方仍可退回人工登记。
    """
    if not box:
        return None, "no_bbox"
    w = box[2] - box[0]
    h = box[3] - box[1]
    if min(w, h) <= OPENING_THIN_MAX:
        return round(max(w, h), 1), "plan_bbox"
    return None, "ambiguous"


def _vpt(x: float, y: float, z: float = 0.0):
    import pythoncom
    from win32com.client import VARIANT

    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, (float(x), float(y), float(z)))


def scan_templates(timeout: float = 120.0) -> dict[str, Any]:
    """列出图纸里可作为模板的天正对象（按类型分组，给出句柄与包围盒）。"""
    return _com(_scan_impl, timeout=timeout)


def _scan_impl() -> dict[str, Any]:
    from . import opening_library
    from . import measure

    doc = _active_document()
    registered = opening_library.entries(doc_name(doc, None))
    # 墙体只在真的有"分不清宽度"的门窗时才扫描一次，供投影测量复用。
    wall_cache: list[dict[str, Any]] | None = None
    groups: dict[str, list[dict[str, Any]]] = {}
    try:
        n = doc.ModelSpace.Count
    except Exception:
        n = 0
    for i in range(n):
        try:
            e = doc.ModelSpace.Item(i)
            name = str(e.ObjectName).upper()
        except Exception:
            continue
        if not any(k in name for k in ("WALL", "OPENING", "COLUMN", "STAIR", "SPACE", "SLAB")):
            continue
        box = _bbox(e)
        handle = str(getattr(e, "Handle", ""))
        entry = {
            "handle": handle,
            "type": name,
            "layer": str(getattr(e, "Layer", "")),
            "bbox": [round(v, 1) for v in box] if box else None,
        }
        if box:
            entry["size"] = [round(box[2] - box[0], 1), round(box[3] - box[1], 1)]
        if "OPENING" in name:
            hint, source = _opening_width_hint(box)
            if hint is None and box:
                # 包围盒是"宽度 × 符号深度"（实测 1000 宽 → 1000×975），
                # 只看 bbox 分不清哪边是宽。用"投影到宿主墙方向"实测，
                # 这正是 opening_library 原先要求人工登记宽度的原因。
                if wall_cache is None:
                    try:
                        wall_cache = measure._collect_walls(doc)
                    except Exception:  # noqa: BLE001
                        wall_cache = []
                try:
                    m = measure._measure_in_doc(doc, handle, None, True, walls=wall_cache)
                    width = m.get("inferred_width")
                    if width and m.get("confidence") in ("high", "medium"):
                        hint = float(width)
                        source = "measured_projection"
                        entry["measured"] = {
                            "width": round(float(width), 1),
                            "confidence": m.get("confidence"),
                            "symbol_depth": m.get("symbol_depth"),
                            "depth_ratio": m.get("depth_ratio"),
                            "host_wall": (m.get("host_wall") or {}).get("handle"),
                            "wall_dir": m.get("wall_dir"),
                        }
                except Exception as exc:  # noqa: BLE001
                    entry["measure_error"] = f"{type(exc).__name__}: {exc}"[:160]
            entry["width_hint"] = hint
            entry["width_hint_source"] = source
            for reg in registered:
                if str(reg.get("handle", "")).upper() == handle.upper():
                    entry["declared_width"] = reg.get("width")
                    entry["declared_kind"] = reg.get("kind")
                    break
        groups.setdefault(name, []).append(entry)

    result: dict[str, Any] = {
        "ok": bool(groups),
        "found": {k: len(v) for k, v in groups.items()},
        "templates": groups,
    }
    auto_measured = [
        e for items in groups.values() for e in items
        if e.get("width_hint_source") == "measured_projection"
    ]
    result["opening_width_auto_measured"] = len(auto_measured)
    if groups:
        result["hint"] = (
            "拿一个句柄当模板：clone_from_template(handle, targets) 或 clone_walls_batch。"
            + ("" if not auto_measured else
               " 门窗宽度已由 bbox 沿墙投影自动量出（width_hint_source=measured_projection），"
               "不再需要人工登记；如需覆盖可用 register_opening_template。")
        )
    else:
        # Ask the user for the exact component instead of searching install folders.
        from . import template_request

        result["need_user_action"] = True
        result["requirements"] = template_request.all_requirements()
        lines = ["图纸里还没有可克隆的天正对象。请在天正里插入需要的模板：", ""]
        for k, v in template_request.all_requirements().items():
            lines.append("· %s：命令 %s（%s）" % (v["name"], v["command"], v["spec"]))
        result["message"] = "\n".join(lines)
    return result


def clone_from_template(template_handle: str, targets: list[dict[str, Any]],
                        rotate_deg: float = 0.0, timeout: float = 180.0) -> dict[str, Any]:
    """把一个已有天正对象复制成多个，并移动到目标位置。"""
    return _com(_clone_impl, str(template_handle), list(targets), float(rotate_deg),
                timeout=timeout)


def _clone_impl(template_handle: str, targets: list[dict[str, Any]],
                rotate_deg: float) -> dict[str, Any]:
    doc = _active_document()
    if not is_owned_document(doc) and not allow_foreign_document():
        raise AcadError(
            f"Refusing to modify '{getattr(doc, 'Name', '?')}': this server did not create it."
        )

    # locate the template by handle
    tpl = None
    try:
        n = doc.ModelSpace.Count
    except Exception:
        n = 0
    for i in range(n):
        try:
            e = doc.ModelSpace.Item(i)
            if str(getattr(e, "Handle", "")).upper() == template_handle.upper():
                tpl = e
                break
        except Exception:
            continue
    if tpl is None:
        raise AcadError(f"template handle {template_handle} not found in model space")

    tbox = _bbox(tpl)
    if not tbox:
        raise AcadError(f"template {template_handle} has no bounding box")
    tcx, tcy = (tbox[0] + tbox[2]) / 2.0, (tbox[1] + tbox[3]) / 2.0
    tsize = (tbox[2] - tbox[0], tbox[3] - tbox[1])

    created: list[dict[str, Any]] = []
    errors: list[str] = []
    for idx, tgt in enumerate(targets):
        try:
            cx = float(tgt["x"])
            cy = float(tgt["y"])
        except Exception:
            errors.append(f"target {idx}: x/y required")
            continue
        try:
            # COM Copy() adds the new entity to its owning collection itself;
            # IAcadModelSpace has no AddItem (that call raised AttributeError and
            # left orphan copies behind, so it must not be attempted).
            copy = tpl.Copy()
            # move so the template centre lands on the target
            base = _vpt(tcx, tcy)
            dest = _vpt(cx, cy)
            copy.Move(base, dest)
            if rotate_deg:
                copy.Rotate(_vpt(cx, cy), math.radians(rotate_deg))
            if tgt.get("layer"):
                copy.Layer = str(tgt["layer"])
            # 实测证据：克隆后这个对象自己量出来的尺寸。包围盒可能含三维高度，
            # 所以只报原始数字，供调用方核对，不擅自换算成"宽度"。
            copy_box = _bbox(copy)
            created.append({
                "handle": str(getattr(copy, "Handle", "")),
                "at": [cx, cy],
                "size": ([round(copy_box[2] - copy_box[0], 1),
                          round(copy_box[3] - copy_box[1], 1)] if copy_box else None),
            })
        except Exception as exc:  # noqa: BLE001
            errors.append(f"target {idx}: {type(exc).__name__}: {exc}")

    return {
        "ok": bool(created),
        "template": template_handle,
        "template_size": [round(v, 1) for v in tsize],
        "created_count": len(created),
        "failed_count": len(errors),
        "created": created,
        "errors": errors[:10],
    }


def clone_walls_batch(template_handle: str, segments: list[dict[str, Any]],
                      timeout: float = 240.0) -> dict[str, Any]:
    """用模板墙批量生成墙段：每条 {x1,y1,x2,y2}。

    模板墙被拉伸/旋转对齐到目标段（按包围盒长度比例缩放 + 旋转）。
    """
    return _com(_clone_walls_impl, str(template_handle), list(segments), timeout=timeout)


def _clone_walls_impl(template_handle: str, segments: list[dict[str, Any]]) -> dict[str, Any]:
    doc = _active_document()
    if not is_owned_document(doc) and not allow_foreign_document():
        raise AcadError("Refusing to modify a drawing this server did not create.")

    tpl = None
    try:
        n = doc.ModelSpace.Count
    except Exception:
        n = 0
    for i in range(n):
        try:
            e = doc.ModelSpace.Item(i)
            if str(getattr(e, "Handle", "")).upper() == template_handle.upper():
                tpl = e
                break
        except Exception:
            continue
    if tpl is None:
        raise AcadError(f"wall template {template_handle} not found")

    tbox = _bbox(tpl)
    if not tbox:
        raise AcadError("wall template has no bbox")
    tw = tbox[2] - tbox[0]
    th = tbox[3] - tbox[1]
    tl = max(tw, th)                      # template length
    tcx, tcy = (tbox[0] + tbox[2]) / 2.0, (tbox[1] + tbox[3]) / 2.0
    vertical_tpl = th > tw

    made, failed = [], []
    for idx, seg in enumerate(segments):
        try:
            x1, y1, x2, y2 = (float(seg[k]) for k in ("x1", "y1", "x2", "y2"))
        except Exception:
            failed.append(f"segment {idx}: needs x1,y1,x2,y2")
            continue
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length <= 0 or tl <= 0:
            failed.append(f"segment {idx}: zero length")
            continue
        try:
            cp = tpl.Copy()
            # scale to the target length, then rotate to the segment direction
            if not math.isclose(length, tl, rel_tol=1e-6):
                cp.ScaleEntity(_vpt(tcx, tcy), length / tl)
            angle = math.degrees(math.atan2(dy, dx))
            if vertical_tpl:
                angle -= 90.0
            if abs(angle) > 1e-6:
                cp.Rotate(_vpt(tcx, tcy), math.radians(angle))
            cp.Move(_vpt(tcx, tcy), _vpt((x1 + x2) / 2.0, (y1 + y2) / 2.0))
            if seg.get("layer"):
                cp.Layer = str(seg["layer"])
            made.append({"handle": str(getattr(cp, "Handle", "")), "length": round(length, 1)})
        except Exception as exc:  # noqa: BLE001
            failed.append(f"segment {idx}: {type(exc).__name__}: {exc}")

    return {
        "ok": bool(made),
        "template": template_handle,
        "created_count": len(made),
        "failed_count": len(failed),
        "created": made,
        "errors": failed[:10],
    }
