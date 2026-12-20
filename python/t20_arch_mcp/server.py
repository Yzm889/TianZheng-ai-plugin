"""server.py - MCP entry point for the T20-Arch V10.0 bridge.

Runs as a stdio MCP server. Tools are intentionally few and shallow: the
generic `run_tianzheng_command` covers any Tianzheng command, and the remaining
tools only read state or draw native AutoCAD entities.
"""
from __future__ import annotations

import json
import os
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import (acad_conn, env_check, gui_axis, gui_select, handoff, native_tools,
               inspect_deep, layers, measure, nl_dispatch, opening_library,
               plot_export, scene_build, template_clone, tianzheng_query,
               tianzheng_runner)
from .tianzheng_query import KNOWN_TCH_TYPES

SERVER_NAME = "t20_arch"

# 通用 run_command 直接跑这些选类命令时仍可能停在“选择对象”；已接入的专用工具
# （车位编号、单轴标注、自定义轴网）走各自的无鼠标路径，不靠这张名单判断可行性。
GUI_SELECT_COMMANDS = (
    "TDIMRAD", "TDIMDIA", "TCOUNTAREA", "THATCHAREA", "TTEXTADDFRAME",
    "TPARKINGNUMBER", "TSORTSPACE", "TPARTWALL", "TSINGLEAXISDIM",
)

# 给使用本插件的 AI（DeepSeek 等纯文本/终端宿主）的固定提示语：
# 初次使用、或者遇到选择类命令点不动时，照这句回复用户即可（短，一句）。
GUI_HINT_ZH = (
    "提示：用通用 run_command 跑半径/直径标注、面积统计、填充面积、文字加框、房间排序、"
    "墙体分段等选择类命令时，可能仍会停在“选择对象”，此时需要图形界面点选。"
    "车位编号、单轴标注、自定义轴网已有专用无鼠标工具，优先用它们；兼容性按天正版本和实例探测。"
    "如果想让更多选择类命令更顺手，可由具备桌面 GUI 控制能力的宿主接管点选。"
)

# 用户追问“那我到底该怎么做”时给的分步说明（可直接照抄转述）。
GUI_STEPS_ZH = (
    "具体操作分三步，不用重画：\n"
    "1. 先在当前环境里把能做的做完：轴网、墙体、房间、门窗、图框、表格、导出、查询"
    "这些都不需要鼠标，直接用就行。\n"
    "2. 做到通用 run_command 仍停在选择的命令（半径/直径标注、面积统计、填充面积、文字加框、"
    "房间排序、墙体分段等；车位编号/单轴标注/自定义轴网优先用专用工具）之前，先把这张图存盘（save_drawing），"
    "然后停手。\n"
    "3. 打开豆包 PC 客户端（或任何能自己截屏、点鼠标的 AI 工具），把这张 dwg 的完整"
    "路径发给它，说“接着把剩下的标注/统计补上”。它在同一个 CAD 里点完，你把结果"
    "拿回来继续做后面的命令行部分。\n"
    "注意：同一张图不要让两个 AI 同时操作，会互相抢 CAD 的焦点和命令行。"
)

INSTRUCTIONS = """
Bridge to a running AutoCAD instance with T20-Arch (Tianzheng Architecture) loaded.

PREFERRED ENTRY POINT for Chinese natural-language requests:
  * Call natural_language(text) first. It deterministically maps the sentence to
    a catalogued command, normalises coordinates/units, validates required
    parameters and returns structured Chinese errors instead of guessing.
  * Use preview_natural_language(text) to dry-run the mapping when unsure.
  * Use list_capabilities() to see all supported intents and example sentences.
  * Only fall back to the low-level run_tianzheng_command when a command is not
    in the catalogue, and pass verify_type explicitly whenever possible.

Key facts for callers:
  * Tianzheng objects (TCH_WALL, TCH_OPENING, TCH_CORNER_WINDOW, ...) are ARX custom
    objects. They cannot be created through COM or entmake. You must issue a real
    Tianzheng command with run_tianzheng_command.
  * Command aliases come from SYS\\acad.pgp. Verified on this install:
        HZQT  -> TGWall          (draw wall)
        HZZW  -> TRectAxis       (draw rectangular axis grid)
        ZWBZ  -> TMultAxisDim    (axis annotation)
        TCGL  -> TLayerManager   (layer manager)
    The underlying English command names (TGWall, TRectAxis, ...) also work.
  * SendCommand returns nothing. Success is judged ONLY by the entity count
    increasing. run_tianzheng_command does that comparison for you.
  * Call create_test_drawing before issuing commands so you never modify the
    user's open drawings.

GUI tier (optional):
  * A handful of Tianzheng commands first ask "select objects" and cannot be
    finished over COM -- the pointer has to really click. Those tools are only
    registered when the host has desktop control and sets T20_HOST_GUI=1.
  * If they are missing, call capability_report: it tells the user, in Chinese,
    that driving this plugin from an AI tool with GUI/desktop control (for
    example the Doubao desktop app) is more comfortable and unlocks those
    commands. Never pretend the pointer work can be done without a GUI.
  * capability_report returns `user_hint_zh` -- a ready-to-say sentence. Reply
    with it (verbatim or lightly adapted) on the FIRST session, and again the
    first time a select-type command does not move. Do not nag every turn.
  * If the user asks "then how do I actually do it?", hand them `user_steps_zh`
    verbatim: do the COM-friendly part here, save the drawing, then hand the
    dwg to a GUI-capable AI tool (Doubao PC client) to finish the click work,
    and never let both operate the same drawing at the same time.
  * Before you stop on a drawing that still needs click-only commands, call
    handoff_to_gui_host(pending=[{"kind": ...}]) and pass the returned
    handoff_text to the user. It is read-only and works without T20_HOST_GUI.
    It fills in the target handles, a pick point that really hits each object,
    and the points each command will ask for, so the next host does not have to
    guess. For a plain-text workflow this is the correct way to finish a drawing.
""".strip()

mcp = MCPServer(name=SERVER_NAME, instructions=INSTRUCTIONS)


