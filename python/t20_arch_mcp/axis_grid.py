"""axis_grid.py — 非交互自定义轴网：DOTE 原生 LINE + TAxisDim2p 批量标注。

反馈来源：T30-Arch V1.0 Build241231 + AutoCAD 2024。本项目未复测该命令链；
这里把可验证的部分做实：逐线报告句柄、写后统计 DOTE/LINE，标注以类型增量判断。
"""
from __future__ import annotations

import math
import time
from typing import Any

from .acad_conn import (
    AcadError, _active_document, _com, allow_foreign_document,
    call_with_retry, is_busy_error, is_owned_document,
)


PLAIN_AXIS_LAYER = "T20-AXIS-COMPAT"


def _safe_doc_name(doc: Any) -> str:
    # Immediately after creating/regenerating a drawing AutoCAD may briefly
    # reject this diagnostic read. It must not turn completed geometry into
    # an apparent failure; callers verify via entity counts and readbacks.
    try:
        return str(doc.Name)
    except Exception:  # noqa: BLE001
        return ""


def _finite(value: Any, name: str) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise AcadError(f"{name} 必须是数值。") from exc
    if not math.isfinite(out):
        raise AcadError(f"{name} 必须是有限数值。")
    return out


def _axis_positions(offsets: Any, spacings: Any, label: str) -> list[float]:
    if offsets is not None and spacings is not None:
        raise AcadError(f"{label} 的 offsets 与 spacings 只能给一种。")
    if offsets is not None:
        vals = [_finite(v, label + " offset") for v in offsets]
        if not vals:
            raise AcadError(f"{label} 至少需要一根轴线（offsets 不可为空）。")
        if any(b - a <= 1e-9 for a, b in zip(vals, vals[1:])):
            raise AcadError(f"{label} offsets 必须严格递增且不能重复。")
        return vals
    if spacings is not None and len(spacings) > 0:
        gaps = [_finite(v, label + " spacing") for v in spacings]
        if any(v <= 0 for v in gaps):
            raise AcadError(f"{label} 间距必须大于 0。")
        out = [0.0]
        for gap in gaps:
            out.append(out[-1] + gap)
        return out
    raise AcadError(f"{label} 需要 offsets（各轴线位置）或 spacings（各跨间距，n 个间距产生 n+1 根轴）。")


def parse_point(value: Any, label: str = "point") -> tuple[float, float]:
    if isinstance(value, str):
        parts = value.replace(";", ",").split(",")
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        raise AcadError(f"{label} 需要 x,y 或 [x,y]。")
    if len(parts) < 2:
        raise AcadError(f"{label} 需要 x,y。")
    return _finite(parts[0], label + " x"), _finite(parts[1], label + " y")


def format_point(point: Any) -> str:
    x, y = parse_point(point)
    return f"{x:g},{y:g}"


def build_axis_geometry(*, origin: Any = (0, 0), x_offsets: Any = None, y_offsets: Any = None,
                        x_spacings: Any = None, y_spacings: Any = None,
                        extension: float = 0.0) -> dict[str, Any]:
    """纯计算：距原点各轴偏移 -> 具体 LINE 两端坐标；不访问 CAD。"""
    ox, oy = parse_point(origin, "origin")
    ext = _finite(extension, "extension")
    if ext < 0:
        raise AcadError("extension 必须大于或等于 0。")
    xs = _axis_positions(x_offsets, x_spacings, "x")
    ys = _axis_positions(y_offsets, y_spacings, "y")
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    segments: list[dict[str, Any]] = []
    # 竖轴沿 Y 跨越所有横轴，横轴沿 X 跨越所有竖轴；均可向两端统一外伸 extent。
    for offset in xs:
        x = ox + offset
        segments.append({"kind": "vertical", "offset": offset,
                         "start": [x, oy + ymin - ext], "end": [x, oy + ymax + ext]})
    for offset in ys:
        y = oy + offset
        segments.append({"kind": "horizontal", "offset": offset,
                         "start": [ox + xmin - ext, y], "end": [ox + xmax + ext, y]})
    return {
        "origin": [ox, oy], "extension": ext, "x_offsets": xs, "y_offsets": ys,
        "bounds": [ox + xmin, oy + ymin, ox + xmax, oy + ymax],
        "segments": segments, "layer": "DOTE",
        "vertical_count": len(xs), "horizontal_count": len(ys), "axis_count": len(segments),
        "annotation_points": {
            "vertical": [[ox + xmin, oy + (ymin + ymax) / 2.0], [ox + xmax, oy + (ymin + ymax) / 2.0]],
            "horizontal": [[ox + (xmin + xmax) / 2.0, oy + ymin], [ox + (xmin + xmax) / 2.0, oy + ymax]],
        },
    }


