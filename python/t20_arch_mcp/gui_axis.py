"""One-click native axis-grid annotation for the Windows GUI tier.

The DOTE axis lines are read through COM and the screenshot is scanned for the
red lines that AutoCAD actually drew.  ``TMultAxisDim`` still receives real
mouse clicks through :mod:`gui_select`, but callers no longer have to take a
screenshot and supply coordinates themselves.

The supported shape is deliberately narrow and fail-closed: an unannotated,
orthogonal DOTE grid made of LINE entities, shown with the default red DOTE
colour on the primary display.  Anything ambiguous stops before any click.
"""
from __future__ import annotations

import math
import time
from typing import Any

from . import acad_conn, gui_select, sendinput


AXIS_LAYER = "DOTE"
NATIVE_ANNOTATION_LAYER = "AXIS"
AXIS_LABEL_TYPE = "TCH_AXIS_LABEL"
NATIVE_LABEL_NAME = "TDBAXISLABELSET"


def _capture_screen() -> dict[str, Any]:
    """Capture the primary display as top-down BGRA bytes through GDI.

    pywin32 is already a Windows dependency; keeping the capture here avoids
    adding Pillow to the MCP server's install requirements.  Importing
    ``sendinput`` has already made this process per-monitor DPI aware, so the
    bitmap, GetSystemMetrics and SendInput share physical pixel coordinates.
    """
    import win32api
    import win32con
    import win32gui
    import win32ui

    width = int(win32api.GetSystemMetrics(0))
    height = int(win32api.GetSystemMetrics(1))
    if width <= 0 or height <= 0:
        raise acad_conn.AcadError("读不到主显示器尺寸，无法截图。")
    hdc = win32gui.GetDC(0)
    source = win32ui.CreateDCFromHandle(hdc)
    memory = source.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    try:
        bitmap.CreateCompatibleBitmap(source, width, height)
        memory.SelectObject(bitmap)
        memory.BitBlt((0, 0), (width, height), source, (0, 0), win32con.SRCCOPY)
        raw = bytes(bitmap.GetBitmapBits(True))
    finally:
        try:
            win32gui.DeleteObject(bitmap.GetHandle())
        except Exception:  # noqa: BLE001
            pass
        memory.DeleteDC()
        win32gui.ReleaseDC(0, hdc)
    if len(raw) != width * height * 4:
        raise acad_conn.AcadError("屏幕位图大小与显示器尺寸不一致。")
    return {"width": width, "height": height, "raw": raw}


def _is_red(raw: bytes | memoryview, width: int, x: int, y: int) -> bool:
    i = (y * width + x) * 4
    blue, green, red = raw[i], raw[i + 1], raw[i + 2]
    return red >= 90 and red >= 2 * max(green, blue)


def _detect_red_lines(raw: bytes | memoryview, width: int, height: int) -> dict[str, Any]:
    """Find long horizontal/vertical red pixel runs in a top-down BGRA image.

    Returns screen coordinates (not cropped image coordinates).  A threshold on
    the longest *continuous* run filters short red UI marks; the caller still
    checks the result against DOTE geometry before any input is sent.
    """
    if width <= 0 or height <= 0 or len(raw) < width * height * 4:
        raise acad_conn.AcadError("截图缓冲区为空或尺寸不匹配。")
    pixels = memoryview(raw)
    col_count = [0] * width
    col_run = [0] * width
    col_best = [0] * width
    row_count = [0] * height
    row_run = [0] * height
    row_best = [0] * height
    for y in range(height):
        row_active = 0
        base = y * width * 4
        for x in range(width):
            i = base + x * 4
            blue, green, red = pixels[i], pixels[i + 1], pixels[i + 2]
            if red >= 90 and red >= 2 * max(green, blue):
                col_count[x] += 1
                col_run[x] += 1
                if col_run[x] > col_best[x]:
                    col_best[x] = col_run[x]
                row_count[y] += 1
                row_active += 1
            else:
                col_run[x] = 0
                if row_active > row_best[y]:
                    row_best[y] = row_active
                row_active = 0
        if row_active > row_best[y]:
            row_best[y] = row_active

    min_run = max(48, int(min(width, height) * 0.12))

    def grouped(best: list[int], counts: list[int]) -> list[dict[str, int]]:
        indices = [i for i, run in enumerate(best) if run >= min_run]
        groups: list[list[int]] = []
        for index in indices:
            if groups and index - groups[-1][-1] <= 2:
                groups[-1].append(index)
            else:
                groups.append([index])
        out = []
        for group in groups:
            chosen = max(group, key=lambda i: (best[i], counts[i], -i))
            out.append({"pixel": chosen, "run": best[chosen],
                        "coverage": counts[chosen]})
        return out

    return {
        "ok": True,
        "width": width,
        "height": height,
        "threshold": min_run,
        "vertical_pixels": grouped(col_best, col_count),
        "horizontal_pixels": grouped(row_best, row_count),
    }