def _dump(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


# --------------------------------------------------------------------------- #
# Connection / document
# --------------------------------------------------------------------------- #
@mcp.tool(
    name="get_active_document",
    description=(
        "Report the AutoCAD application version and the active document path/name over COM. "
        "Use this first to confirm the bridge is attached to a running AutoCAD with Tianzheng."
    ),
)
def get_active_document() -> str:
    try:
        info = acad_conn.get_active_document_info()
        # _describe_active fills fields with None instead of raising when a COM
        # read fails. Report ok=false in that case: "ok: true" with no version
        # used to look like a healthy bridge to callers.
        version = (info.get("application") or {}).get("Version")
        ok = bool(version) and info.get("document_count") is not None
        payload = {"ok": ok, **info}
        if not ok:
            payload["error"] = (
                "Connected object did not expose Version/Documents - the COM bridge "
                "may be attached to a stale or wrong-typed AutoCAD object."
            )
        return _dump(payload)
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


@mcp.tool(
    name="create_test_drawing",
    description=(
        "Create a NEW drawing that this server owns, and optionally save it to a path, so "
        "Tianzheng commands never touch the user's real drawings. "
        "Both arguments are optional: with no template_path the Tianzheng template matching "
        "the running AutoCAD version is found automatically, and with no save_path the "
        "drawing stays in memory."
    ),
)
def create_test_drawing(template_path: str | None = None, save_path: str | None = None) -> str:
    try:
        auto_template = None
        if not template_path:
            running_product = None
            try:
                # Do not require an active drawing here: after closing the last
                # scratch drawing AutoCAD is on the Start tab, but the same
                # Tianzheng instance and its Caption/Version are still readable.
                application = acad_conn.get_application_info()
                version = application.get("Version")
                running_product = application.get("Caption") or application.get("Name")
            except Exception:
                version = None
            auto_template = env_check.template_for_autocad(version, running_product)
        info = acad_conn.create_test_drawing(template_path or auto_template, save_path)
        return _dump(
            {
                "ok": True,
                "created": info,
                "template_used": template_path or auto_template,
            }
        )
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


@mcp.tool(
    name="diagnose_environment",
    description=(
        "Report the Tianzheng installation: install roots, per-AutoCAD-version SYS folders, "
        "and whether the critical data files (DataStore.dbf, tchdata.dbf) are writable. "
        "A read-only DataStore.dbf makes Tianzheng abort commands such as HZQT with a modal "
        "dialog, which looks like silent failure - run this first when commands do nothing. "
        "This tool only reports; it never modifies your Tianzheng installation."
    ),
)
def diagnose_environment(tianzheng_root: str | None = None) -> str:
    try:
        report = env_check.diagnose(tianzheng_root)
        running_product = None
        try:
            application = acad_conn.get_application_info()
            version = application.get("Version")
            running_product = application.get("Caption") or application.get("Name")
        except Exception:
            version = None
        report["autocad_com_version"] = version
        report["auto_template"] = env_check.template_for_autocad(version, running_product)
        return _dump({"ok": True, **report})
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="close_test_drawing",
    description="Close the drawing this server created. Refuses to close the user's own drawings.",
)
def close_test_drawing(save: bool = False) -> str:
    try:
        return _dump({"ok": True, **acad_conn.close_owned_document(save)})
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


# --------------------------------------------------------------------------- #
# Tianzheng load state
# --------------------------------------------------------------------------- #
@mcp.tool(
    name="check_tianzheng_loaded",
    description=(
        "Confirm the Tianzheng ARX modules (especially tch_kernal.arx) are loaded in the "
        "running AutoCAD. Without them every TCH_* command answers 'unknown command'. "
        "Do not skip this: a bare acad.exe has no Tianzheng commands."
    ),
)
def check_tianzheng_loaded() -> str:
    try:
        report = acad_conn.check_tianzheng_loaded()
        return _dump({"ok": bool(report.get("tianzheng_loaded")), **report})
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


# --------------------------------------------------------------------------- #
# Natural language entry point (preferred for Chinese instructions)
# --------------------------------------------------------------------------- #
@mcp.tool(
    name="natural_language",
    description=(
        "Execute a Chinese natural-language instruction end to end: parse intent, "
        "normalise points/units, validate parameters, dispatch to the CAD backend, "
        "and report success or an actionable Chinese error. "
        "Examples: '从 0,0 到 7000,0 画一堵墙', '统计墙的数量', "
        "'在 100,100 画半径 500 的圆', '保存图纸为 C:\\temp\\a.dwg'. "
        "Set dry_run=true to only preview the mapping. The response always contains "
        "a 'parse' block (what was understood) and, when executed, an 'execution' block."
    ),
)
def natural_language(text: str, dry_run: bool = False, auto_create_drawing: bool = True) -> str:
    try:
        return _dump(nl_dispatch.execute(text, dry_run=dry_run, auto_create_drawing=auto_create_drawing))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


@mcp.tool(
    name="preview_natural_language",
    description=(
        "Dry-run a Chinese instruction: show the recognised intent, CAD command, "
        "exact command-line inputs, verify_type and any warnings without touching AutoCAD."
    ),
)
def preview_natural_language(text: str) -> str:
    try:
        return _dump(nl_dispatch.execute(text, dry_run=True))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


@mcp.tool(
    name="list_capabilities",
    description="List every supported natural-language intent, its aliases, example sentence and stability note.",
)
def list_capabilities() -> str:
    try:
        return _dump(nl_dispatch.list_capabilities())
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