def _dote_line_count(doc: Any) -> int:
    from .tianzheng_query import normalize_type

    count = 0
    for i in range(doc.ModelSpace.Count):
        try:
            ent = doc.ModelSpace.Item(i)
            # AutoCAD reports a native line's COM ObjectName as "AcDbLine",
            # whereas the unit-test double used to say "LINE".  Normalize the
            # real DXF class name; otherwise verification rejects six lines
            # that were actually created on DOTE and skips annotations.
            object_name = normalize_type(str(getattr(ent, "ObjectName", "")))
            if object_name == "LINE" and str(getattr(ent, "Layer", "")).upper() == "DOTE":
                count += 1
        except Exception as exc:  # noqa: BLE001
            # Let the surrounding call_with_retry redo the whole count when
            # AutoCAD rejects an individual Item/Layer read.  Silently
            # skipping a busy entity would undercount healthy DOTE lines.
            from .acad_conn import is_busy_error
            if is_busy_error(exc):
                raise
            continue
    return count


def _draw_axes_impl(segments: list[dict[str, Any]]) -> dict[str, Any]:
    from .template_clone import _vpt

    doc = _active_document()
    if not is_owned_document(doc) and not allow_foreign_document():
        raise AcadError(f"Refusing to modify '{getattr(doc, 'Name', '?')}': this server did not create it.")
    # A freshly created drawing can finish initialising asynchronously.  The
    # very first COM read may be rejected even though the document is already
    # registered as owned.  Warm up that first read with a bounded retry;
    # otherwise a common create_drawing -> create_axis_grid sequence fails
    # before adding any entity.  Only RPC "call rejected/retry later" errors
    # are retried here; genuine property or programming errors still surface.
    call_with_retry(
        lambda: int(doc.ModelSpace.Count), attempts=30, delay=0.5,
        label="读取新图模型空间（创建轴网前）",
    )
    before = call_with_retry(
        lambda: _dote_line_count(doc), attempts=30, delay=0.5,
        label="统计创建前的 DOTE/LINE",
    )

    def _ensure_dote_layer() -> bool:
        try:
            doc.Layers.Item("DOTE")
            return False
        except Exception as exc:  # noqa: BLE001
            if is_busy_error(exc):
                raise
            try:
                doc.Layers.Add("DOTE")
                return True
            except Exception as add_exc:  # noqa: BLE001
                if is_busy_error(add_exc):
                    raise
                raise AcadError(
                    f"创建 DOTE 图层失败：{type(add_exc).__name__}: {add_exc}"
                ) from add_exc

    # A just-created drawing may still reject the layer-table lookup or Add
    # briefly after ModelSpace starts answering.  Treat only RPC busy errors as
    # retryable, including when Layers.Item is busy (otherwise it is mistaken
    # for a missing layer and a second rejected call aborts the whole grid).
    layer_created = call_with_retry(
        _ensure_dote_layer, attempts=30, delay=0.5, label="确保 DOTE 图层（创建轴网前）",
    )

    axes: list[dict[str, Any]] = []
    errors: list[str] = []
    for idx, seg in enumerate(segments):
        line = None
        handle = ""
        try:
            sx, sy = float(seg["start"][0]), float(seg["start"][1])
            ex, ey = float(seg["end"][0]), float(seg["end"][1])
            line = call_with_retry(
                lambda: doc.ModelSpace.AddLine(_vpt(sx, sy), _vpt(ex, ey)),
                attempts=30, delay=0.5, label=f"创建第 {idx + 1} 根轴线的 LINE",
            )
            handle = str(call_with_retry(
                lambda: line.Handle, attempts=30, delay=0.5,
                label=f"回读第 {idx + 1} 根轴线的 Handle",
            ))
            call_with_retry(
                lambda: setattr(line, "Layer", "DOTE"),
                attempts=30, delay=0.5, label=f"把第 {idx + 1} 根轴线设到 DOTE 图层",
            )
            actual_layer = str(call_with_retry(
                lambda: line.Layer, attempts=30, delay=0.5,
                label=f"回读第 {idx + 1} 根轴线的图层",
            ))
            if actual_layer.upper() != "DOTE":
                raise AcadError(f"实体所在图层回读为 {actual_layer!r}，不是 DOTE。")
            axes.append({"index": idx, "kind": seg["kind"], "offset": seg["offset"], "ok": True,
                         "handle": handle, "layer": actual_layer,
                         "start": [sx, sy], "end": [ex, ey]})
        except Exception as exc:  # noqa: BLE001
            cleaned = False
            if line is not None:
                try:
                    # 只清理本次刚 AddLine 出来、却未通过图层校验的实体。
                    failed_layer = str(call_with_retry(
                        lambda: line.Layer, attempts=10, delay=0.25,
                        label=f"清理前回读第 {idx + 1} 根轴线的图层",
                    ))
                    if failed_layer.upper() != "DOTE":
                        call_with_retry(
                            line.Delete, attempts=10, delay=0.25,
                            label=f"清理第 {idx + 1} 根未完成轴线的 LINE",
                        )
                        cleaned = True
                except Exception:  # noqa: BLE001
                    pass
            entry = {"index": idx, "kind": seg.get("kind"), "offset": seg.get("offset"),
                     "ok": False, "error": f"{type(exc).__name__}: {exc}"[:240], "cleaned": cleaned}
            if handle:
                entry["handle"] = handle
            axes.append(entry)
            errors.append(f"axis {idx}: {entry['error']}")
    regen_ok = True
    try:
        call_with_retry(
            lambda: doc.Regen(1), attempts=30, delay=0.5, label="重生成并刷新新轴网",
        )
    except Exception:  # noqa: BLE001
        regen_ok = False
    try:
        after = call_with_retry(
            lambda: _dote_line_count(doc), attempts=30, delay=0.5,
            label="统计写入后的 DOTE/LINE",
        )
    except Exception as exc:  # noqa: BLE001
        after = None
        errors.append(f"写入后统计 DOTE/LINE 失败：{type(exc).__name__}: {exc}")
    created_count = sum(1 for a in axes if a["ok"])
    delta = (after - before) if after is not None else None
    verified = bool(not errors and regen_ok and after is not None and delta == len(segments) == created_count)
    if not verified:
        if not regen_ok and not errors:
            errors.append("Regen 失败，无法确认 DOTE/LINE 最终状态。")
        elif delta != len(segments) and after is not None:
            errors.append(f"DOTE/LINE 增量 {delta} 与请求轴数 {len(segments)} 不一致。")
    return {
        "ok": verified, "attempted_count": len(segments), "created_count": created_count,
        "failed_count": len(segments) - created_count,
        "partial": 0 < created_count < len(segments), "axes": axes, "errors": errors[:10],
        "layer": "DOTE", "layer_created": layer_created, "regen_ok": regen_ok,
        "dote_lines_before": before, "dote_lines_after": after, "dote_lines_delta": delta,
        "document": _safe_doc_name(doc),
    }