def _fit_axis_pixels(world_offsets: list[float], pixel_offsets: list[int],
                     *, image_axis_reversed: bool) -> dict[str, Any]:
    """Check that detected pixel lines have the same spacing order as geometry."""
    count = len(world_offsets)
    if count != len(pixel_offsets) or count < 2:
        return {"ok": False, "error": "数量不一致"}
    worlds = sorted(float(v) for v in world_offsets)
    pixels = sorted(int(v) for v in pixel_offsets)
    if image_axis_reversed:
        pixels = list(reversed(pixels))
    mean_w = sum(worlds) / count
    mean_p = sum(pixels) / count
    denom = sum((v - mean_w) ** 2 for v in worlds)
    if denom <= 1e-18:
        return {"ok": False, "error": "世界坐标没有足够的轴线间距"}
    slope = sum((w - mean_w) * (p - mean_p) for w, p in zip(worlds, pixels)) / denom
    intercept = mean_p - slope * mean_w
    residuals = [abs(p - (slope * w + intercept)) for w, p in zip(worlds, pixels)]
    tolerance = max(4.0, 0.03 * (max(pixels) - min(pixels)))
    direction_ok = slope < 0 if image_axis_reversed else slope > 0
    ok = direction_ok and max(residuals) <= tolerance
    return {
        "ok": bool(ok),
        "px_per_unit": round(abs(slope), 8),
        "max_residual_px": round(max(residuals), 2),
        "tolerance_px": round(tolerance, 2),
        "error": None if ok else "像素间距与几何间距不一致",
    }


def _unique_positions(values: list[float]) -> list[float]:
    ordered = sorted(values)
    out: list[float] = []
    for value in ordered:
        tolerance = max(1e-4, abs(value) * 1e-9)
        if not out or abs(value - out[-1]) > tolerance:
            out.append(value)
    return out