# --------------------------------------------------------------------------- #
# Core: run a Tianzheng command
# --------------------------------------------------------------------------- #
@mcp.tool(
    name="run_tianzheng_command",
    description=(
        "Send a Tianzheng command (e.g. HZQT, HZZW, TGWall, TRectAxis) followed by an ordered "
        "list of command-line inputs, then verify success by entity-count change. "
        "inputs items are typed at the command line; an empty string means 'press Enter'. "
        "Points are 'x,y' or 'x,y,z' in drawing units. "
        "verify_type is the entity type expected to increase, e.g. TCH_WALL (T20 reports walls "
        "as ObjectName 'TDbWall', and both spellings are accepted). "
        "Success means that type's count actually increased - SendCommand gives no other signal. "
        "mode='async' (default) uses PostCommand and survives Tianzheng UI panels; "
        "mode='sync' uses the blocking SendCommand and is only safe for non-UI commands."
    ),
)
def run_tianzheng_command(
    command: str,
    inputs: list[str] | None = None,
    verify_type: str | None = None,
    timeout_seconds: float = 20.0,
    mode: str = "async",
    auto_dismiss_ui: bool = True,
) -> str:
    try:
        result = tianzheng_runner.run_command(
            command=command,
            inputs=inputs or [],
            verify_type=verify_type,
            timeout=timeout_seconds,
            mode=mode,
            auto_dismiss_ui=auto_dismiss_ui,
        )
        payload = {"ok": True, **result}
        # 选择类命令在纯文本宿主里跑不动：把这句固定提示带回去，让宿主转述给用户。
        if command.strip().upper() in GUI_SELECT_COMMANDS:
            deltas = result.get("type_deltas") or {}
            moved = any(int(v or 0) > 0 for v in deltas.values())
            if not moved or not gui_select.gui_enabled():
                payload.setdefault("user_hint_zh", GUI_HINT_ZH)
                payload.setdefault("user_steps_zh", GUI_STEPS_ZH)
                payload.setdefault(
                    "hint_reason",
                    "通用 run_command 没有完成这条选择类命令；可能需要图形界面点选，或改用已接入的专用工具。"
                )
        return _dump(payload)
    except Exception as exc:  # noqa: BLE001
        payload = {"ok": False, "error": str(exc), "error_type": type(exc).__name__,
                   "command": command}
        if command.strip().upper() in GUI_SELECT_COMMANDS:
            payload["user_hint_zh"] = GUI_HINT_ZH
            payload["user_steps_zh"] = GUI_STEPS_ZH
        return _dump(payload)


@mcp.tool(
    name="probe_command",
    description=(
        "Send a command and report which entity types appeared (full before/after histogram). "
        "Use this when you do not know the exact TCH type name a command produces."
    ),
)
def probe_command(
    command: str,
    inputs: list[str] | None = None,
    timeout_seconds: float = 20.0,
    mode: str = "async",
) -> str:
    try:
        return _dump(
            {"ok": True, **tianzheng_runner.probe_command(command, inputs or [], timeout_seconds, mode)}
        )
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "command": command})


# --------------------------------------------------------------------------- #
# Query
# --------------------------------------------------------------------------- #
@mcp.tool(
    name="get_entity_count",
    description=(
        "Count entities of a type in the active drawing's ModelSpace. "
        "Use before and after run_tianzheng_command as the objective success test. "
        f"Known Tianzheng types: {', '.join(KNOWN_TCH_TYPES)}"
    ),
)
def get_entity_count(entity_type: str) -> str:
    try:
        return _dump({"ok": True, **tianzheng_query.count_entities(entity_type)})
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "entity_type": entity_type})


@mcp.tool(
    name="list_tianzheng_entities",
    description=(
        "List entities of a type (for example TCH_WALL) with handle, layer, endpoints and "
        "bounding box where the object exposes them."
    ),
)
def list_tianzheng_entities(entity_type: str, limit: int = 50) -> str:
    try:
        return _dump({"ok": True, **tianzheng_query.list_entities(entity_type, limit)})
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "entity_type": entity_type})


@mcp.tool(
    name="entity_type_histogram",
    description="Count every entity type present in ModelSpace. Useful to discover TCH_* type names.",
)
def entity_type_histogram() -> str:
    try:
        return _dump({"ok": True, **tianzheng_query.entity_type_histogram()})
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="inspect_entity",
    description=(
        "Deep-inspect ONE entity by handle: native RX class (ObjectName), layer, colour, "
        "linetype, lineweight, visibility, 3D bounding box, XData probe across the usual "
        "Tianzheng app names, extension-dictionary presence, and block name / entity count "
        "when the handle is a block reference. "
        "Use this before editing an unknown object, or to find out which block a Tianzheng "
        "wall/opening lives in. "
        "HONEST LIMITS (also returned in `unavailable`): managed properties, the persistent "
        "reactor LIST and Tianzheng native parameters (width/height) cannot be read over "
        "COM. `xdata_hits` is the authoritative list of app names that actually stored "
        "something - an entry with ok=false means nothing was there, not that the read failed."
    ),
)
def inspect_entity(handle: str, xdata_apps: list[str] | None = None) -> str:
    try:
        apps = tuple(xdata_apps) if xdata_apps else None
        return _dump(inspect_deep.inspect_entity(handle, apps))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc),
                      "error_type": type(exc).__name__, "handle": handle})


@mcp.tool(
    name="list_block_entities",
    description=(
        "List the entities INSIDE a block definition, including nested Tianzheng objects "
        "with their handles and native classes. Give either a block-reference `handle` "
        "(the block name is resolved for you) or `block_name` directly. "
        "Use this when Tianzheng objects are nested in a block and the model-space scan "
        "sees only the block reference. `truncated` tells you whether `limit` cut the list."
    ),
)
def list_block_entities(handle: str | None = None, block_name: str | None = None,
                        limit: int = 200) -> str:
    try:
        return _dump(inspect_deep.list_block_entities(handle, block_name, limit))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc),
                      "error_type": type(exc).__name__})


@mcp.tool(
    name="measure_entity",
    description=(
        "Measure an entity's REAL size by projecting its bounding box onto the host wall "
        "direction: extent along the wall = width, extent across = symbol depth. "
        "COMPLETELY READ-ONLY - it creates, deletes and modifies nothing. "
        "This exists because a Tianzheng opening's width cannot be read over COM: GetXData "
        "returns [null, null], Width is not exposed, and the bounding box is 'width x "
        "symbol depth' (a 1000-wide window measures 1000x975), so bbox alone cannot tell "
        "width from depth. MEASURED on AutoCAD 2022 + T30 (Drawing31): four openings gave "
        "1000/975, 900/877.5, 1800/1755 and 1200/1170 - depth is always 0.975x the width, "
        "and projecting onto the host wall recovers the width exactly, including for a "
        "vertical wall. "
        "The host wall is found automatically (nearest TDbWall); pass `wall_dir` = [dx, dy] "
        "to override. Without a usable direction the answer falls back to the bbox long "
        "edge at low confidence and says so in `notes`. "
        "NOTE: AutoCAD's COM API has NO Explode method (verified: TDbOpening, TDbWall, "
        "AcDbBlockReference and AcDbPolyline all lack it), so this tool does not explode."
    ),
)
def measure_entity(handle: str, wall_dir: list[float] | None = None) -> str:
    try:
        return _dump(measure.measure_entity(handle, wall_dir))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc),
                      "error_type": type(exc).__name__, "handle": handle})