def create_axis_grid_geometry(**kwargs: Any) -> dict[str, Any]:
    """只创建 DOTE 轴线，不发天正标注命令。"""
    geometry = build_axis_geometry(**kwargs)
    return _com(_draw_axes_impl, geometry["segments"], timeout=180.0)


def annotate_axis_span(start_point: Any, end_point: Any, timeout_seconds: float = 30.0) -> dict[str, Any]:
    """TAxisDim2p：首末轴线上各一点，再用空输入（回车）结束排除选择。"""
    from . import tianzheng_runner

    first, last = format_point(start_point), format_point(end_point)
    result = tianzheng_runner.run_command(
        "TAxisDim2p", [first, last, ""], verify_type="TCH_AXIS_LABEL", timeout=timeout_seconds,
    )
    result["ok"] = bool(result.get("success"))
    result["command"] = "TAxisDim2p"
    result["input_note"] = "首轴点、末轴点、回车结束排除选择；等待类型增量校验。"
    return result


def annotate_single_axis(point: Any, timeout_seconds: float = 30.0) -> dict[str, Any]:
    """TAxisDimp：给单根轴标注；只传轴线上一点，不额外附加回车。

    贡献者的实测描述只给出单轴命令与点位，没有说明它需要回车；不要把批量
    TAxisDim2p 的“回车结束排除选择”套到这条命令上。
    """
    from . import tianzheng_runner

    result = tianzheng_runner.run_command(
        "TAxisDimp", [format_point(point)], verify_type="TCH_AXIS_LABEL", timeout=timeout_seconds,
    )
    result["ok"] = bool(result.get("success"))
    result["command"] = "TAxisDimp"
    result["input_note"] = "单轴线上一点；未额外发送回车。该命令的完整交互序列尚未在本项目复测。"
    return result


