"""inspect_deep.py —— 深度检查实体（借鉴 CodexAutoCadMcpBridge 的 inspect_entity）。

参考实现是 AutoCAD 进程内的 .NET DLL，能直接读原生 RX 类、extents、XData、
扩展字典、持久化反应器和托管属性。我们是纯 COM，能拿到其中大部分；拿不到的
必须如实列进 `unavailable`，不许假装读到了。

为什么值得做：
    现有 `list_tianzheng_entities` 只回 object_name / layer / bbox，AI 无法判断
    "这个对象是什么类、在哪个块里、有没有扩展数据、能不能改"。深度检查把判断
    依据补齐，也和参考实现的 inspect_entity 对齐。

纯 COM 能拿到的：
    · ObjectName —— 天正对象的 RX 类名（TCH_WALL / TDbOpening / ...）
    · Handle / Layer / Color / Linetype / Lineweight / Visible
    · 包围盒（GetBoundingBox；三维，只作参考，不是平面尺寸）
    · XData —— 按候选 app 名逐个尝试（实测天正多为 [null, null]，见 opening_library）
    · 扩展字典 —— HasExtensionDictionary + 字典 Count（键名 COM 拿不全）
    · 块参照 —— Name / EffectiveName / 块内实体数

拿不到的（如实报告）：
    · 托管属性、持久化反应器清单、天正原生参数值（宽度/高度等）
"""
from __future__ import annotations

from typing import Any, Iterable, Sequence

from .acad_conn import (
    AcadError,
    _active_document,
    _com,
    call_with_retry,
)

# GetXData 的候选 app 名。天正不同版本/不同对象用不同名，逐个试比猜一个稳。
DEFAULT_XDATA_APPS: tuple[str, ...] = (
    "TCH", "TCHDATA", "TDb", "TDbWall", "TDbOpening", "TDBC",
    "TIANZHENG", "TZ", "SOUTH", "AutoCAD",
)

UNAVAILABLE_OVER_COM = (
    "managed_properties",
    "persistent_reactor_list",
    "tianzheng_native_parameters",  # 宽度/高度等内部参数，COM 读不到
)


def _entity_by_handle(doc: Any, handle: str) -> Any | None:
    """在 ModelSpace 里按句柄找实体；找不到返回 None。"""
    try:
        total = int(doc.ModelSpace.Count)
    except Exception:  # noqa: BLE001
        return None
    want = str(handle).strip().upper()
    for i in range(total):
        try:
            ent = call_with_retry(lambda idx=i: doc.ModelSpace.Item(idx),
                                  attempts=4, delay=0.2)
        except Exception:  # noqa: BLE001
            continue
        try:
            if str(getattr(ent, "Handle", "")).strip().upper() == want:
                return ent
        except Exception:  # noqa: BLE001
            continue
    return None


def _bbox(entity: Any) -> dict[str, Any] | None:
    try:
        min_pt, max_pt = entity.GetBoundingBox()
    except Exception:  # noqa: BLE001
        return None
    try:
        lo = [round(float(v), 4) for v in min_pt]
        hi = [round(float(v), 4) for v in max_pt]
    except Exception:  # noqa: BLE001
        return None
    return {"min": lo, "max": hi}


def _scalar(entity: Any, name: str) -> Any:
    try:
        value = getattr(entity, name)
    except Exception:  # noqa: BLE001
        return None
    if isinstance(value, (int, float, str, bool)):
        return value
    return None


def _object_name(entity: Any) -> str | None:
    try:
        return str(entity.ObjectName)
    except Exception:  # noqa: BLE001
        return None