@mcp.tool(
    name="list_layers",
    description=(
        "READ-ONLY: list every layer with its colour (ACI), linetype, lineweight "
        "(both the AutoCAD enum and mm), on/off, frozen, locked and plottable state, "
        "plus the linetypes loaded in this drawing. "
        "Use it before drawing when a project has a custom layer standard, or to check "
        "which layers Tianzheng commands already put their objects on (walls land on "
        "WALL, windows on WINDOW, axes on DOTE - that is the correct Tianzheng standard, "
        "do not move those objects afterwards)."
    ),
)
def list_layers() -> str:
    try:
        return _dump(layers.list_layers())
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


@mcp.tool(
    name="ensure_layers",
    description=(
        "Create missing layers and (optionally) correct existing layer styles, BEFORE "
        "drawing - this is how a custom layer standard gets applied up front instead of "
        "re-assigning layers afterwards. "
        "spec is an object {name: {color, linetype, lineweight}} or an array of "
        "{name, color, ...}. Colour accepts ACI 1-255 or a name (red/黄/cyan...), "
        "lineweight accepts mm (0.35) or the AutoCAD enum (35). Linetype must already be "
        "loadable: missing linetypes are loaded automatically from Tianzheng's "
        "<install>\\SYS\\ACAD.LIN (override with T20_LIN_FILE), so 'DOTE' works on a "
        "fresh drawing; `linetypes_loaded` reports what was pulled in. "
        "Everything is validated first, then applied, then read back; the result reports "
        "created / updated / unchanged / errors / verify_failures separately. "
        "NOTE: this does not rename Tianzheng's own layers - to use a custom naming "
        "standard with Tianzheng objects, change the mapping in Tianzheng's layer manager "
        "(TCGL) before drawing."
    ),
)
def ensure_layers(spec: str, fix_style: bool = True) -> str:
    try:
        return _dump(layers.ensure_layers(json.loads(spec), fix_style=bool(fix_style)))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


@mcp.tool(
    name="set_entity_layer",
    description=(
        "Move the given entity handles onto one layer, with read-back verification. "
        "Use it for NATIVE entities you created (text, leaders, extra annotation). "
        "WARNING: Tianzheng components (TDbWall/TDbOpening/TDbSpace...) should normally "
        "stay on their Tianzheng layers - Tianzheng's layer manager, display control and "
        "statistics depend on those names. The result lists a warning for every Tianzheng "
        "object it moved. auto_create=true will create the target layer if it is missing."
    ),
)
def set_entity_layer(handles: list[str], layer: str, auto_create: bool = False) -> str:
    try:
        return _dump(layers.set_entity_layer(handles, layer, bool(auto_create)))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


# --------------------------------------------------------------------------- #
# Native AutoCAD helpers
# --------------------------------------------------------------------------- #
@mcp.tool(name="draw_line", description="Draw a native AcDbLine via COM (connection/geometry helper).")
def draw_line(start: str, end: str, layer: str | None = None) -> str:
    try:
        return _dump(native_tools.draw_line(start, end, layer))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(name="draw_circle", description="Draw a native AcDbCircle via COM.")
def draw_circle(center: str, radius: float, layer: str | None = None) -> str:
    try:
        return _dump(native_tools.draw_circle(center, radius, layer))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(name="add_text", description="Add a native AcDbText entity via COM.")
def add_text(insertion: str, text: str, height: float = 250.0, layer: str | None = None) -> str:
    try:
        return _dump(native_tools.add_text(insertion, text, height, layer))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(name="save_drawing", description="Save the server-owned active drawing (Save or SaveAs).")
def save_drawing(path: str | None = None) -> str:
    try:
        return _dump(native_tools.save_drawing(path))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(name="zoom_extents", description="Zoom the active view to drawing extents.")