def _axis_letter(index: int) -> str:
    """0→A…25→Z，26→AA；纯轴号，不依赖天正自定义实体。"""
    out = ""
    n = index
    while True:
        out = chr(65 + n % 26) + out
        n = n // 26 - 1
        if n < 0:
            return out


def _plain_axis_counts(doc: Any, layer: str) -> dict[str, int]:
    from .tianzheng_query import normalize_type

    counts = {"TEXT": 0, "CIRCLE": 0, "LINE": 0}
    for i in range(doc.ModelSpace.Count):
        try:
            ent = doc.ModelSpace.Item(i)
            if str(getattr(ent, "Layer", "")).upper() != layer.upper():
                continue
            name = normalize_type(str(getattr(ent, "ObjectName", "")))
            if name in counts:
                counts[name] += 1
        except Exception:  # noqa: BLE001
            continue
    return counts


def _plain_axis_counts_when_ready(doc: Any, layer: str,
                                  attempts: int = 20, delay: float = 0.25) -> dict[str, int]:
    """Regen 后 AutoCAD 可能短暂 RPC_E_CALL_REJECTED；只重试读取，不重画图元。"""
    last: BaseException | None = None
    for _ in range(attempts):
        try:
            return _plain_axis_counts(doc, layer)
        except Exception as exc:  # noqa: BLE001
            if not is_busy_error(exc):
                raise
            last = exc
            time.sleep(delay)
    raise AcadError(
        f"AutoCAD 在兼容标注 Regen 后持续忙碌，{attempts * delay:.2f}s 内未返回图元统计：{last}"
    )