def _probe_xdata(entity: Any, apps: Iterable[str]) -> list[dict[str, Any]]:
    """逐个 app 名尝试 GetXData；如实记录成功/失败，不推断。"""
    out: list[dict[str, Any]] = []
    for app in apps:
        rec: dict[str, Any] = {"app": app}
        try:
            result = entity.GetXData(str(app))
        except Exception as exc:  # noqa: BLE001
            rec.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"[:160]})
            out.append(rec)
            continue
        if result is None:
            rec.update({"ok": False, "detail": "None (no XData for this app)"})
            out.append(rec)
            continue
        try:
            app_name, values = result[0], result[1]
        except Exception:  # noqa: BLE001
            rec.update({"ok": False, "detail": f"unexpected shape: {result!r}"[:160]})
            out.append(rec)
            continue
        # 实测：没有扩展数据时返回 [None, None]，这不算读到。
        if app_name is None and values is None:
            rec.update({"ok": False, "detail": "[null, null] (measured: Tianzheng stores nothing here)"})
        else:
            rec.update({"ok": True, "app_name": str(app_name),
                        "value_count": len(values) if hasattr(values, "__len__") else None})
        out.append(rec)
    return out


def _extension_dictionary(entity: Any) -> dict[str, Any]:
    info: dict[str, Any] = {"has": None, "count": None, "keys": None}
    try:
        info["has"] = bool(entity.HasExtensionDictionary)
    except Exception:  # noqa: BLE001
        return info
    if not info["has"]:
        return info
    try:
        d = entity.GetExtensionDictionary()
        info["count"] = int(d.Count)
    except Exception as exc:  # noqa: BLE001
        info["error"] = f"{type(exc).__name__}: {exc}"[:160]
        return info
    # AcDbDictionary 的 COM 接口按字符串键取值，没有稳定索引枚举；
    # 不猜键名，直接说明拿不到键列表。
    info["keys"] = None
    info["keys_note"] = "COM dictionary has no stable index enumeration; key list unavailable"
    return info


def _block_info(doc: Any, entity: Any) -> dict[str, Any]:
    """块参照的块名与块内实体数；不是块参照就返回空。"""
    info: dict[str, Any] = {"is_block_reference": False}
    name = None
    for attr in ("EffectiveName", "Name"):
        try:
            name = str(getattr(entity, attr))
            break
        except Exception:  # noqa: BLE001
            continue
    if not name:
        return info
    info["is_block_reference"] = True
    info["block_name"] = name
    try:
        block = doc.Blocks.Item(name)
        info["block_entity_count"] = int(block.Count)
    except Exception as exc:  # noqa: BLE001
        info["block_entity_count"] = None
        info["block_error"] = f"{type(exc).__name__}: {exc}"[:160]
    return info


def inspect_entity(handle: str, xdata_apps: Sequence[str] | None = None,
                   timeout: float = 60.0) -> dict[str, Any]:
    """深度检查一个实体：原生类、图层、包围盒、XData、扩展字典、块信息。"""
    return _com(_inspect_impl, str(handle), tuple(xdata_apps or ()), timeout=timeout)


def _inspect_impl(handle: str, xdata_apps: tuple[str, ...]) -> dict[str, Any]:
    doc = _active_document()
    ent = _entity_by_handle(doc, handle)
    if ent is None:
        raise AcadError(
            f"handle {handle} not found in ModelSpace of the active drawing"
        )

    apps = xdata_apps or DEFAULT_XDATA_APPS
    bbox = _bbox(ent)
    payload: dict[str, Any] = {
        "ok": True,
        "handle": str(getattr(ent, "Handle", "")),
        "object_name": _object_name(ent),
        "native_class": _object_name(ent),
        "layer": _scalar(ent, "Layer"),
        "color": _scalar(ent, "Color"),
        "linetype": _scalar(ent, "Linetype"),
        "lineweight": _scalar(ent, "Lineweight"),
        "visible": _scalar(ent, "Visible"),
        "bbox": bbox,
        "xdata": _probe_xdata(ent, apps),
        "extension_dictionary": _extension_dictionary(ent),
        "unavailable": list(UNAVAILABLE_OVER_COM),
    }
    if bbox:
        payload["bbox_size"] = [
            round(bbox["max"][0] - bbox["min"][0], 4),
            round(bbox["max"][1] - bbox["min"][1], 4),
        ]
    payload.update(_block_info(doc, ent))

    # 有 XData 的 app 名单，方便调用方知道哪个 app 真的存了东西。
    payload["xdata_hits"] = [r["app"] for r in payload["xdata"] if r.get("ok")]
    return payload