def zoom_extents() -> str:
    try:
        return _dump(native_tools.zoom_extents())
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="inspect_frames",
    description=(
        "READ-ONLY: list every title frame in the active drawing with its title-block "
        "fields (图名/比例/图号), its rectangle and the number of entities inside it. "
        "A real sheet usually holds several frames (one per floor plan); use this to "
        "understand the drawing before modifying anything."
    ),
)
def inspect_frames() -> str:
    try:
        return _dump(tianzheng_runner.inspect_frames())
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="export_dxf",
    description=(
        "Save the active drawing as DXF (any CAD can open it). Uses file SaveAs, so it "
        "works even where PDF plotting is unavailable. Optional path; defaults to the "
        "user's home folder."
    ),
)
def export_dxf(path: str | None = None) -> str:
    try:
        return _dump(native_tools.export_dxf(path))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="run_instructions",
    description=(
        "Run several natural-language instructions in order and report each result. "
        "Each step goes through the same parser and entity-count verification as a "
        "single call. Example: [\"画墙 0,0 8400,0 8400,6300 0,6300 0,0\", "
        "\"搜索房间，标注位置 4200,3000\"]."
    ),
)
def run_instructions(instructions: list[str], stop_on_error: bool = False) -> str:
    try:
        return _dump(nl_dispatch.execute_batch(list(instructions), stop_on_error=stop_on_error))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="scan_templates",
    description=(
        "READ-ONLY: list Tianzheng objects usable as clone templates (walls, openings, "
        "columns, stairs, rooms) with their handles, layers, bounding boxes and sizes. "
        "For openings whose bounding box cannot distinguish width from symbol depth, the "
        "width is now MEASURED automatically by projecting the bbox onto the host wall "
        "direction, and reported as width_hint with width_hint_source="
        "'measured_projection' (live-verified on 4/4 openings: 1000/900/1800/1200). "
        "`opening_width_auto_measured` is how many were resolved that way. "
        "Template cloning lets walls/openings be created without driving the fragile "
        "Tianzheng UI dialogs."
    ),
)
def scan_templates() -> str:
    try:
        return _dump(template_clone.scan_templates())
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="register_opening_template",
    description=(
        "Record the REAL width (mm) of a door/window template that already exists in "
        "the active drawing. MEASURED: Tianzheng exposes no width over COM -- GetXData "
        "returns [null,null], Width/Height attributes are absent, and the bounding box "
        "mixes width with height (a 1000-wide window measures 1000x975), so the width "
        "must be told once by the caller. build_plan then only clones templates whose "
        "recorded width matches the requested width; when none matches it asks the user "
        "to create one at that width instead of silently cloning a wrong-width opening."
    ),
)
def register_opening_template(handle: str, width: float, kind: str = "door",
                              height: float = 0.0) -> str:
    try:
        document = acad_conn.active_document_name()
        result = opening_library.register(
            handle, width, kind,
            height=(height or None),
            document=document,
        )
        result["document"] = document
        return _dump(result)
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="list_opening_templates",
    description=(
        "READ-ONLY: list door/window template widths recorded for the active drawing "
        "(or a given document name). Use it to see which widths build_plan can honour."
    ),
)
def list_opening_templates(document: str = "") -> str:
    try:
        scope = document or acad_conn.active_document_name()
        return _dump({"ok": True, "document": scope,
                      "entries": opening_library.entries(scope),
                      "state_file": opening_library._state_file()})
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="export_pdf",
    description=(
        "Plot the ACTIVE LAYOUT of the active drawing to a PDF file. Uses the "
        "installed 'DWG To PDF.pc3' plotter through Layout.ConfigName + "
        "Plot.PlotToFile -- no plotting UI is involved. MEASURED: PlotToFile returns "
        "BEFORE the file exists (asynchronous background plotting), so this tool "
        "polls until the PDF is really written and reports size + magic bytes; a "
        "0-byte or missing file is reported as an error, never as success. This "
        "changes the layout's plot settings (config/media), which is why it is "
        "safe to run on a scratch drawing and harmless on a real one."
    ),
)
def export_pdf(path: str, config: str = "", media: str = "",
               plot_type: str = "extents", overwrite: bool = True,
               timeout: float = 60.0, plot_style: str = "monochrome.ctb") -> str:
    try:
        return _dump(plot_export.export_pdf(
            path, config=config or None, media=media or None,
            plot_type=plot_type or "extents", overwrite=overwrite, timeout=timeout,
            plot_style=plot_style or None))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="list_plot_devices",
    description=(
        "READ-ONLY: list the plot devices (.pc3) this AutoCAD install can see, the "
        "current layout's config/media, and which of them can produce a PDF."
    ),
)
def list_plot_devices() -> str:
    try:
        return _dump(plot_export.list_plot_devices())
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="capability_report",
    description=(
        "READ-ONLY: report which capability tier this host can use. Returns whether "
        "desktop-control (GUI) tools are registered (T20_HOST_GUI), which commands "
        "they unlock, and the plain-language note to give the user when they are "
        "missing: selecting objects and filling Tianzheng dialogs need a real "
        "pointer, so an AI tool with GUI control (e.g. the Doubao desktop app) is "
        "more comfortable and unlocks more of this plugin. Call this once at the "
        "start of a session, or whenever a select-type command fails."
    ),
)
def capability_report() -> str:
    gui_tools = (["gui_annotate_axis_grid", "gui_prepare_view",
                  "gui_click_targets", "gui_select_command"]
                 if gui_select.gui_enabled() else [])
    payload = {
        "ok": True,
        "host_gui": gui_select.gui_enabled(),
        "env_flag": gui_select.GUI_ENV,
        "gui_tools": gui_tools,
        "gui_unlocks": [
            "轴网标注 TMultAxisDim（逐方向点选首末轴线，再用新截图定位另一方向）",
            "半径标注 TDimRad / 直径标注 TDimDia（要先选中圆弧）",
            "面积统计 TCountArea（要先选中房间/闭合对象）",
            "填充面积 THatchArea（要先选中填充）",
            "文字加框 TTextAddFrame（要先选中文字）",
            "车位编号 TParkingNumber（对话框 + 选中车位）",
            "房间排序 TSortSpace（要先选中房间）",
            "墙体分段 TPartwall（要先精确点在墙体基线上）",
        ],
        "note_when_missing": GUI_HINT_ZH,
        "user_hint_zh": GUI_HINT_ZH,
        "user_steps_zh": GUI_STEPS_ZH,
        "when_to_say_it": [
            "会话第一次开图、准备画图时，主动说一次（这是'初次使用提示'）",
            "某条选择类命令恰好停在'选择对象'、点不动时，再说一次",
            "用户追问'那我具体该怎么操作'时，把 user_steps_zh 原样给他",
            "不要每轮都重复；用户明确表示不方便换工具时也不用再说",
        ],
        "note_when_present": (
            "当前宿主已开启桌面控制。未标注的红色 DOTE 轴网优先调用 gui_annotate_axis_grid，"
            "一次完成准备视图、截图识别、两个方向的原生轴网标注和回读。其它点选命令先调用 "
            "gui_prepare_view 最大化并居中全图，再从新截图"
            "取精确像素点选；点完用实体增量核对结果。轴网标注 TMultAxisDim 一次处理一个方向；"
            "若上一次已完整生成单一方向，可给 gui_annotate_axis_grid 传 resume=true，"
            "按 AXIS 图层原生轴号集与 4 个同方向尺寸回读，只补另一个方向；"
            "回读不完整或歧义时停步，不盲重试。"
        ),
    }
    if not gui_select.gui_enabled():
        payload["message"] = GUI_HINT_ZH
    return _dump(payload)