def _draw_plain_axis_annotations_impl(geometry: dict[str, Any], direction: str) -> dict[str, Any]:
    """兼容层：用普通 AutoCAD TEXT/CIRCLE/LINE 画轴号气泡、引线与跨距文字。

    仅在调用方已决定替换失败的 TAxisDim2p 时使用。它不创建 TCH_AXIS_LABEL，
    不改 DOTE 轴线，也不冒充天正原生标注；每个图元都回读图层，文字回读内容。
    """
    from .template_clone import _vpt

    if direction not in ("vertical", "horizontal"):
        raise AcadError("direction 必须是 vertical 或 horizontal。")
    doc = _active_document()
    if not is_owned_document(doc) and not allow_foreign_document():
        raise AcadError(f"Refusing to modify '{getattr(doc, 'Name', '?')}': this server did not create it.")
    layer = PLAIN_AXIS_LAYER
    radius, text_height, gap = 400.0, 300.0, 350.0
    ox, oy = (float(v) for v in geometry["origin"])
    xmin, ymin, xmax, ymax = (float(v) for v in geometry["bounds"])
    ext = float(geometry["extension"])
    offsets = [float(v) for v in geometry["x_offsets" if direction == "vertical" else "y_offsets"]]
    count = len(offsets)
    if count < 2:
        raise AcadError("普通标注兼容层至少需要两根同向轴线。")
    before = _plain_axis_counts(doc, layer)
    layer_created = False
    errors: list[str] = []
    items: list[dict[str, Any]] = []
    try:
        doc.Layers.Item(layer)
    except Exception:  # noqa: BLE001
        try:
            doc.Layers.Add(layer)
            layer_created = True
        except Exception as exc:  # noqa: BLE001
            raise AcadError(f"创建兼容标注图层 {layer} 失败：{type(exc).__name__}: {exc}") from exc

    def add_entity(kind: str, label: str | None, creator: Any, **meta: Any) -> None:
        ent = None
        handle = ""
        try:
            ent = creator()
            handle = str(getattr(ent, "Handle", ""))
            ent.Layer = layer
            actual_layer = str(getattr(ent, "Layer", ""))
            if actual_layer.upper() != layer.upper():
                raise AcadError(f"图元所在图层回读为 {actual_layer!r}，不是 {layer}。")
            entry: dict[str, Any] = {"kind": kind, "ok": True, "handle": handle, "layer": actual_layer, **meta}
            if label is not None:
                actual_text = str(getattr(ent, "TextString", ""))
                if actual_text != label:
                    raise AcadError(f"文字回读为 {actual_text!r}，应为 {label!r}。")
                entry["text"] = actual_text
            items.append(entry)
        except Exception as exc:  # noqa: BLE001
            cleaned = False
            if ent is not None:
                try:
                    if str(getattr(ent, "Layer", "")).upper() != layer.upper():
                        ent.Delete()
                        cleaned = True
                except Exception:  # noqa: BLE001
                    pass
            entry = {"kind": kind, "ok": False, "error": f"{type(exc).__name__}: {exc}"[:240], "cleaned": cleaned, **meta}
            if handle:
                entry["handle"] = handle
            items.append(entry)
            errors.append(f"{kind}: {entry['error']}")

    if direction == "vertical":
        bottom, top = ymin - ext, ymax + ext
        centers = [(ox + off, bottom - gap - radius) for off in offsets]
        labels = [str(i + 1) for i in range(count)]
    else:
        left, right = xmin - ext, xmax + ext
        centers = [(left - gap - radius, oy + off) for off in offsets]
        labels = [_axis_letter(i) for i in range(count)]

    for (cx, cy), label in zip(centers, labels):
        add_entity("CIRCLE", None, lambda cx=cx, cy=cy: doc.ModelSpace.AddCircle(_vpt(cx, cy), radius),
                   center=[cx, cy], radius=radius, role="axis_bubble")
        # 不依赖字体居中属性：按字高估算起点，保证每个轴号在圆内可见。
        tx, ty = cx - 0.30 * text_height * len(label), cy - 0.5 * text_height
        add_entity("TEXT", label, lambda label=label, tx=tx, ty=ty: doc.ModelSpace.AddText(label, _vpt(tx, ty), text_height),
                   position=[tx, ty], height=text_height, role="axis_label")
        if direction == "vertical":
            sx, sy, ex, ey = cx, bottom, cx, cy + radius
        else:
            sx, sy, ex, ey = left, cy, cx + radius, cy
        add_entity("LINE", None, lambda sx=sx, sy=sy, ex=ex, ey=ey: doc.ModelSpace.AddLine(_vpt(sx, sy), _vpt(ex, ey)),
                   start=[sx, sy], end=[ex, ey], role="bubble_leader")

    for a, b in zip(offsets, offsets[1:]):
        label = f"{b - a:g}"
        if direction == "vertical":
            mx, my = ox + (a + b) / 2.0, ymax + ext + gap + text_height
        else:
            mx, my = xmax + ext + gap, oy + (a + b) / 2.0 - 0.5 * text_height
        tx = mx - 0.30 * text_height * len(label)
        add_entity("TEXT", label, lambda label=label, tx=tx, ty=my: doc.ModelSpace.AddText(label, _vpt(tx, ty), text_height),
                   position=[tx, my], height=text_height, role="span_text", span=[b - a])

    regen_ok = True
    try:
        doc.Regen(1)
    except Exception:  # noqa: BLE001
        regen_ok = False
    try:
        after = _plain_axis_counts_when_ready(doc, layer)
    except Exception as exc:  # noqa: BLE001
        after = None
        errors.append(f"写入后统计兼容标注失败：{type(exc).__name__}: {exc}")
    expected = {"TEXT": 2 * count - 1, "CIRCLE": count, "LINE": count}
    deltas = ({k: after[k] - before[k] for k in expected} if after is not None else None)
    attempted = sum(expected.values())
    created = sum(1 for item in items if item["ok"])
    verified = bool(not errors and regen_ok and deltas == expected and created == attempted)
    if not verified:
        if not regen_ok and not errors:
            errors.append("Regen 失败，不能确认兼容标注最终状态。")
        elif deltas != expected and deltas is not None:
            errors.append(f"兼容标注类型增量 {deltas} 与期望 {expected} 不一致。")
    return {
        "ok": verified, "success": verified, "verified": verified, "fallback": True,
        "command": "PLAIN_AXIS_FALLBACK", "mode": "plain_compat", "direction": direction,
        "layer": layer, "layer_created": layer_created, "attempted_count": attempted,
        "created_count": created, "failed_count": attempted - created,
        "partial": 0 < created < attempted, "items": items, "errors": errors[:10],
        "expected_type_counts": expected, "before_counts": before, "after_counts": after,
        "type_deltas": deltas, "regen_ok": regen_ok, "document": _safe_doc_name(doc),
        "note": "纯 AutoCAD 文字/圆/线兼容标注，不创建 TCH_AXIS_LABEL；不替代原生天正标注的全部语义。",
    }


