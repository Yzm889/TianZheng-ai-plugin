"""layers.py —— 图层管理：列出 / 批量建层改样式 / 把实体归层。

为什么需要它（2026-12-03 实测背景）：
    天正命令画墙/门窗时会把构件自动落到天正自己的标准层（WALL / WINDOW / DOTE /
    DIM_* …），那套层就是规范做法，不需要事后改。但有两件事天正命令不管：
      1) 公司自定义图层标准（层名/颜色/线型/线宽）需要在**画之前**就铺好；
      2) 我们自己画的原生实体（说明文字、引线、图框外附注）要能指定层。
    之前插件没有图层工具，等于这两件事只能手点，所以补上。

pywin32 的大小写陷阱（实测，写错必踩）：
    读层名用 `Name`；读颜色**必须小写 `color`**（大写 `Color` 会 AttributeError）；
    线型/线宽用大写 `Linetype` / `Lineweight`。四种大小写组合里只有这组能用。
    线宽单位是 AutoCAD 枚举（0.35mm = 35），不是毫米浮点数。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Iterable, Sequence

from .acad_conn import (
    AcadError,
    _active_document,
    _com,
    call_with_retry,
)
from .inspect_deep import _entity_by_handle

# 属性名候选（按实测可用性排序，第一个为准）
ATTRS: dict[str, tuple[str, ...]] = {
    "name": ("Name",),
    "color": ("color", "Color"),          # 实测只有小写可用
    "linetype": ("Linetype",),            # 实测只有大写可用
    "lineweight": ("Lineweight",),
    "on": ("LayerOn",),
    "freeze": ("Freeze",),
    "lock": ("Lock",),
    "plottable": ("Plottable",),
    "description": ("Description",),
}

# AutoCAD 允许的线宽枚举（单位 1/100 mm）；-3 默认、-2 ByLayer、-1 ByBlock
VALID_LINEWEIGHTS = frozenset(
    [-3, -2, -1, 0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80,
     90, 100, 106, 120, 140, 158, 200, 211]
)

COLOR_NAMES = {
    "red": 1, "yellow": 2, "green": 3, "cyan": 4, "blue": 5, "magenta": 6,
    "white": 7, "black": 7, "gray": 8, "grey": 8,
    "红": 1, "黄": 2, "绿": 3, "青": 4, "蓝": 5, "洋红": 6, "白": 7, "黑": 7, "灰": 8,
}

# 线型文件：天正的 DOTE 等自定义线型在 <安装目录>\SYS\ACAD.LIN 里。
LIN_FILE_ENV = "T20_LIN_FILE"


def _linetype_files() -> list[str]:
    """线型文件候选（按优先级）：环境变量 → 天正安装目录 → AutoCAD 默认。"""
    cands: list[str] = []
    env = os.environ.get(LIN_FILE_ENV)
    if env:
        cands.append(env)
    try:
        for base in Path(r"C:\Tangent").glob("TArch*"):
            p = base / "SYS" / "ACAD.LIN"
            if p.exists():
                cands.append(str(p))
    except Exception:  # noqa: BLE001
        pass
    cands.extend(["ACAD.LIN", "acadiso.lin"])
    out: list[str] = []
    for c in cands:
        if c and c not in out:
            out.append(c)
    return out


def _try_load_linetypes(doc: Any, missing: Iterable[str]) -> dict[str, Any]:
    """尝试把缺失线型从候选文件加载进来。返回 loaded / failed。"""
    loaded: list[str] = []
    failed: list[dict[str, Any]] = []
    files = _linetype_files()
    for name in sorted(set(missing)):
        ok = False
        errors: list[str] = []
        for f in files:
            try:
                doc.Linetypes.Load(name, f)
                ok = True
                break
            except Exception as exc:  # noqa: BLE001
                errors.append("%s: %s" % (f, str(exc)[:60]))
        if ok:
            loaded.append(name)
        else:
            failed.append({"linetype": name, "tried": files, "errors": errors[:3]})
    return {"loaded": loaded, "failed": failed}


# --------------------------------------------------------------------------- #
# 属性读写（容错大小写）
# --------------------------------------------------------------------------- #
def _get(layer: Any, key: str) -> Any:
    for attr in ATTRS[key]:
        try:
            return getattr(layer, attr)
        except Exception:  # noqa: BLE001
            continue
    return None


def _set(layer: Any, key: str, value: Any) -> None:
    last: Exception | None = None
    for attr in ATTRS[key]:
        try:
            setattr(layer, attr, value)
            return
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise AcadError("无法设置图层 %s：%s" % (key, last))


# --------------------------------------------------------------------------- #
# 参数归一化
# --------------------------------------------------------------------------- #
def parse_color(value: Any) -> int:
    """ACI 颜色：接受 1-255 整数或颜色名（red/红/…）。"""
    if isinstance(value, bool):
        raise AcadError("颜色不能是布尔值")
    if isinstance(value, (int, float)):
        n = int(value)
        if 0 <= n <= 256:
            return n
        raise AcadError("ACI 颜色必须在 0-256（收到 %s）" % value)
    text = str(value).strip().lower()
    if text in COLOR_NAMES:
        return COLOR_NAMES[text]
    try:
        n = int(text)
        if 0 <= n <= 256:
            return n
    except ValueError:
        pass
    raise AcadError(
        "无法识别的颜色 %r（可用 ACI 数字或 %s）"
        % (value, "/".join(sorted(set(COLOR_NAMES))))
    )


def parse_lineweight(value: Any) -> int:
    """线宽：接受毫米浮点（0.35）或 AutoCAD 枚举（35）。"""
    if isinstance(value, bool):
        raise AcadError("线宽不能是布尔值")
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise AcadError("线宽必须是数字（收到 %r）" % (value,)) from None
    if n < 0:
        n = int(n)                      # -1/-2/-3 是特殊值，原样用
    elif n <= 2.11:                     # 按毫米理解
        n = int(round(n * 100))
    else:
        n = int(round(n))
    if n not in VALID_LINEWEIGHTS:
        raise AcadError(
            "非法线宽 %s（毫米 %.2f 不是标准值）" % (n, n / 100.0)
        )
    return n


def _normalize_spec(spec: Any) -> list[dict[str, Any]]:
    """把 {name: style} 或 [{name:..., color:...}] 统一成列表。"""
    items: list[dict[str, Any]] = []
    if isinstance(spec, dict):
        for name, style in spec.items():
            entry: dict[str, Any] = {"name": str(name)}
            if isinstance(style, dict):
                entry.update(style)
            elif style is not None:
                entry["color"] = style
            items.append(entry)
    elif isinstance(spec, (list, tuple)):
        for raw in spec:
            if not isinstance(raw, dict) or not raw.get("name"):
                raise AcadError("图层项必须是含 name 的对象：%r" % (raw,))
            items.append(dict(raw))
    else:
        raise AcadError("图层规格必须是对象或数组")
    seen: set[str] = set()
    for it in items:
        key = it["name"].strip().lower()
        if key in seen:
            raise AcadError("图层名重复：%s" % it["name"])
        seen.add(key)
        if not it["name"].strip():
            raise AcadError("图层名不能为空")
    return items


# --------------------------------------------------------------------------- #
# 只读：列出图层
# --------------------------------------------------------------------------- #
def list_layers(timeout: float = 120.0) -> dict[str, Any]:
    """列出全部图层及其颜色/线型/线宽/开关/冻结/锁定/打印。"""
    return _com(_list_impl, timeout=timeout)


def _list_impl() -> dict[str, Any]:
    doc = _active_document()
    out: list[dict[str, Any]] = []
    for i in range(int(doc.Layers.Count)):
        L = doc.Layers.Item(i)
        out.append({
            "name": str(_get(L, "name") or ""),
            "color": _get(L, "color"),
            "linetype": str(_get(L, "linetype") or ""),
            "lineweight": _get(L, "lineweight"),
            "lineweight_mm": (round(float(_get(L, "lineweight")) / 100.0, 2)
                              if isinstance(_get(L, "lineweight"), (int, float))
                              and int(_get(L, "lineweight")) > 0 else None),
            "on": bool(_get(L, "on")),
            "frozen": bool(_get(L, "freeze")),
            "locked": bool(_get(L, "lock")),
            "plottable": bool(_get(L, "plottable")),
        })
    names = [x["name"] for x in out]
    return {"ok": True, "count": len(out), "layers": out,
            "available_linetypes": _linetype_names(doc),
            "names": names}


def _linetype_names(doc: Any) -> list[str]:
    try:
        return [str(doc.Linetypes.Item(i).Name)
                for i in range(int(doc.Linetypes.Count))]
    except Exception:  # noqa: BLE001
        return []


# --------------------------------------------------------------------------- #
# 写：批量建层 / 修正样式
# --------------------------------------------------------------------------- #
def ensure_layers(spec: Any, fix_style: bool = True,
                  timeout: float = 180.0) -> dict[str, Any]:
    """按规格建层；已存在的按 fix_style 校正颜色/线型/线宽。

    spec 形如：
        {"A-WALL": {"color": 7, "linetype": "Continuous", "lineweight": 0.35},
         "A-DOOR": {"color": 4}}
    或 [{"name": "A-WALL", "color": "白", "lineweight": 35}, ...]
    只写名字的项按"缺了就建、有就不动"处理。
    """
    items = _normalize_spec(spec)
    return _com(_ensure_impl, items, bool(fix_style), timeout=timeout)


def _ensure_impl(items: list[dict[str, Any]], fix_style: bool) -> dict[str, Any]:
    doc = _active_document()
    available_lt = set(_linetype_names(doc))

    # 先用现有线型；缺的尝试从线型文件自动加载（天正 DOTE 在 SYS\ACAD.LIN）
    needed_lt = {str(it["linetype"]).strip()
                 for it in items if "linetype" in it}
    missing_lt = needed_lt - available_lt
    lt_result: dict[str, Any] = {"loaded": [], "failed": []}
    if missing_lt:
        lt_result = _try_load_linetypes(doc, missing_lt)
        if lt_result["loaded"]:
            available_lt = set(_linetype_names(doc))

    # 先全量校验，再动图（建层不算破坏，但参数错就别建一半）
    plan: list[tuple[dict[str, Any], dict[str, Any], bool]] = []
    errors: list[str] = []
    for it in items:
        name = it["name"].strip()
        style: dict[str, Any] = {}
        if "color" in it:
            try:
                style["color"] = parse_color(it["color"])
            except AcadError as exc:
                errors.append("%s: %s" % (name, exc))
                continue
        if "linetype" in it:
            lt = str(it["linetype"]).strip()
            if lt not in available_lt:
                errors.append("%s: 线型 %r 不可用，可选 %s"
                              % (name, lt, "/".join(sorted(available_lt))))
                continue
            style["linetype"] = lt
        if "lineweight" in it:
            try:
                style["lineweight"] = parse_lineweight(it["lineweight"])
            except AcadError as exc:
                errors.append("%s: %s" % (name, exc))
                continue
        for flag in ("on", "freeze", "lock", "plottable"):
            if flag in it:
                style[flag] = bool(it[flag])
        if "description" in it:
            style["description"] = str(it["description"])
        exists = False
        try:
            doc.Layers.Item(name)
            exists = True
        except Exception:  # noqa: BLE001
            exists = False
        plan.append((it, style, exists))

    if errors:
        return {"ok": False, "error": "图层规格校验失败", "errors": errors,
                "created": [], "updated": [], "unchanged": [],
                "linetypes_loaded": lt_result.get("loaded", []),
                "linetypes_failed": lt_result.get("failed", [])}

    created: list[str] = []
    updated: list[dict[str, Any]] = []
    unchanged: list[str] = []
    runtime_errors: list[str] = []

    for it, style, exists in plan:
        name = it["name"].strip()
        try:
            if not exists:
                layer = doc.Layers.Add(name)
                for key, value in style.items():
                    _set(layer, key, value)
                created.append(name)
                continue
            if not fix_style or not style:
                unchanged.append(name)
                continue
            layer = doc.Layers.Item(name)
            changed: dict[str, Any] = {}
            for key, value in style.items():
                current = _get(layer, key)
                if key == "color":
                    if current is not None and int(current) == int(value):
                        continue
                elif key in ("on", "freeze", "lock", "plottable"):
                    if current is not None and bool(current) == bool(value):
                        continue
                elif str(current) == str(value):
                    continue
                _set(layer, key, value)
                changed[key] = value
            if changed:
                updated.append({"name": name, "changed": changed})
            else:
                unchanged.append(name)
        except Exception as exc:  # noqa: BLE001
            runtime_errors.append("%s: %s: %s" % (name, type(exc).__name__, exc))

    # 回读校验：建/改的层必须真的带上目标样式
    verify: list[str] = []
    for it, style, _exists in plan:
        name = it["name"].strip()
        try:
            L = doc.Layers.Item(name)
        except Exception:  # noqa: BLE001
            verify.append("%s: 建层后找不到" % name)
            continue
        if "color" in style and int(_get(L, "color") or 0) != int(style["color"]):
            verify.append("%s: color 回读 %s != %s"
                          % (name, _get(L, "color"), style["color"]))
        if "lineweight" in style and int(_get(L, "lineweight") or -99) != int(style["lineweight"]):
            verify.append("%s: lineweight 回读 %s != %s"
                          % (name, _get(L, "lineweight"), style["lineweight"]))
        if "linetype" in style and str(_get(L, "linetype")) != str(style["linetype"]):
            verify.append("%s: linetype 回读 %s != %s"
                          % (name, _get(L, "linetype"), style["linetype"]))

    return {"ok": not runtime_errors and not verify,
            "created": created, "updated": updated, "unchanged": unchanged,
            "errors": runtime_errors, "verify_failures": verify,
            "linetypes_loaded": lt_result.get("loaded", []),
            "linetypes_failed": lt_result.get("failed", [])}


# --------------------------------------------------------------------------- #
# 写：把实体归层
# --------------------------------------------------------------------------- #
def set_entity_layer(handles: Sequence[str], layer: str,
                     auto_create: bool = False,
                     timeout: float = 180.0) -> dict[str, Any]:
    """把给定句柄的实体移到 `layer`。

    警告：天正构件（TDbWall / TDbOpening …）不要随便移层——天正的图层管理器、
    显示控制与统计依赖它们的标准层。本工具主要给原生实体用。
    """
    name = str(layer or "").strip()
    if not name:
        raise AcadError("layer 不能为空")
    hs = [str(h).strip() for h in handles if str(h).strip()]
    if not hs:
        raise AcadError("handles 不能为空")
    return _com(_assign_impl, hs, name, bool(auto_create), timeout=timeout)


def _assign_impl(handles: list[str], layer: str, auto_create: bool) -> dict[str, Any]:
    doc = _active_document()
    exists = True
    try:
        doc.Layers.Item(layer)
    except Exception:  # noqa: BLE001
        exists = False
    created_layer = False
    if not exists:
        if not auto_create:
            raise AcadError("图层 %r 不存在（auto_create=False）" % layer)
        doc.Layers.Add(layer)
        created_layer = True

    moved: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    warnings: list[str] = []
    for h in handles:
        ent = _entity_by_handle(doc, h)
        if ent is None:
            failed.append({"handle": h, "error": "ModelSpace 中找不到该句柄"})
            continue
        objname = str(getattr(ent, "ObjectName", "") or "")
        try:
            old = str(getattr(ent, "Layer", "") or "")
            ent.Layer = layer
            back = str(getattr(ent, "Layer", "") or "")
            if back != layer:
                failed.append({"handle": h, "error": "回读层为 %r" % back})
                continue
            moved.append({"handle": h, "object_name": objname,
                          "from": old, "to": back})
            if objname.startswith("T"):
                warnings.append("%s 是天正构件(%s)，移层可能影响天正联动"
                                % (h, objname))
        except Exception as exc:  # noqa: BLE001
            failed.append({"handle": h, "error": "%s: %s" % (type(exc).__name__, exc)})

    return {"ok": not failed, "layer": layer, "layer_created": created_layer,
            "moved": moved, "failed": failed,
            "warnings": warnings[:20],
            "warning_count": len(warnings)}