@mcp.tool(
    name="handoff_to_gui_host",
    description=(
        "READ-ONLY on the drawing: build a hand-off checklist for a GUI-capable host. "
        "Call it right before you stop working on a drawing that still needs click-only "
        "commands (radius/diameter dims, area statistics, hatch area, text frames, room "
        "sorting, wall splitting, single-axis labels, native multi-axis grid dimensions). "
        "It returns the "
        "dwg path, what already exists, and for each pending item the exact Tianzheng "
        "command, target handles, a pick point that really hits the object, and the "
        "points the command will ask for (dimension-line position / table insertion / "
        "wall baseline points). For axis_grid_dim, all DOTE lines are references and the "
        "note prefers gui_annotate_axis_grid for an unannotated red orthogonal DOTE grid; "
        "manual takeover requires gui_prepare_view + a fresh screenshot + screen_points, "
        "one direction per call; handles/world points are not substitutes for pixels. "
        "parking_number points to parking.number_parking_spaces (runtime command probe) "
        "rather than reporting the old unsupported status. handoff_text is a "
        "ready-to-paste Chinese brief.\n"
        "pending = [{\"kind\": \"radius_dim\"|\"diameter_dim\"|\"area_stat\"|\"hatch_area\"|"
        "\"text_frame\"|\"room_sort\"|\"wall_split\"|\"axis_label\"|\"axis_grid_dim\"|"
        "\"parking_number\", "
        "\"note\"?: str, \"handles\"?: [str], \"points\"?: [[x,y]]}]. "
        "Chinese kinds such as 半径/面积/填充/加框/分段/轴网标注/车位编号 are also accepted."
    ),
)
def handoff_to_gui_host(pending: list[dict[str, Any]] | None = None,
                        out_path: str | None = None) -> str:
    try:
        result = handoff.handoff(list(pending or []))
        if out_path:
            path = os.path.abspath(os.path.expanduser(out_path))
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(result["handoff_text"] + "\n")
            result["written_to"] = path
        return _dump(result)
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


if gui_select.gui_enabled():
    @mcp.tool(
        name="gui_annotate_axis_grid",
        description=(
            "GUI TIER — ONE CALL for an unannotated orthogonal DOTE axis grid: "
            "maximise/centre CAD, capture a fresh screenshot, locate the red axis "
            "lines, click both endpoints for the vertical TMultAxisDim pass, then "
            "prepare/capture again and run the horizontal pass. Verifies 2 native "
            "TDbAxisLabelSet objects and 4+4 AXIS dimensions classified by direction, "
            "plus the expected new dimension count. DOTE lines stay "
            "native AcDbLine; no ordinary TEXT/CIRCLE fallback is used. Refuses when "
            "native axis labels already exist unless resume=true; resume accepts only "
            "a readback-confirmed 1 direction (1 AXIS label set + 4 matching AXIS "
            "dimensions) and clicks only the missing direction, or reports an already "
            "complete 2+8 drawing without modifying or saving it. Ambiguous counts, "
            "layers, or dimension placement stop before input. Also refuses "
            "non-orthogonal or duplicate DOTE lines, or screenshot/geometry mismatch. "
            "This avoids duplicate labels and never blindly retries. After a verified "
            "vertical pass, a horizontal failure returns partial=true with vertical "
            "kept. save=false modifies only the open drawing; save=true saves after "
            "all verification passes. resume=true with a missing direction that fails "
            "or cannot be detected preserves partial=true and sends no blind retry. "
            "Requires T20_HOST_GUI=1, Windows, primary "
            "display, and T20's default red DOTE display."
        ),
    )
    def gui_annotate_axis_grid(zoom_factor: float = 0.8, maximize: bool = True,
                               save: bool = False, resume: bool = False) -> str:
        try:
            return _dump(gui_axis.annotate_axis_grid(
                float(zoom_factor), bool(maximize), bool(save), bool(resume)))
        except Exception as exc:  # noqa: BLE001
            return _dump({"ok": False, "error": str(exc)})

    @mcp.tool(
        name="gui_prepare_view",
        description=(
            "GUI TIER: prepare the viewport before screenshot-based picking. Maximizes "
            "the CAD window (unless maximize=false), brings it to the foreground under "
            "the normal T20_ALLOW_FOCUS_STEAL policy, zooms to drawing extents and "
            "centres it with a small margin (zoom_factor in (0,1], default 0.8). Call "
            "this BEFORE taking the screenshot whose physical pixels are passed as "
            "screen_points/screen_label_points. Those screenshot pixels bypass the "
            "sometimes-stale ActiveViewport mapping; world/handle coordinates still "
            "require a valid viewport. The result reports maximized, foreground, "
            "document, and any error. Never reuse coordinates from an earlier view."
        ),
    )
    def gui_prepare_view(zoom_factor: float = 0.8, maximize: bool = True) -> str:
        try:
            return _dump(gui_select.prepare_gui_view(float(zoom_factor), bool(maximize)))
        except Exception as exc:  # noqa: BLE001
            return _dump({"ok": False, "error": str(exc)})

    @mcp.tool(
        name="gui_click_targets",
        description=(
            "GUI TIER: click real screen positions for the given entity handles (or "
            "explicit world points) and read back PickfirstSelectionSet. Use it to "
            "verify that a handle's computed pick point really hits the object before "
            "running a destructive command. Requires T20_HOST_GUI=1 and a visible "
            "AutoCAD window; all targets must be inside the current view."
        ),
    )
    def gui_click_targets(handles: list[str] = [], points: list[list[float]] = []) -> str:
        try:
            return _dump(gui_select.click_targets(list(handles), list(points)))
        except Exception as exc:  # noqa: BLE001
            return _dump({"ok": False, "error": str(exc)})

    @mcp.tool(
        name="gui_select_command",
        description=(
            "GUI TIER: run a Tianzheng command that prompts 'select objects' by "
            "actually clicking the given handles, then press Enter and verify the "
            "entity-count delta. This is how radius/diameter dimensions, area "
            "statistics, hatch area, text frames, parking numbers, room sorting and "
            "wall splitting get done -- none of them can be completed over COM. "
            "verify_type is a type name for count_entities (e.g. TCH_DIMENSION); "
            "expect_delta is how many new objects to expect. "
            "points/label_points are world coords. screen_points/screen_label_points "
            "are absolute screen pixels read off a screenshot: use them when the target "
            "is a 1 px line (axis grids, walls) or when the view was zoomed by keyboard, "
            "because world->screen drifts there. "
            "Axis-grid annotation: for an unannotated red orthogonal DOTE grid, prefer "
            "gui_annotate_axis_grid, which coordinates both directions and stops safely. "
            "For manual takeover call gui_prepare_view, take a fresh screenshot, then "
            "command='TMultAxisDim' with screen_points=[physical pixel on the start "
            "axis line, physical pixel on the end axis line] and verify_type="
            "'TCH_AXIS_LABEL', expect_delta=1. One invocation processes ONE direction "
            "(for example vertical axes 1,2,3) and creates one TDbAxisLabelSet plus "
            "dimension entities. The command then asks for axes to leave out; one "
            "Enter accepts none. For another direction prepare/take a new screenshot "
            "and invoke again at the new pixel positions. "
            "Read before/after and typed_delta: ok=false means the verified count was "
            "below expect_delta and MAY BE A PARTIAL SUCCESS (for example typed_delta=1 "
            "when 2 were expected), so inspect the drawing and tail_after before a "
            "targeted follow-up. ok=null with count_unreliable=true means AutoCAD kept "
            "blocking COM so counts could not be read."
        ),
    )
    def gui_select_command(command: str, handles: list[str] = [],
                           points: list[list[float]] = [],
                           label_points: list[list[float]] = [],
                           screen_points: list[list[int]] = [],
                           screen_label_points: list[list[int]] = [],
                           verify_type: str = "",
                           expect_delta: int = 1) -> str:
        try:
            return _dump(gui_select.run_select_command(
                command, list(handles), list(points), list(label_points),
                verify_type=verify_type, expect_delta=int(expect_delta),
                screen_points=list(screen_points),
                screen_label_points=list(screen_label_points)))
        except Exception as exc:  # noqa: BLE001
            return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="summarize_entity_classes",
    description=(
        "READ-ONLY: count model-space entities by native class name (TDbWall, "
        "TDbOpening, ...) and return sample handles per class."
    ),
)
def summarize_entity_classes() -> str:
    try:
        return _dump(scene_build.summarize_entity_classes(custom_only=True))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