def _summarize_dote_lines(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Pure classification of DOTE line endpoints into vertical/horizontal axes."""
    vertical: list[float] = []
    horizontal: list[float] = []
    rejected: list[dict[str, Any]] = []
    for record in records:
        try:
            sx, sy = (float(record["start"][0]), float(record["start"][1]))
            ex, ey = (float(record["end"][0]), float(record["end"][1]))
        except Exception:  # noqa: BLE001
            rejected.append({"handle": record.get("handle"),
                             "reason": "线段端点不是数值"})
            continue
        if not all(math.isfinite(v) for v in (sx, sy, ex, ey)):
            rejected.append({"handle": record.get("handle"),
                             "reason": "线段端点含非有限数值"})
            continue
        dx, dy = ex - sx, ey - sy
        length = math.hypot(dx, dy)
        tolerance = max(1e-6, length * 1e-6)
        if length <= tolerance:
            rejected.append({"handle": record.get("handle"),
                             "reason": "零长度线段"})
        elif abs(dx) <= tolerance and abs(dy) > tolerance:
            vertical.append((sx + ex) / 2.0)
        elif abs(dy) <= tolerance and abs(dx) > tolerance:
            horizontal.append((sy + ey) / 2.0)
        else:
            rejected.append({"handle": record.get("handle"),
                             "reason": "不是水平或垂直轴线"})
    xs = _unique_positions(vertical)
    ys = _unique_positions(horizontal)
    if len(xs) != len(vertical) or len(ys) != len(horizontal):
        rejected.append({"reason": "存在重复/共线的 DOTE 线段"})
    return {
        "ok": not rejected,
        "vertical_offsets": xs,
        "horizontal_offsets": ys,
        "vertical_count": len(xs),
        "horizontal_count": len(ys),
        "line_count": len(records),
        "rejected": rejected,
    }


def _axis_annotation_state(geom: dict[str, Any]) -> dict[str, Any]:
    """Classify the native AXIS dimensions by which axis direction they annotate.

    T20 creates four ``TDbDimension2`` objects per direction.  Dimensions for
    vertical axes span the grid's x range and sit outside its top/bottom
    bounds; dimensions for horizontal axes span the y range and sit left/right
    of the grid.  Placement plus coverage is used instead of bbox aspect ratio
    so narrow grids with proportionally large dimension text still classify
    correctly.  Anything ambiguous is reported as unclassified (fail closed).
    """
    if not geom.get("ok"):
        return {"ok": False, "error": "DOTE 轴网回读无效",
                "vertical": 0, "horizontal": 0, "unclassified": []}
    try:
        xs = [float(v) for v in geom.get("vertical_offsets", [])]
        ys = [float(v) for v in geom.get("horizontal_offsets", [])]
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "轴线偏移不是数值",
                "vertical": 0, "horizontal": 0, "unclassified": []}
    if len(xs) < 2 or len(ys) < 2:
        return {"ok": False, "error": "轴线不足，无法分类轴网标注",
                "vertical": 0, "horizontal": 0, "unclassified": []}
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    tol_x = max(1e-4, (xmax - xmin) * 1e-6)
    tol_y = max(1e-4, (ymax - ymin) * 1e-6)
    vertical: list[str] = []
    horizontal: list[str] = []
    unclassified: list[dict[str, Any]] = []
    for item in geom.get("native_axis_dimensions", []) or []:
        handle = str(item.get("handle", "?"))
        bbox = item.get("bbox")
        try:
            lo_x, lo_y = float(bbox[0][0]), float(bbox[0][1])
            hi_x, hi_y = float(bbox[1][0]), float(bbox[1][1])
            values = (lo_x, lo_y, hi_x, hi_y)
            if not all(math.isfinite(v) for v in values) or hi_x < lo_x or hi_y < lo_y:
                raise ValueError("包围盒无效")
        except Exception as exc:  # noqa: BLE001
            unclassified.append({"handle": handle,
                                 "reason": f"尺寸包围盒无效：{exc}"})
            continue
        spans_x = lo_x <= xmin + tol_x and hi_x >= xmax - tol_x
        spans_y = lo_y <= ymin + tol_y and hi_y >= ymax - tol_y
        is_vertical_direction = spans_x and (
            hi_y <= ymin + tol_y or lo_y >= ymax - tol_y)
        is_horizontal_direction = spans_y and (
            hi_x <= xmin + tol_x or lo_x >= xmax - tol_x)
        if is_vertical_direction == is_horizontal_direction:
            unclassified.append({
                "handle": handle,
                "reason": "尺寸不贴合单一方向的轴线范围与外侧位置",
                "bbox": [[lo_x, lo_y], [hi_x, hi_y]],
            })
        elif is_vertical_direction:
            vertical.append(handle)
        else:
            horizontal.append(handle)
    return {
        "ok": not unclassified,
        "vertical": len(vertical),
        "horizontal": len(horizontal),
        "vertical_handles": vertical,
        "horizontal_handles": horizontal,
        "unclassified": unclassified,
    }


def _plan_start(geom: dict[str, Any], resume: bool) -> dict[str, Any]:
    """Decide whether to start fresh, resume one completed direction, or stop."""
    labels = int(geom.get("existing_labels") or 0)
    if labels == 0:
        return {"ok": True, "mode": "fresh",
                "missing_directions": ["vertical", "horizontal"],
                "completed_directions": []}
    if not resume:
        message = (
            "图中已有原生轴号集；一键工具默认只处理未标注轴网，防止重复。"
            "若上次只完成一个方向，可显式传 resume=True 续跑缺失方向。"
        )
        return {"ok": False, "error": message}

    label_items = list(geom.get("native_labels") or [])
    if len(label_items) != labels:
        return {"ok": False,
                "error": "原生轴号集回读不完整，无法确认能否安全续跑。"}
    for item in label_items:
        if str(item.get("layer", "")).upper() != NATIVE_ANNOTATION_LAYER:
            return {"ok": False,
                    "error": "已有原生轴号集不在 AXIS 图层，无法确认能否安全续跑。"}
    state = _axis_annotation_state(geom)
    if not state.get("ok"):
        return {"ok": False,
                "error": "AXIS 图层存在无法归类或歧义的尺寸对象，无法安全续跑。",
                "annotation_state": state}
    v_count = int(state["vertical"])
    h_count = int(state["horizontal"])
    if labels == 2 and v_count == 4 and h_count == 4:
        return {"ok": True, "mode": "already_complete",
                "missing_directions": [],
                "completed_directions": ["vertical", "horizontal"],
                "annotation_state": state}
    if labels == 1 and ((v_count == 4 and h_count == 0)
                        or (v_count == 0 and h_count == 4)):
        completed = "vertical" if v_count == 4 else "horizontal"
        missing = "horizontal" if completed == "vertical" else "vertical"
        return {"ok": True, "mode": "resume",
                "missing_directions": [missing],
                "completed_directions": [completed],
                "annotation_state": state}
    return {
        "ok": False,
        "error": (
            "已有原生轴号集与 AXIS 尺寸不构成可安全续跑的单一完整方向"
            "（需要 1 个轴号集和同一方向的 4 个尺寸，或已完整的 2 个轴号集与 4+4 个尺寸）；"
            "未修改图纸，未发送点击。"
        ),
        "annotation_state": state,
    }


def _axis_geometry_impl() -> dict[str, Any]:
    """COM worker: inspect DOTE lines, existing native labels and dimensions."""
    from .tianzheng_query import normalize_type

    doc = acad_conn._active_document()
    msp = doc.ModelSpace
    records: list[dict[str, Any]] = []
    existing_labels = 0
    dimension_count = 0
    native_labels: list[dict[str, Any]] = []
    native_axis_dimensions: list[dict[str, Any]] = []

    def bbox_of(ent: Any) -> Any:
        try:
            lo, hi = ent.GetBoundingBox()
            return [[float(lo[0]), float(lo[1])],
                    [float(hi[0]), float(hi[1])]]
        except Exception:  # noqa: BLE001
            return None

    for i in range(int(msp.Count)):
        ent = msp.Item(i)
        try:
            name = str(ent.ObjectName)
        except Exception:  # noqa: BLE001
            continue
        upper = name.upper()
        try:
            layer = str(ent.Layer)
        except Exception:  # noqa: BLE001
            layer = ""
        handle = str(getattr(ent, "Handle", "?"))
        if NATIVE_LABEL_NAME in upper:
            existing_labels += 1
            native_labels.append({"handle": handle, "layer": layer,
                                  "bbox": bbox_of(ent)})
        if "DIMENSION" in upper:
            dimension_count += 1
            if layer.upper() == NATIVE_ANNOTATION_LAYER:
                native_axis_dimensions.append({
                    "handle": handle, "layer": layer, "bbox": bbox_of(ent)})
        if normalize_type(name) != "LINE":
            continue
        if layer.upper() != AXIS_LAYER:
            continue
        try:
            import win32com.client as win32com

            typed = win32com.CastTo(ent, "IAcadLine")
            records.append({
                "handle": handle,
                "start": [float(typed.StartPoint[0]), float(typed.StartPoint[1])],
                "end": [float(typed.EndPoint[0]), float(typed.EndPoint[1])],
            })
        except Exception as exc:  # noqa: BLE001
            records.append({"handle": str(getattr(ent, "Handle", "?")),
                            "invalid": f"{type(exc).__name__}: {exc}"})
    summary = _summarize_dote_lines(records)
    summary.update({
        "document": acad_conn.doc_name(doc, "?"),
        "existing_labels": existing_labels,
        "dimension_count": dimension_count,
        "dote_line_count": len(records),
        "native_labels": native_labels,
        "native_axis_dimensions": native_axis_dimensions,
    })
    return summary


def _red_point_in_gap(raw: bytes | memoryview, width: int, fixed: int,
                      lo: int, hi: int, *, vertical: bool) -> int | None:
    """Find a red pixel in (lo, hi) on one fixed column or row."""
    lo, hi = lo + 3, hi - 3
    if hi < lo:
        return None
    middle = (lo + hi) // 2
    limit = max(middle - lo, hi - middle)
    for delta in range(limit + 1):
        for pos in (middle - delta, middle + delta):
            if pos < lo or pos > hi:
                continue
            x, y = (fixed, pos) if vertical else (pos, fixed)
            if _is_red(raw, width, x, y):
                return pos
    return None


def _choose_axis_points(raw: bytes | memoryview, width: int, height: int,
                        vertical_pixels: list[int], horizontal_pixels: list[int],
                        *, vertical: bool) -> dict[str, Any]:
    """Choose two visible line points, using the widest gap away from crossings."""
    fixed = vertical_pixels if vertical else horizontal_pixels
    crossings = sorted(horizontal_pixels if vertical else vertical_pixels)
    gaps = sorted(
        ((hi - lo, lo, hi) for lo, hi in zip(crossings, crossings[1:])),
        reverse=True,
    )
    for gap, lo, hi in gaps:
        if gap < 12:
            continue
        points: list[list[int]] = []
        for position in fixed:
            other = _red_point_in_gap(raw, width, int(position), int(lo), int(hi),
                                      vertical=vertical)
            if other is None:
                break
            points.append([int(position), other] if vertical else [other, int(position)])
        if len(points) == len(fixed):
            return {"ok": True, "points": points}
    return {"ok": False, "error": "没有找到避开轴线交点的可见红色线段"}


def _detect_geometry(raw: bytes | memoryview, width: int, height: int,
                     geom: dict[str, Any]) -> dict[str, Any]:
    detected = _detect_red_lines(raw, width, height)
    vcols = [line["pixel"] for line in detected["vertical_pixels"]]
    hrows = [line["pixel"] for line in detected["horizontal_pixels"]]
    v_fit = _fit_axis_pixels(geom["vertical_offsets"], vcols,
                             image_axis_reversed=False)
    h_fit = _fit_axis_pixels(geom["horizontal_offsets"], hrows,
                             image_axis_reversed=True)
    counts_ok = (len(vcols) == geom["vertical_count"]
                 and len(hrows) == geom["horizontal_count"])
    if not counts_ok:
        return {
            "ok": False,
            "stage": "detect",
            "error": (f"截图识别到竖轴 {len(vcols)} 条、横轴 {len(hrows)} 条，"
                      f"几何为 {geom['vertical_count']}/{geom['horizontal_count']} 条；未发送点击。"),
            "detected": {"vertical_pixels": vcols, "horizontal_pixels": hrows},
            "threshold": detected["threshold"],
        }
    if not v_fit["ok"] or not h_fit["ok"]:
        return {
            "ok": False,
            "stage": "detect",
            "error": "识别到的红线位置与轴网几何间距不一致；未发送点击。",
            "detected": {"vertical_pixels": vcols, "horizontal_pixels": hrows},
            "fits": {"vertical": v_fit, "horizontal": h_fit},
        }
    vertical_points = _choose_axis_points(raw, width, height, vcols, hrows, vertical=True)
    horizontal_points = _choose_axis_points(raw, width, height, vcols, hrows, vertical=False)
    if not vertical_points.get("ok") or not horizontal_points.get("ok"):
        return {
            "ok": False,
            "stage": "detect",
            "error": (vertical_points.get("error") or horizontal_points.get("error")),
            "detected": {"vertical_pixels": vcols, "horizontal_pixels": hrows},
        }
    return {
        "ok": True,
        "vertical_pixels": vcols,
        "horizontal_pixels": hrows,
        "vertical_points": [vertical_points["points"][0], vertical_points["points"][-1]],
        "vertical_all_points": vertical_points["points"],
        "horizontal_points": [horizontal_points["points"][0], horizontal_points["points"][-1]],
        "horizontal_all_points": horizontal_points["points"],
        "fits": {"vertical": v_fit, "horizontal": h_fit},
    }


def annotate_axis_grid(zoom_factor: float = 0.8, maximize: bool = True,
                       save: bool = False, resume: bool = False) -> dict[str, Any]:
    """One call: prepare view, detect DOTE axes, run both native GUI directions.

    A fresh grid with no existing ``TDbAxisLabelSet`` is accepted by default.
    With ``resume=True``, one already-complete direction is recognised from
    native AXIS dimension readback and only the missing direction is clicked;
    a fully annotated grid is left untouched and reported as already complete.
    A verified first direction is preserved if the other direction fails; the
    return value reports that partial state and never retries blindly.
    """
    if not gui_select.gui_enabled():
        raise acad_conn.AcadError(
            f"宿主没有桌面控制能力（{gui_select.GUI_ENV} 未开启）。这条命令需要真实鼠标点选。")
    result: dict[str, Any] = {
        "ok": False,
        "stage": "precondition",
        "partial": False,
        "outcome": "not_started",
        "document": None,
        "directions": {},
        "resume_requested": bool(resume),
        "resumed": False,
        "resume": None,
        "saved": False,
        "error": None,
    }
    try:
        geom = acad_conn._com(_axis_geometry_impl, timeout=90)
        result["document"] = geom.get("document")
        result["geometry_before"] = geom
        if not geom.get("ok"):
            result["error"] = "DOTE 图层必须只包含水平/垂直线段，且不能重复共线。"
            result["details"] = geom.get("rejected")
            return result
        if geom.get("vertical_count", 0) < 2 or geom.get("horizontal_count", 0) < 2:
            result["error"] = "DOTE 轴网至少需要 2 条竖轴和 2 条横轴。"
            return result
        plan = _plan_start(geom, resume)
        result["resume"] = {
            "mode": plan.get("mode"),
            "completed_directions": plan.get("completed_directions", []),
            "missing_directions": plan.get("missing_directions", []),
            "annotation_state": plan.get("annotation_state"),
        }
        if not plan.get("ok"):
            result["error"] = plan.get("error")
            return result
        if plan.get("mode") == "already_complete":
            result.update({
                "ok": True,
                "stage": "complete",
                "partial": False,
                "outcome": "already_complete",
                "error": None,
                "verified": {
                    "native_axis_label_sets": geom.get("existing_labels"),
                    "dimensions_added": 0,
                    "native_axis_dimensions": len(geom.get("native_axis_dimensions", [])),
                    "dote_lines": geom.get("dote_line_count"),
                },
                "message": "竖向、横向原生轴网标注已完整（2 个轴号集、4+4 个 AXIS 尺寸）；未修改图纸，不需要保存。",
            })
            return result
        pending_directions = list(plan.get("missing_directions") or [])
        if not pending_directions:
            result["error"] = "没有可执行的缺失轴网方向。"
            return result
        result["missing_directions"] = pending_directions
        if plan.get("mode") == "resume":
            result["resumed"] = True
            result["partial"] = True
            result["outcome"] = "partial"
        completed_count = len(plan.get("completed_directions") or [])

        def stop_before_input() -> None:
            if completed_count > 0:
                result["partial"] = True
                result["outcome"] = "partial"
            else:
                result["partial"] = False
                result["outcome"] = "not_started"

        def prepare_and_detect(direction: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
            stage = "vertical" if direction == "vertical" else "horizontal"
            prepared = gui_select.prepare_gui_view(zoom_factor, maximize)
            result["document"] = prepared.get("document") or result["document"]
            if not prepared.get("ok"):
                result["stage"] = stage
                result["error"] = prepared.get("error") or "视图准备失败，未发送点击。"
                stop_before_input()
                return None
            hwnd = int(prepared["hwnd"])
            if not sendinput.ensure_focus(hwnd, attempts=2, settle=0.2):
                result["stage"] = stage
                result["error"] = "CAD 没有保持前台，截图可能被遮挡；未发送点击。"
                stop_before_input()
                return None
            image = _capture_screen()
            detected = _detect_geometry(
                image["raw"], image["width"], image["height"], geom)
            if not detected.get("ok"):
                result["stage"] = "detect" if stage == "vertical" else stage + "_detect"
                result["error"] = detected.get("error")
                result["detected"] = detected
                stop_before_input()
                return None
            return prepared, detected

        for direction in pending_directions:
            captured = prepare_and_detect(direction)
            if captured is None:
                return result
            prepared, detected = captured
            result[f"detected_{direction}"] = {
                "pixels": detected[f"{direction}_pixels"],
                "fits": detected["fits"],
            }
            run = gui_select.run_select_command(
                "TMultAxisDim",
                handles=[],
                screen_points=detected[f"{direction}_points"],
                verify_type=AXIS_LABEL_TYPE,
                expect_delta=1,
                settle=0.65,
                wait=4.0,
            )
            result["directions"][direction] = run
            result["stage"] = direction
            label = "竖向" if direction == "vertical" else "横向"
            if run.get("ok") is not True:
                if run.get("ok") is None:
                    result["outcome"] = "uncertain"
                    result["partial"] = True if completed_count > 0 else None
                else:
                    result["outcome"] = "partial" if completed_count > 0 else "failed"
                    if completed_count > 0:
                        result["partial"] = True
                    else:
                        result["partial"] = False if not run.get("typed_delta") else None
                if completed_count > 0:
                    result["error"] = (
                        f"{label}轴网标注未得到确认；已有方向结果已保留，没有盲重试。")
                else:
                    result["error"] = "竖向轴网标注未得到确认；已停步，没有继续横向。"
                return result
            completed_count += 1
            if completed_count < 2:
                result["partial"] = True
                result["outcome"] = "partial"

        after = acad_conn._com(_axis_geometry_impl, timeout=90)
        result["geometry_after"] = after
        annotation_after = _axis_annotation_state(after)
        result["annotation_state_after"] = annotation_after
        verified = (
            after.get("ok")
            and after.get("vertical_count") == geom.get("vertical_count")
            and after.get("horizontal_count") == geom.get("horizontal_count")
            and after.get("existing_labels") == 2
            and annotation_after.get("ok")
            and annotation_after.get("vertical") == 4
            and annotation_after.get("horizontal") == 4
            and after.get("dimension_count", 0) - geom.get("dimension_count", 0)
            >= 4 * len(pending_directions)
        )
        result["stage"] = "verify"
        if not verified:
            result["outcome"] = "partial"
            result["error"] = (
                "两个方向均返回成功，但最终原生实体回读未达到 2 个轴号集、"
                "4+4 个分方向 AXIS 尺寸及预期新增数量。")
            return result
        result["partial"] = False
        result["outcome"] = "completed"
        result["ok"] = True
        result["stage"] = "complete"
        result["error"] = None
        result["verified"] = {
            "native_axis_label_sets": after.get("existing_labels"),
            "dimensions_added": after.get("dimension_count", 0) - geom.get("dimension_count", 0),
            "native_axis_dimensions": len(after.get("native_axis_dimensions", [])),
            "dote_lines": after.get("dote_line_count"),
        }
        result["message"] = (
            "竖向、横向原生轴网标注均已生成并回读验证。"
            if not result["resumed"]
            else "续跑仅补缺失方向；竖向、横向原生轴网标注均已生成并回读验证。"
        )
        if save:
            from . import native_tools

            saved = native_tools.save_drawing()
            result["save_result"] = saved
            result["saved"] = bool(saved.get("saved"))
            if not result["saved"]:
                result["ok"] = False
                result["stage"] = "save"
                result["outcome"] = "modified_not_saved"
                result["error"] = "标注已完成，但保存未确认。"
        return result
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["outcome"] = "uncertain" if result.get("partial") else "failed"
        return result