def list_block_entities(handle: str | None = None, block_name: str | None = None,
                        limit: int = 200, timeout: float = 120.0) -> dict[str, Any]:
    """列出块定义内的实体（含嵌套天正对象的句柄）。

    两种入口：给块参照 `handle`（自动解析块名），或直接给 `block_name`。
    参考实现对应 autocad_list_block_entities。
    """
    return _com(_list_block_impl, handle, block_name, int(limit), timeout=timeout)


def _list_block_impl(handle: str | None, block_name: str | None,
                     limit: int) -> dict[str, Any]:
    doc = _active_document()
    name = block_name
    resolved_from = "block_name" if block_name else None
    if not name:
        if not handle:
            raise AcadError("either handle (block reference) or block_name is required")
        ref = _entity_by_handle(doc, handle)
        if ref is None:
            raise AcadError(f"handle {handle} not found in ModelSpace")
        for attr in ("EffectiveName", "Name"):
            try:
                name = str(getattr(ref, attr))
                break
            except Exception:  # noqa: BLE001
                continue
        if not name:
            raise AcadError(f"handle {handle} is not a block reference (no Name)")
        resolved_from = "handle"

    try:
        block = doc.Blocks.Item(name)
    except Exception as exc:  # noqa: BLE001
        raise AcadError(f"block '{name}' not found: {type(exc).__name__}: {exc}") from None

    try:
        total = int(block.Count)
    except Exception:  # noqa: BLE001
        total = 0

    items: list[dict[str, Any]] = []
    for i in range(min(total, limit)):
        try:
            ent = block.Item(i)
        except Exception:  # noqa: BLE001
            continue
        rec: dict[str, Any] = {
            "index": i,
            "handle": str(getattr(ent, "Handle", "")),
            "object_name": _object_name(ent),
            "layer": _scalar(ent, "Layer"),
        }
        bbox = _bbox(ent)
        if bbox:
            rec["bbox"] = bbox
        # 块中块：报出嵌套块名，便于继续下钻。
        nested = None
        for attr in ("EffectiveName", "Name"):
            try:
                nested = str(getattr(ent, attr))
                break
            except Exception:  # noqa: BLE001
                continue
        if nested:
            rec["block_name"] = nested
        items.append(rec)

    return {
        "ok": True,
        "block_name": name,
        "resolved_from": resolved_from,
        "block_entity_count": total,
        "returned": len(items),
        "truncated": total > limit,
        "entities": items,
    }


def native_class_histogram(include_paper_space: bool = False,
                           timeout: float = 180.0) -> dict[str, Any]:
    """按 ObjectName（原生 RX 类）统计实体数量，用来发现天正类名。"""
    return _com(_histogram_impl, bool(include_paper_space), timeout=timeout)


def _histogram_impl(include_paper_space: bool) -> dict[str, Any]:
    doc = _active_document()

    def count_space(space: Any, label: str) -> dict[str, int]:
        try:
            total = int(space.Count)
        except Exception:  # noqa: BLE001
            return {}
        seen: dict[str, int] = {}
        for i in range(total):
            try:
                ent = call_with_retry(lambda idx=i: space.Item(idx),
                                      attempts=4, delay=0.2)
            except Exception:  # noqa: BLE001
                continue
            name = _object_name(ent) or "<unknown>"
            seen[name] = seen.get(name, 0) + 1
        return seen

    model = count_space(doc.ModelSpace, "model")
    out: dict[str, Any] = {
        "ok": True,
        "model_space": model,
        "model_total": sum(model.values()),
        "class_count": len(model),
    }
    if include_paper_space:
        paper = count_space(doc.PaperSpace, "paper")
        out["paper_space"] = paper
        out["paper_total"] = sum(paper.values())
    return out