@mcp.tool(
    name="build_plan",
    description=(
        "Build a drawing in stages from a structured spec: walls (cloned from a "
        "template, batched), then openings, then dimensions. Each stage is "
        "independent; on failure the completed stages are kept and reported via "
        "completed_stages / failed_stage / partial_result. "
        "spec = {origin:[x,y], stage:'all|walls|openings|dimensions', "
        "walls:[{x1,y1,x2,y2}], wall_template?:<handle>, "
        "openings:[{type,x,y,width?,template?}], "
        "opening_templates?:{door:[<handle>|{handle,width}],window:[...]}, "
        "dimensions:[{kind,p1,p2,pos}]}. "
        "Openings honour an explicit width: Tianzheng exposes no opening width, so "
        "the call only clones a template whose width was recorded (within 50 mm) and "
        "otherwise returns stage='missing_opening_width' naming the width you must "
        "create first -- it never places a wrong-width opening. Without width it falls "
        "back to the first template and flags width_unverified. "
        "dimension kind='linear' is a point-to-point dimension; kind='axis' runs "
        "the Tianzheng axis-grid annotation and needs p1/p2 to sit exactly on real "
        "axis lines (LINE entities on layer DOTE) -- if the drawing has no axis "
        "grid yet, draw one first with 绘制轴网 HZZW; the call reports that instead "
        "of sending a doomed command. Axis dimensions are annotated inside this "
        "tool (via the bare in-thread implementation, never a nested COM hop)."
    ),
)
def build_plan(spec: str) -> str:
    try:
        return _dump(scene_build.build_plan(json.loads(spec)))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc)})


# --------------------------------------------------------------------------- #
# T30 feedback paths: live-discovered COM properties and point-driven commands
# --------------------------------------------------------------------------- #
@mcp.tool(
    name="get_wall_width",
    description=(
        "READ-ONLY probe of a straight wall's raw COM width properties LeftWidth / RightWidth / "
        "TotalWidth. Resolve DISPIDs by name on THIS instance (they are not stable constants). "
        "Reported on T30-Arch V1.0 Build241231 + AutoCAD 2024; also verified locally through "
        "pywin32 on T20 V10.0 + AutoCAD 2022. V2.0, arc/eccentric walls not covered. "
        "Returns values, dispid per property, centered flag, "
        "and ok=false per missing property. Pass an entity handle from list_tianzheng_entities."
    ),
)
def get_wall_width(handle: str) -> str:
    try:
        from . import wall_width
        return _dump(wall_width.get_wall_width(handle))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__, "handle": handle})


@mcp.tool(
    name="set_wall_width",
    description=(
        "MODIFIES one isolated, centered straight wall: set total thickness in mm by writing "
        "half to LeftWidth and half to RightWidth, then Regen(1), then read back all three. "
        "Only accepts a runtime-confirmed interface with LeftWidth==RightWidth and "
        "LeftWidth+RightWidth==TotalWidth; refuses eccentric walls. Two PUTs happen inside one "
        "undo group; checks each write and reports partial/rollback truthfully. Evidence: "
        "Reported on T30-Arch V1.0 Build241231 + AutoCAD 2024 and verified locally through "
        "pywin32 on an isolated T20 V10.0 + AutoCAD 2022 straight wall (220 mm readback, "
        "geometry updated, one undo restored 240 mm). V2.0, arc walls, save/reopen unverified. "
        "For batch changes use TWallThick_C via "
        "run_tianzheng_command only after per-version probing."
    ),
)
def set_wall_width(handle: str, width: float) -> str:
    try:
        from . import wall_width
        return _dump(wall_width.set_wall_width(handle, width))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__, "handle": handle})


@mcp.tool(
    name="refresh_opening_width",
    description=(
        "Refresh one existing Tianzheng door/window (usually a freshly copied handle) using "
        "T30's reported IComOpening.Width GET/PUT: read the copy's own numeric Width, PUT the "
        "same value back, Regen(1), read Width again. Use after a bare Copy/Move left the "
        "destination wall hole area at zero. Returns verified/mutated/width/readback. Here "
        "verified means Width PUT plus readback after Regen succeeded, NOT independent "
        "verification of HoleArea on a particular wall. Does not guess width from geometry. "
        "Preferred: clone_from_template/build_plan now do this per "
        "copied opening automatically and report opening_refresh. Reported on T30; locally "
        "verified via pywin32 on T20 V10.0 + AutoCAD 2022 (raw-copied door left host wall "
        "HoleArea at 4.70, same-value refresh raised it to 7.06). If Width is unavailable on "
        "another build the result is ok=false without claiming refresh."
    ),
)
def refresh_opening_width(handle: str) -> str:
    try:
        return _dump(template_clone.refresh_opening_width(handle))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__, "handle": handle})