def _plain_axis_fallback(geometry: dict[str, Any], direction: str, timeout_seconds: float = 120.0) -> dict[str, Any]:
    try:
        return _com(_draw_plain_axis_annotations_impl, geometry, direction, timeout=timeout_seconds)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "success": False, "verified": False, "fallback": True,
                "command": "PLAIN_AXIS_FALLBACK", "mode": "plain_compat", "direction": direction,
                "error": f"{type(exc).__name__}: {exc}"[:240]}


def create_custom_axis_grid(*, origin: Any = (0, 0), x_offsets: Any = None, y_offsets: Any = None,
                            x_spacings: Any = None, y_spacings: Any = None,
                            extension: float = 0.0, annotate: bool = True,
                            annotation_timeout: float = 30.0, plain_fallback: bool = True) -> dict[str, Any]:
    """创建自定义轴网；可选地对两个方向分别发 TAxisDim2p，失败时用普通图元兼容标注。

    若某方向只有一根轴，不自动猜单轴命令，跳过并提示用 annotate_single_axis。
    已创建轴线不会因标注失败回滚；整体 ok 仅在轴线及请求的标注均成功时为 True。
    plain_fallback=True 时，原生标注失败的方向改用普通 AutoCAD TEXT/CIRCLE/LINE；
    原结果保存在该方向的 native_ok/fallback 字段，不把兼容标注记为原生成功。
    """
    geometry = build_axis_geometry(origin=origin, x_offsets=x_offsets, y_offsets=y_offsets,
                                   x_spacings=x_spacings, y_spacings=y_spacings, extension=extension)
    result = _com(_draw_axes_impl, geometry["segments"], timeout=180.0)
    result["geometry"] = {"bounds": geometry["bounds"], "x_offsets": geometry["x_offsets"],
                          "y_offsets": geometry["y_offsets"], "axis_count": geometry["axis_count"]}
    result["annotations"] = []
    if not annotate:
        result["annotation_requested"] = False
        return result
    result["annotation_requested"] = True
    if not result.get("ok"):
        result["annotation_skipped"] = "轴线创建/校验未完全成功，未发标注命令。"
        return result
    skipped: list[str] = []
    for direction in ("vertical", "horizontal"):
        count = int(geometry[direction + "_count"])
        if count < 2:
            skipped.append(f"{direction}: 只有 {count} 根轴；请用 annotate_single_axis(point) 单独标注。")
            continue
        p1, p2 = geometry["annotation_points"][direction]
        try:
            annotation = annotate_axis_span(p1, p2, annotation_timeout)
        except Exception as exc:  # noqa: BLE001
            annotation = {"ok": False, "command": "TAxisDim2p", "error": f"{type(exc).__name__}: {exc}"}
        # Never mutate the caller's/mock's returned mapping in place: each
        # direction gets its own result record, even if a double reuses one.
        annotation = dict(annotation)
        annotation["direction"] = direction
        annotation["start_point"] = format_point(p1)
        annotation["end_point"] = format_point(p2)
        annotation["native_ok"] = bool(annotation.get("ok"))
        if annotation["native_ok"]:
            annotation["verified_by"] = "tianzheng_native"
        elif plain_fallback:
            fallback = _plain_axis_fallback(geometry, direction, timeout_seconds=120.0)
            annotation["fallback"] = fallback
            if fallback.get("ok"):
                annotation["ok"] = True
                annotation["success"] = True
                annotation["verified_by"] = "plain_compat"
        result["annotations"].append(annotation)
    if skipped:
        result["annotation_skipped"] = skipped
    result["annotation_ok_count"] = sum(1 for a in result["annotations"] if a.get("ok"))
    result["annotation_native_ok_count"] = sum(1 for a in result["annotations"] if a.get("native_ok"))
    result["annotation_fallback_ok_count"] = sum(
        1 for a in result["annotations"] if a.get("verified_by") == "plain_compat"
    )
    result["plain_fallback_requested"] = bool(plain_fallback)
    if not result["annotations"] or skipped or any(not a.get("ok") for a in result["annotations"]):
        # 建轴可能已经成功，但请求的标注没有全部完成：不能把整体 ok 留成 True。
        result["ok"] = False
        result["annotation_incomplete"] = True
        result["partial"] = True
        failed = [a.get("direction") for a in result["annotations"] if not a.get("ok")]
        if not result["annotations"]:
            result["error"] = "轴线已创建，但没有可批量标注的方向；请调用 annotate_single_axis。"
        elif failed:
            method = "TAxisDim2p 及其普通图元兼容标注均未通过校验" if plain_fallback else "TAxisDim2p 未通过校验"
            result["error"] = f"轴线已创建，但以下方向的{method}：" + ", ".join(map(str, failed)) + "。"
        else:
            result["error"] = "轴线已创建，但存在跳过未标注的方向；请用 annotate_single_axis 补标。"
    return result