@mcp.tool(
    name="create_custom_axis_grid",
    description=(
        "Draw a non-interactive custom orthogonal axis grid as native LINEs on DOTE, then "
        "optionally batch-annotate each direction with TAxisDim2p. Give x_offsets/y_offsets "
        "(axis positions relative to origin) OR x_spacings/y_spacings (positive gaps; n gaps give "
        "n+1 lines); give both X and Y. extension extends all lines past the outer axes. "
        "Example for a 24x15 m grid: x_spacings=[6000,6000,6000,6000], "
        "y_spacings=[5000,5000,5000]. Annotation sends points on first/last axes then Enter "
        "to end exclusion. Reports per-line handles, DOTE/LINE count delta and annotation result. "
        "a single axis in a direction is skipped (overall ok=false) and needs annotate_single_axis. "
        "Live T20 V10.0 + AutoCAD 2022 rejected TAxisDim2p selection of raw DOTE lines. With "
        "plain_fallback=true (default), each failed direction is annotated instead on separate "
        "layer T20-AXIS-COMPAT with ordinary AutoCAD TEXT/CIRCLE/LINE: numbered bubbles 1..N, "
        "letter bubbles A.., leaders and spacing texts. Verified by layer/type count deltas and "
        "TextString readback; native_ok=false and verified_by=plain_compat, not TCH_AXIS_LABEL. "
        "These are visual compatibility annotations, not native Tianzheng dimension objects. "
        "Set plain_fallback=false for native-only. Created lines are kept if annotation fails; "
        "partial/incomplete reported. Save/reopen and other builds unverified."
    ),
)
def create_custom_axis_grid(origin: str = "0,0", x_offsets: list[float] | None = None,
                            y_offsets: list[float] | None = None,
                            x_spacings: list[float] | None = None,
                            y_spacings: list[float] | None = None,
                            extension: float = 0.0, annotate: bool = True,
                            annotation_timeout: float = 30.0,
                            plain_fallback: bool = True) -> str:
    try:
        from . import axis_grid
        return _dump(axis_grid.create_custom_axis_grid(
            origin=origin, x_offsets=x_offsets, y_offsets=y_offsets,
            x_spacings=x_spacings, y_spacings=y_spacings, extension=extension,
            annotate=annotate, annotation_timeout=annotation_timeout,
            plain_fallback=plain_fallback,
        ))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


@mcp.tool(
    name="annotate_axis_span",
    description=(
        "Annotate several parallel axes using TAxisDim2p with two points (each on the first / "
        "last axis), then Enter to end exclusion; verifies TCH_AXIS_LABEL delta. Use for "
        "individually drawn axes, or call create_custom_axis_grid to draw and annotate together. "
        "This standalone tool is native-only: on live T20 V10.0 + AutoCAD 2022 it failed to "
        "select raw COM DOTE lines. Use create_custom_axis_grid for the verified plain fallback."
    ),
)
def annotate_axis_span(start_point: str, end_point: str, timeout_seconds: float = 30.0) -> str:
    try:
        from . import axis_grid
        return _dump(axis_grid.annotate_axis_span(start_point, end_point, timeout_seconds))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


@mcp.tool(
    name="annotate_single_axis",
    description=(
        "Single-axis Tianzheng annotation with TAxisDimp using one point on the axis; "
        "verifies TCH_AXIS_LABEL delta. T30 command name follows contributor feedback; "
        "only one point is sent (no extra Enter). Exact interactive prompts are not independently "
        "reproduced here, so failures are reported, "
        "never assumed successful."
    ),
)
def annotate_single_axis(point: str, timeout_seconds: float = 30.0) -> str:
    try:
        from . import axis_grid
        return _dump(axis_grid.annotate_single_axis(point, timeout_seconds))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


@mcp.tool(
    name="create_parking_spaces",
    description=(
        "Create parking stalls with TParkingSpace using start and end points then Enter to "
        "finish, without mouse clicks. Verifies a positive model-space total delta and returns "
        "type_deltas. Reported on T30-Arch V1.0 Build241231 + AutoCAD 2024; locally verified "
        "via pywin32 on T20 V10.0 + AutoCAD 2022 (12 polylines + 12 block references for the "
        "tested 30000 mm span). Other sizes, re-open behavior unverified. Check coordinates "
        "and returned counts before numbering."
    ),
)
def create_parking_spaces(start_point: str, end_point: str, timeout_seconds: float = 30.0) -> str:
    try:
        from . import parking
        return _dump(parking.create_parking_spaces(start_point, end_point, timeout_seconds))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


@mcp.tool(
    name="number_parking_spaces",
    description=(
        "Number parking stalls with the live-registered TParkingNumber / TParkingNumber_C "
        "command without mouse clicks: two box-selection "
        "corner points, Enter to confirm selection, then a point on the side where labels go. "
        "Checks only the TCH_TEXT/TDbText count delta, not label contents or starting number. "
        "Use after create_parking_spaces or on existing stalls. Contributor-tested on T30; "
        "the T20 local test confirmed TParkingNumber added 12 texts. Inspect returned "
        "type_deltas and query the drawing for handles, layer and contents."
    ),
)
def number_parking_spaces(corner1: str, corner2: str, side_point: str,
                          timeout_seconds: float = 30.0) -> str:
    try:
        from . import parking
        return _dump(parking.number_parking_spaces(corner1, corner2, side_point, timeout_seconds))
    except Exception as exc:  # noqa: BLE001
        return _dump({"ok": False, "error": str(exc), "error_type": type(exc).__name__})


def main() -> None:
    transport = os.environ.get("T20_MCP_TRANSPORT", "stdio")
    if transport != "stdio":
        # Useful while developing; dsh uses stdio.
        mcp.run(transport=transport)  # type: ignore[arg-type]
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
