# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased] - 2026-12-20

### Added

- **T30-Arch V1.0 Build241231 + AutoCAD 2024 compatibility paths**, based on
  contributor reports. That T30 environment and the historical V2.0
  Build250811 + AutoCAD 2022 baseline were not available locally.
  On a separate real **T20 V10.0 + AutoCAD 2022**, direct calls to this
  repository's Python functions through pywin32/COM (not the MCP protocol
  layer) verified all four paths on disposable drawings:
  - `get_wall_width` / `set_wall_width`: raw DISPIDs 2/3/31 for
    `LeftWidth`/`RightWidth`/`TotalWidth`; 120/120/240 → 110/110/220 with
    verified readback, wall bbox ±120 → ±110 and one entity unchanged;
    one `_.U` restored 120/120/240 and ±120. An earlier in-process AutoLISP
    probe also observed the intermediate 100/120/220 state.
  - Native door `173` (1120×2100) on a straight wall with `HoleArea=2.35`:
    `clone_from_template` copy `174` reported `opening_refresh.verified=1`,
    Width readback 1120 and wall `HoleArea=4.70`. A separate raw-`Copy` door
    `175` left `HoleArea=4.70`; `refresh_opening_width('175')` returned
    `verified=true` and the independently read wall area became 7.06.
  - Eight DOTE LINEs created/read back for 3×6000 + 3×5000 spacing. Native
    `TAxisDim2p` failed in both directions on this T20. The new default
    plain-AutoCAD fallback then drew and read back ordinary TEXT/CIRCLE/LINE
    annotations on `T20-AXIS-COMPAT` (14/8/8 total; labels 1–4, A–D and
    spacings 6000/5000). These are compatible visual annotations, not native
    Tianzheng dimensions; `native_ok=false` and the native count is zero.
  - Parking creation produced 12 polylines + 12 block references (0 → 24).
    Numbering used live `TParkingNumber` and added 12 `TDbText` objects
    (24 → 36), on `PKNG-SIGN`; only type/count/layer/handles were read back,
    not numbering strings. See [the full report](docs/实测报告-T20V10-AutoCAD2022.md)
    for commands, measurements and remaining gaps.
  - Explicit wall width properties (`LeftWidth` / `RightWidth`, read-only
    `TotalWidth`) with runtime name lookup, unit conversion, readback,
    guarded double write and rollback in `wall_profile` / `change_wall_width`;
    optional foreground `TWallThick_C` command fallback. No geometry guessing.
  - Opening `Width` GET / same-value PUT + Regen after Copy/Move, directly or
    inside template/batch cloning, without silently treating a readback as an
    independently verified wall `HoleArea`.
  - `TAxisDimp` / `TAxisDim2p` native point paths and custom DOTE line spacing;
    single-axis input sends one point only, skipped directions keep the overall
    result `ok=false` with `partial=true`. `create_custom_axis_grid` now accepts
    `plain_fallback=True` (default): a failed native direction is annotated
    with ordinary AutoCAD TEXT/CIRCLE/LINE on `T20-AXIS-COMPAT`, with exact
    label/layer/count readback and explicit `native_ok=false` /
    `verified_by="plain_compat"`. Set it to `false` for native-only behavior.
  - `TParkingSpace` + `TParkingNumber_C` point/window-selection workflow;
    verification counts new TDbText/TCH_TEXT and does not claim to check label
    contents.
- **Separate T30 V1.0 public-beta + AutoCAD 2022 live validation** on
  2026-12-20 (not the contributor's T30-Arch V1.0 Build241231 + AutoCAD
  2024). Direct Python/pywin32 calls on disposable drawings established:
  - `TGWALL` centered wall `FD`: `120/120/240` → `set_wall_width(...,250)`
    → `125/125/250`, bbox Y ±125; → 200 gave `100/100/200`, bbox ±100; one
    `_.U` restored `125/125/250` and ±125 with one wall still present.
  - Native default door `174` (900×2100) on wall `FD` with `HoleArea="1.89"`:
    auto-refreshed clone `17A` took the wall to `"3.78"`; a separate raw
    `Copy` `17B` left it at `"3.78"` until `refresh_opening_width("17B")`
    verified the same-value Width PUT and the wall became `"5.67"`. After
    Save/Close/Open the drawing still had one wall and three TDbOpening
    objects with Width 900, Height 2100, wall HoleArea `"5.67"`. This is
    independent probe evidence; the tool's ordinary `verified` still checks
    Width only. Scope is ordinary door/straight wall, not windows/groups.
  - Raw COM created six DOTE lines; native `TAxisDim2p` again failed in both
    directions on this public-beta build. The default plain fallback produced
    and verified two directions: 10 TEXT + 6 CIRCLE + 6 LINE additions on
    `T20-AXIS-COMPAT`; six axis lines + fallback totals = 28 model entities.
    Final result `ok=true`, `annotation_fallback_ok_count=2`,
    `annotation_native_ok_count=0`, both fallback results `errors=[]`.
    These are ordinary AutoCAD annotations, not native axis labels/dimensions.
  - Probed `TParkingSpace` and `TParkingNumber` available,
    `TParkingNumber_C` missing. Creation added 12 POLYLINE + 12 BLOCKREFERENCE
    (0 → 24, 2.04 s); final numbering used `TParkingNumber`, dispatched once,
    added 12 TDBTEXT (24 → 36, 2.92 s), and independent query found 12
    `TDbText` on `PKNG-SIGN`. Text contents/start sequence were not read back.
  - Evidence: `docs/evidence/t30_*` JSON and screenshots; full report
    [T30 V1.0 public beta + AutoCAD 2022](docs/实测报告-T30V1.0公测-AutoCAD2022.md).
- **T20 native-axis GUI follow-up (2026-12-20):** ok-use MCP's
  high-integrity desktop runner attached to real T20 V10.0 + AutoCAD 2022
  and created six DOTE `AcDbLine` objects on an isolated disposable drawing
  through this repository's Python functions. The repository
  `gui_select.run_select_command` layer then sent real mouse/keyboard input
  to native **`TMultAxisDim`**, one direction at a time. A four-point request
  honestly returned `ok=false` after the first label set (`typed_delta=1`);
  a second prepared view and fresh screenshot completed the horizontal
  direction (`total 11→16`, `typed 1→2`, `total_delta=5`, `typed_delta=1`).
  The final saved 3×3 grid has native labels **1/2/3 and A/B/C on both
  sides** and 16 entities: `AcDbLine × 6`, `TDbAxisLabelSet × 2` (`FC`,
  `103` on `AXIS`), `TDbDimension2 × 8`, with no plain compatibility
  annotations. Independent COM readback matches the saved GUI result;
  strings were read visually. The evidence DWG was then reopened read-only
  and again returned `AcDbLine 6 / TDbAxisLabelSet 2 / TDbDimension2 8` and
  `DOTE 6 / AXIS 10` (SHA-256
  `fe477c25cd083f573ae7e0a4f8b5bc85bde9d35e26fc6fe26c993743c0022d66`). Evidence:
  `docs/evidence/t20-okuse-gui-final.png`,
  `docs/evidence/t20-okuse-gui-final.dwg`,
  `docs/evidence/t20-okuse-reopen-readback.json`,
  `docs/evidence/t20-okuse-gui-final-second-direction.json`,
  `docs/evidence/t20-okuse-native-axis-complete.json`. Earlier partial
  evidence remains `t20-okuse-native-axis-click.png/.json`.
- Added opt-in `gui_prepare_view(zoom_factor=.8, maximize=True)` to maximize
  CAD, zoom extents/center, set foreground and require a fresh screenshot;
  `gui_select_command` accepts explicit physical `screen_points` when T20's
  keyboard ZOOM leaves the COM viewport stale. Typed counts now reuse native
  type aliases (`TCH_AXIS_LABEL` → `TDbAxisLabelSet`); SendInput enables DPI
  awareness before coordinates; axis-grid creation retries only transient
  COM-busy readback. Handoff guidance describes per-direction native labels
  and dedicated parking tools. UI drag/window-selection experiments were
  removed completely after a live failure; box selection is not shipped.
  Automated `TAxisDim2p`/plain fallback behavior is unchanged. Latest offline
  regression is **236 tests passed** with `unittest discover` (19.574 s);
  the 51/226 counts below are earlier pytest results. Real click coordinate
  detection was supplied by the external ok-use/PIL driver, not a new
  arbitrary-drawing scanner in the repository.
- **T20 one-click native-axis grid (2026-12-20 follow-up):** added opt-in
  `gui_annotate_axis_grid(zoom_factor=0.8, maximize=True, save=False)`
  (`gui_axis.py`), registered in `server.py`. It checks an owned, unannotated
  red orthogonal `DOTE` grid, prepares/maximizes the view, captures a fresh
  GDI screenshot without a Pillow dependency, selects a clickable point at
  each direction's widest spacing, and runs vertical then horizontal native
  `TMultAxisDim` through `gui_select.run_select_command`. It stops before
  clicking on precondition failures, does not continue horizontally after a
  vertical failure, reports `partial=true` without retry/rollback if the
  second direction fails, and saves only after final verification.
  Real T20 V10.0 + AutoCAD 2022 runs: `night_grid_01.dwg` completed 3×3 with
  `ok=true, saved=true`, readback `AcDbLine 6 / TDbAxisLabelSet 2 /
  TDbDimension2 8`; a second call on the annotated grid was rejected at
  `precondition` before clicks. Non-uniform `night_grid_02.dwg` (4×3,
  x=0/3000/9000/15000, y=0/4000/9000) also completed in one call with
  `AcDbLine 7 / TDbAxisLabelSet 2 / TDbDimension2 8`, correct visible labels
  and total/segment dimensions. Both saved DWGs were reopened read-only and
  returned the same type counts and layers. Evidence:
  `docs/evidence/t20-okuse-oneclick-3x3.png/.json/.dwg`,
  `docs/evidence/t20-okuse-oneclick-4x3.png/.json/.dwg`, and
  `docs/evidence/t20-okuse-oneclick-reopen-readback.json`.
  Added `test_gui_axis.py` (detection, orchestration, preconditions,
  partial-failure/save behavior). Latest full offline regression:
  **250 tests passed (19.699 s)** with `unittest discover`,
  `T20_HOST_GUI=0`; 236 above is the earlier round. Narrow scope remains:
  red `DOTE` orthogonal grids visible in the current view, not arbitrary
  styles/scales/large drawings, not box selection, and not MCP-protocol E2E.
- **T20 safe resume for partially annotated axis grids (2026-12-20 follow-up):**
  `gui_annotate_axis_grid` accepts `resume=False` (default unchanged) and is
  exposed with that argument in `server.py`. `gui_axis._axis_annotation_state`
  classifies native `AXIS` labels and `TDbDimension2` bounding boxes by
  covering the DOTE grid span and lying outside one direction; it does not use
  drawing aspect ratio. With exactly one native label set and four complete
  dimensions in one direction plus zero in the other, `resume=True` clicks only
  the missing direction; a complete grid returns `already_complete,saved=false`
  without input, while ambiguous/internal dimensions, counts, layer mismatch,
  or partial shapes stop. Real T20 `resume_grid_01.dwg` (3×3, 6 DOTE lines)
  was already vertically annotated; one resume call clicked only the horizontal
  endpoints and returned `ok=true,completed,resumed=true,saved=true`, final
  readback `AcDbLine 6 / TDbAxisLabelSet 2 / TDbDimension2 8` on `DOTE`/`AXIS`.
  A second complete call sent no clicks and did not save; save-close-reopen
  independently read back the same 2 label sets, 8 dimensions, and 4+4
  direction classification. Reverse-direction resume is covered by fake tests,
  not a separate live run. Evidence:
  `docs/evidence/t20-okuse-resume-result.json`,
  `docs/evidence/t20-okuse-resume-already-complete.json`,
  `docs/evidence/t20-okuse-resume-reopen-readback.json`,
  `docs/evidence/t20-okuse-resume-complete.png`. Latest full offline regression:
  **259 tests passed (19.695 s)** with `unittest discover`; focused
  `test_gui_axis.py` has 23 tests. Scope remains narrow: no arbitrary
  styles/scales/large drawings, box selection, or rollback; that phase had not
  yet run MCP-protocol E2E (the final stdio run follows).
- **Final 2026-12-20: real MCP stdio end-to-end for the native axis-grid flow.**
  Started this repository's own `python -m t20_arch_mcp.server` with the MCP
  SDK over stdio (`T20_HOST_GUI=1`); `initialize` succeeded and `list_tools`
  returned **48** tools including the four GUI tools. From no active document,
  `create_test_drawing` auto-selected `C:\Tangent\TArchT20V10\SYS24x64\ACAD.DWT`;
  `create_custom_axis_grid` created 6/6 DOTE lines; the first
  `gui_annotate_axis_grid(save=True)` returned `completed,partial=false,saved=true`
  with vertical/horizontal `typed 0→1→2`, `total 6→11→16`, and final readback
  `AcDbLine 6 / TDbAxisLabelSet 2 / TDbDimension2 8` on `DOTE`/`AXIS`;
  `resume=True` then returned `already_complete,saved=false` without input.
  After closing, an independent COM reopen read the saved DWG and confirmed
  16 entities, `{AcDbLine:6,TDbAxisLabelSet:2,TDbDimension2:8}` and layers
  `{DOTE:6,AXIS:10}`. Evidence: `docs/evidence/t20-mcp-stdio-e2e.png`,
  `docs/evidence/t20-mcp-stdio-e2e.json`,
  `docs/evidence/t20-mcp-stdio-reopen-readback.json`, and
  `docs/evidence/t20-mcp-stdio-e2e.dwg`. Latest offline full regression:
  **268 tests passed (19.591 s)** with `unittest discover`; focused related
  modules **104 tests passed (15.118 s)**. This is the axis-grid MCP flow, not
  a DSH front-end UI E2E and not a combined wall/opening/parking run.
- `python/tests/test_t30_feedback.py`: offline fake-COM tests for these paths,
  including bounded opt-in recovery for swallowed `PostCommand`, partial
  fallback failure, native-success/no-fallback, and transient document-name
  readback, plus transient RPC-rejection retry of fallback readback. Focused
  suite: **51 passed, 9 subtests passed**. Full suite: **226 passed, 89
  subtests passed** (21.31 s with the installed `mcp`/pywin32 dependencies;
  `compileall` exit 0; see HANDOFF for the environment).
- `docs/evidence/t20-axis-compat-result.json` and `.png`: retained readback
  output and screenshot from the live T20 compatibility-axis run.
- `repro/t20_wall_width_probe.lsp`: read-only-by-default AutoLISP probe for a
  real, isolated centered wall, with an explicit opt-in for the two-width write
  and undo-group check; raw values and scope are recorded in README.

### Changed

- `tianzheng_runner.run_command` accepts explicit `retry_unaccepted=True`:
  an unaccepted dispatch is followed by a fresh `getcname` probe and a new COM
  round, capped at three rounds and stopped if the probe fails. Only
  `parking.number_parking_spaces` opts in; default command behavior is
  unchanged. A real T20 run recovered on the second round and added all 12
  numbering texts; the final code succeeded in one round on a fresh drawing.
- README, `未实现功能.md`, capability hints and template instructions now scope
  the old “impossible / mouse mandatory” claims to the old environment and
  separate contributor observations, offline control-logic tests, and the
  locally reproduced T20 measurements. MCP tool descriptions now state which
  paths are native Tianzheng objects and which are plain-AutoCAD compatibility
  annotations.

### Fixed

- **MCP worker-thread COM and persistent-drawing creation on live T20.**
  `gui_select` previously called `_attach_app()` directly in MCP worker
  threads, failing with `(-2147221008, '尚未调用 CoInitialize。')`; added
  `_window_target_impl`/`_window_target` to obtain the AutoCAD HWND/PID on the
  dedicated STA `_com` worker for prepare/click/select/probe. When AutoCAD had
  no active document, `server.create_test_drawing` lost the product hint and
  picked T30's template; added `acad_conn.get_application_info()` (Name,
  Version, Caption, Visible via app) and `template_for_autocad(version,
  running_product)` family matching. `axis_grid` had transient
  `RPC_E_CALL_REJECTED (-2147418111)` during fresh-document layer lookup/add,
  AddLine, Handle and Layer readback, layer set, Regen, and count reads (one
  line could remain on layer 0); wrapped these individual COM accesses in
  bounded retries (mostly 30×0.5 s), kept cleanup bounded, and made
  `_dote_line_count` re-raise busy instead of returning a low count.
  Regression additions in `test_gui_select.py`, `test_t30_feedback.py`, and
  new `test_template_selection.py` cover the STA window-target path, transient
  layer/Handle/AddLine/count operations, and T20/T30 template choice.
- **Regression environment:** the 268-test full run used ok-use's Python with
  `T20_HOST_GUI=0`; focused template/axis/gui/t30 suites were 104 tests at
  `T20_HOST_GUI=1`.
- `axis_grid._draw_plain_axis_annotations_impl` read the plain-annotation
  counts immediately after `Regen`; on real T30 the first direction had
  already created all 11 entities but that read was transiently rejected
  (`RPC_E_CALL_REJECTED`, `-2147418111`), so it was reported failed. Added
  `_plain_axis_counts_when_ready`: retries only transient busy reads with a
  bounded backoff (20 × 0.25 s), never redraws entities, re-raises non-busy
  errors, and reports a clear failure if the budget expires. Regression simulates
  two busy rejections after Regen and asserts exact counts, no duplicates,
  and only two read retries. Re-run on a fresh T30 drawing passed both directions.
- `raw_com.py` used Invoke flag `1` (METHOD) for property GET, causing
  “找不到成员” on live T20 despite valid DISPIDs; corrected to
  `DISPATCH_PROPERTYGET=2` (PUT remains 4) and updated the fake dispatch.
- `axis_grid._dote_line_count` compared the object name to `LINE`, while live
  COM reports `AcDbLine`; now normalizes through `normalize_type`. Fake lines
  use the real object name.
- Axis drawing/plain annotation no longer discard completed work when a
  diagnostic `doc.Name` read is transiently rejected; the document name falls
  back to an empty string and the actual layer/type verification remains.
- `tianzheng_runner.resolve_command` probes live command registration with a
  unique token and restores COM acceptance; parking numbering enables bounded
  fresh-round retry and uses `TParkingNumber` on T20, retaining the `_C`
  candidate for other builds.

## [0.11.0] - 2026-12-03

### Fixed

- **Every `MC` (door/window) call failed with "对话框没有关闭（确定未生效）".**
  Tianzheng's 门窗参数 dialog captions its buttons `"确  定"` / `"取  消"` with
  TWO internal spaces, and `IsWindowVisible` reports them as hidden, while the
  matcher stripped only leading/trailing whitespace and required visibility — so
  no button was ever found. `dialog.find_button` now normalises ALL whitespace
  (including full-width spaces) and accepts hidden-but-enabled buttons;
  `find_button_by_id` resolves by Win32 id (IDOK=1 / IDCANCEL=2) as a fallback;
  `click_button_text_real` now tries `WM_COMMAND` first (works on hidden
  buttons, needs neither focus nor a mouse) and only falls back to a real
  SendInput click, reporting which method succeeded. `_wait_closed` polls the
  dialog instead of trusting `SendMessage`'s return value, which is 0 on
  success. `tests/test_dialog_match.py` (12 cases).

- **`GetActiveObject` failed on the installed AutoCAD 2022** with
  `MK_E_UNAVAILABLE (-2147221021)` while the documented versioned ProgID
  `AutoCAD.Application.24` was missing from `PROGIDS`. Measured on this machine:
  generic ID + GetActiveObject fails, `.24` + GetActiveObject returns `24.1s`.
  Added `.24` (plus `.25`/`.26`) after the generic ID; default attach now works.
- **Status tools reported `ok: true` with no data.** `get_active_document` now
  derives `ok` from a real `Version`/`document_count`, and
  `check_tianzheng_loaded` sets `ok` from `tianzheng_loaded`. Live-verified: a
  bare `acad.exe /Automation` (Tianzheng ARX absent) now returns `ok: false`
  instead of a false success that led to "unknown command" later.
- Added `tests/test_connectivity.py` (6 cases). Suite is now 109 passed /
  76 subtests.

### Added

- **Layer management tools** (3 new MCP tools, 33 → 36 stdio / 35 → 38 with GUI):
  - `list_layers` — every layer with colour, linetype, lineweight (enum + mm) and
    on/frozen/locked/plottable state, plus the linetypes loaded in the drawing.
  - `ensure_layers` — create missing layers and correct existing styles **before
    drawing**, so a custom standard is applied up front instead of re-assigning
    afterwards. Validates first, applies, then reads back. Missing linetypes are
    loaded automatically from Tianzheng's `<install>\SYS\ACAD.LIN`
    (`T20_LIN_FILE` overrides), so `DOTE` works on a fresh ACAD.DWT drawing.
  - `set_entity_layer` — move handles onto a layer with read-back verification;
    warns for every Tianzheng component moved, because Tianzheng's layer manager,
    display control and statistics depend on its own layer names.
  - Measured pywin32 quirk encoded here: layer **name is `Name`**, **colour is
    lowercase `color`** (`Color` raises `AttributeError`), while **linetype and
    lineweight are uppercase** `Linetype` / `Lineweight`. Lineweight is the
    AutoCAD enum (0.35 mm = 35).
  - Live-verified on AutoCAD 2022 + T30: created 6 standard layers on a fresh
    drawing (colours 7/4/4/7/3/1, lineweights 0.35/0.18/0.18/0.18/0.15/0.15,
    `A-AXIS` on `DOTE` auto-loaded), a second call was idempotent
    (`created=[] updated=[] unchanged=6`), and `set_entity_layer` moved an
    `AcDbLine` from `A-AXIS` to `A-WALL` with read-back.
  - `tests/test_layers_mcp.py` (29 cases, no AutoCAD needed).

- **Ported the reference implementation's introspection and exploded-geometry
  checks to pure COM** (no .NET DLL, so no AutoCAD/Tianzheng version lock):
  - `inspect_entity` — deep-inspect one handle: native RX class (`ObjectName`),
    layer/colour/linetype/lineweight/visible, 3D bbox, XData probed across the
    usual Tianzheng app names, extension-dictionary presence, and block name +
    entity count for block references. Values COM cannot read (managed
    properties, persistent reactor list, native width/height) are listed in
    `unavailable` instead of being guessed.
  - `list_block_entities` — entities inside a block definition with their
    handles and native classes, so Tianzheng objects nested in a block are
    reachable; accepts a block-reference handle or a block name.
  - `measure_entity` — measures real size by **projecting the bounding box onto
    the host wall direction** (extent along wall = width, across = symbol depth).
    Completely read-only: it creates, deletes and modifies nothing. The host wall
    is found automatically (nearest `TDbWall`); `wall_dir` overrides it.
    Live-verified on AutoCAD 2022 + T30 (`Drawing31`) for all four TDbOpening:
    1000/975, 900/877.5, 1800/1755 and 1200/1170 all recover their true width at
    high confidence, including the vertical-wall one (1200, not 1170).
    Why not explode: AutoCAD's COM API exposes **no** `Explode` method — probed
    `TDbOpening`, `TDbWall`, `AcDbBlockReference` and `AcDbPolyline`, all false —
    so the reference implementation's exploded-geometry check is not portable to
    pure COM and was abandoned after the live probe.
- `tests/test_inspect_measure.py` (23 cases, no AutoCAD / pywin32 needed):
  width inference, confidence ranking, disagreement and fallback reporting,
  XData `[null, null]` handling, and error paths of the three new tools.
  Suite is now 132 passed / 80 subtests; tools are 33 stdio / 35 with
  `T20_HOST_GUI=1`.

### Changed

- **`scan_templates` now measures opening widths automatically.** When a Tianzheng
  opening's bounding box cannot separate width from symbol depth, the width is
  measured by projecting the bbox onto the host wall direction (nearest
  `TDbWall`) and reported as `width_hint` with
  `width_hint_source="measured_projection"`. Live-verified on
  AutoCAD 2022 + T30: 4/4 openings resolved at high confidence
  (1000, 900, 1800, 1200 — including a vertical wall where the raw bbox is
  1170×1200). `opening_width_auto_measured` reports the count, and
  `register_opening_template` is now an optional override rather than a
  requirement. `measure._measure_in_doc` was factored out so the scan can call it
  on the existing STA worker instead of re-entering `_com` (which would
  deadlock) and can reuse one wall scan for every opening.

- Documentation numbers reconciled with reality: tool count 30 stdio /
  32 with `T20_HOST_GUI=1` (was 29/31 in README & HANDOFF), test count 109 /
  76 subtests (was a mix of 74/83/103). README "Tools (21)" retitled and marked
  as a curated subset; README §27 (PDF "impossible") marked SUPERSEDED by §35;
  stale "PDF needs a .pc3" TODO removed from HANDOFF.

### Fixed (documentation)

- **改墙厚 is now documented as platform-impossible, not merely "difficult".**
  Live probes on AutoCAD 2022 + T30 closed the last three COM avenues:
  `ScaleEntity` is uniform (changes length and thickness together);
  `TransformBy` with a non-uniform matrix is refused by AutoCAD itself with
  **"不能按非统一比例缩放"** — reproduced on a plain `AcDbLine`, so it is an
  AutoCAD limitation rather than a Tianzheng one; and template cloning only
  reproduces thicknesses that already exist in the drawing. `未实现功能.md` §1
  now records this so the feature is never attempted again.

## [0.10.1] - 2026-11-19

### Added

- **Published to npm** as `dsh-t20-arch`. Install with `npm install -g dsh-t20-arch`,
  which is what the 1024Store marketplace uses for one-click installation.
- `author` field in `package.json` (was missing, so the npm page showed no owner).

### Fixed

- `files` in `package.json` now excludes `__pycache__` and `*.pyc`, which are
  generated at runtime and should not ship. Tarball dropped from 438 kB to 180 kB
  (43 files instead of 76).

## [0.10.2] - 2026-11-19

### Fixed

首次 npm 安装体验的六个缺陷，全部实测确认：

- `requirements.txt` 之前形同虚设（`run.ps1` 里硬编码了 `pywin32 mcp`）。
  现在以 `requirements.txt` 为唯一来源，版本约束才真正生效。
- `pip install` 没有超时，网络断开会无限挂起，用户只看到"卡住"。
  现在带 `--timeout 60 --retries 2 --no-input`。
- 国内安装 `pywin32`/`mcp` 慢且可能失败。现在三级源回退：
  官方 PyPI → 清华镜像 → 阿里云镜像。
- `python -m venv` 失败（例如缺 ensurepip）没有降级路径。
  现在会用 `--without-pip` 再建一次并执行 `ensurepip`。
- 失败提示是英文且不给动作。现在 `Fail()` 输出编号的可执行步骤
  （装 Python、换镜像、设 `T20_ARCH_PYTHON`、去哪看日志）。
- 日志不记录 Python 版本，报障难定位。现在记录版本并写 `deps.ok`
  （含解释器路径、版本、解析时间）。

`lib/index.js` 现在同时校验 `bin/launch.cmd` 与 `bin/run.ps1`；
之前只查前者，缺 `run.ps1` 要等到第一次启动才暴露。

## [Unreleased]

### Added

- **GUI 档跑通 8 类「必须点鼠标」的天正命令，并出了验收样式图**（2026-11-18）
  - `gui_drive.run_prompt_driven` 新增 `zoom_window`（给世界窗口，把"还没有实体的
    插入点"一起框进视野）、`confirm_enter`（尺寸类命令点完不许补回车，补了会被当"退出"）。
  - 缩放口径统一为 **ZOOM Extents + 留白 15%**（对象只占画布约 15–25%），不再把对象
    顶到界面边界——那样没法窗选边框，也和命令行区域重叠。
  - 修掉两个会拖死后续调用的问题：① `gui_select._count_impl` 不再走
    `tianzheng_query.count_entities`（在 `TCH_WALL` 上会卡 25 s 并把 COM 线程堵死），
    改为自己遍历 `ObjectName`；② `counts()` 加类型别名 `TCH_WALL→TDbWall` 等。
  - 存盘：新建图后**先 `SaveAs` 到唯一文件名**再干活（同名 dwg 被别的文档占着时
    `SaveAs` 恒报「保存文档时出错」-2145320861）；末了 `doc.Save()` + 复制成交付名。
  - 新增 `repro/gui_style_drawing.py`：一份脚本把 11 步（轴网→墙体→房间→房间排序→
    面积统计→圆+半径→弧+直径→填充+填充面积→文字加框→单轴标注→墙体分段）全跑一遍，
    自己核对实体增量，**11/11 通过**；成图 `docs/GUI功能验收样式图.png` / `.dwg`。
- **第 9 类 GUI 能力：轴网标注 `TMultAxisDim`**（2026-11-18）
  - 这条命令走"选择循环"：选起始轴线 → 选终止轴线 → 问「请选择不需要标注的轴线」→
    生成，然后**回到起点继续问**。参数面板是独立的 `#32770` 浮动对话框，全程挡 COM。
  - `gui_select_command` 新增 `screen_points` / `screen_label_points`（绝对屏幕像素）。
    原因：键盘 `ZOOM` 改得了画面，但 `ActiveViewport` 读回的 centre/viewsize 不跟着变
    （`scale` 恒 0.042），world→screen 会算偏，点 1 px 细线必然落空。改为截图 +
    红色像素列/行直方图定位轴网：竖轴 `x=830/898/1018/1103`（间距 68/120/85 px，
    对应开间 1200/2100/1500）、横轴 `y=300/487/640/725`（间距 187/153/85，对应
    进深 3300/2700/1500）。
  - 修掉三个把"成功"误报成"失败"的时序 bug：
    ① 收尾回车只按一次、又按得太早 → 命令停在「不需要标注的轴线」，之后读到
       `total=0`、delta 算成 -29。改为**先探测是否还在等输入，被拒才按、通了就停**
       （最多 3 次；多按会重复上一条命令）。
    ② 统计前不等 COM 恢复，`_count_impl` 的 `total` 兜底成 0。改为先轮询等 COM；
       仍被面板挡住就先 `focus_drawing_view` + `ESC` 关掉面板再统计。
    ③ `_com_pending()` 原来用 `lambda: 0` 做探针，压根不碰文档、永远显示"通"，
       会误判成"命令已收尾"。改为真读一次 `ModelSpace.Count`。
  - 读不到统计时返回 `ok: null` + `count_unreliable: true`，不再把"读不到"当 0。
  - 实测（样图副本）：24 → 29（`TDbAxisLabelSet` 1→2、`TDbDimension2` 0→4）；
    同图再跑一次 29 → 34（2→3、4→8）。两次都是 `ok=true`。
- **给 DSH 用户的 GUI 提示落地**：`capability_report` 返回固定话术 `user_hint_zh`
  （初次会话说一次、第一次遇到选择类命令点不动再说一次，不要每轮重复），以及
  分步操作说明 `user_steps_zh`（用户追问“那我该怎么操作”时原样照抄）：
  先做不需要鼠标的部分 → 存盘 → 交给带 GUI 的 AI 工具点选 → 回来继续。
  `run_tianzheng_command` 跑到选择类命令且实体没动时，两句都随结果带回。
  注意：接入谁的账户不改变能力，只看宿主有没有截图/点击工具（`host_gui`）。
- **新增工具 `handoff_to_gui_host(pending, out_path)`**：只读的交接清单生成器，纯文本
  宿主停手前调一次就能拿到「路径 + 已有实体 + 还差什么 + 目标句柄 + 点得中的点选点 +
  命令要的尺寸线位置/表格插入点/基线点 + 预期实体增量」的 `handoff_text`（可直接贴给
  带 GUI 的 AI）。`kind` 收 9 类命令，中英文写法都认；`out_path` 可落成 .md。
  算法在 `handoff.py` 的 `build_handoff()`（纯函数），COM 采集在 `collect_document()`。
  测试 `tests/test_handoff.py`（20 例：kind 解析取最长别名、句柄按类型挑、圆周点位、
  横墙基线点、两表错行、已完成判定、不支持项字段完整、文案带护栏）。真图实测
  （`docs\GUI功能验收样式图.dwg`）修掉三处：直径与半径同为 `TDbRadiusDim` 只能按数量
  判、unsupported 项缺 `handles` 会 KeyError、表格插入点被旧表格撑到图外（排版基准改为
  只算图形本体）。

### Fixed

- **安装步骤会让 node 直接崩溃**：`lib/index.js` 的 `fs.cpSync(bin|python, root, {recursive:true})`
  在 Windows 11 + node 22 上退出码 `0xC0000409`（STATUS_STACK_BUFFER_OVERRUN），
  staging 只留下空目录、MCP 起不来。改成手写递归 `copyTree`（逐文件 `copyFileSync`）
  后一次通过。2026-11-18 实测：`apply()` 返回后 `bin` 2 个文件、`python` 68 个文件，
  `plugin.log` 有 `apply done`。
- 直径标注 `TDimDia` **只认弧不认圆**：点整圆会问"是否为该对象[Y/N]"、答 Y 后回
  "请选择弧线!"；改画 `AddArc`（20°–160°，挑 45° 圆周点）即可产出标注。
- `AddArc` 的圆心必须用 `VARIANT(VT_ARRAY|VT_R8)` 包装（直接传 tuple 报 -2147024809）。

### Known limits

- `export_pdf` 走 AutoCAD 核心打印，**天正自定义对象（TDbWall/TDbSpace/TDbSheet/
  TDb*Dim）不会出现在 PDF 里**（轴网、圆、填充、原生文字正常）。`PROXYGRAPHICS=1`
  也无效。正式出图请用天正自带打印，或先分解（`TExplode`）再打。
- 车位编号 `TParkingNumber` 仍未跑通：`TParkingSpace` 单点/两点都只回"*取消*"，
  没有车位对象可编号；样张里因此不含车位。

- **GUI 层：需要真实鼠标点选的命令（`gui_select`）** — 一类命令以「选择对象」开头，
  COM 无法替它完成点选（`SelectOnScreen` 也是交互式的），过去只能返回"请你手点"。
  现在把它变成：句柄 → 屏幕坐标 → 真点一下 → 回车 →（可选）点定位点 → 核对实体增量。
  - `gui_click_targets`：只点选并回读 `PickfirstSelectionSet`，先验证"点得准不准"；
  - `gui_select_command`：直接跑命令（半径/直径标注、面积统计、填充面积、房间排序、
    墙体分段等），支持第二步的 `label_points`；
  - 能力门控：默认不注册，只有 `T20_HOST_GUI=1` 才暴露（工具数 29 → 31）；
  - 新增 `capability_report`：告诉调用方当前是哪一档能力，并给出给用户看的说明。
  
  实测（`Drawing31.dwg` 副本）：
  ```
  A. 点 2 个房间 -> PickfirstSelectionSet = {4CF, 4D0}（两个都命中）
  B. TDimRad：点圆 5D0 -> 回车接受"是否为该对象[Y]" -> 点 4100,4050
     模型空间 56 -> 57，直方图新增 CIRCLE 1 + TDBRADIUSDIM 1
  ```
- 11 条新单测 `tests/test_gui_select.py`（能力门控、点选点算法、视图判定）。
- 复现脚本 `repro/gui_select_check.py <dwg副本>`。
- **给用 DSH 的用户一句提示**（写进 MCP `instructions` + `capability_report` +
  README 故障表）：选择类命令和天正自绘对话框需要真鼠标，纯终端宿主点不了；
  想要更顺的操作、并用到这些功能，建议用**具备图形界面控制能力的 AI 工具**
  （如豆包 PC 客户端）来驱动本插件。
- **`export_pdf` / `list_plot_devices`（PDF 导出解禁）** — 之前记为「机器上没有
  `.pc3`，PDF 不可能」，实测证明是两条误判：
  - `.pc3` 目录确实存在（`%APPDATA%\Autodesk\AutoCAD 2022\R24.1\chs\Plotters\`
    自带 `DWG To PDF.pc3`）；
  - `PlotToFile` **是异步的**：调用返回时文件还没落盘（约 20 s 后才写完），
    立刻 `GetSize` 读到 0 字节，于是被误判为失败。
  
  实现要点：`IAcadPlot` 上**没有** `PlotConfigurations` 集合（会 AttributeError），
  绘图仪只能设在 layout 上（`ActiveLayout.ConfigName`，新图默认是「无」——这才是静默
  失败的真正原因）；白线在白底 PDF 上不可见，默认套 `monochrome.ctb`；设置后立即读
  属性会撞 `RPC_E_CALL_REJECTED`，所以每步都走重试；最后轮询到文件大小稳定再报成功，
  0 字节一律算错误。
  
  实测（`Drawing31.dwg` 副本，`Model` 布局）：58 662 字节、`%PDF-`、等待 22 s，
  样例见 `docs/示例-Drawing31平面图.pdf`。工具数 26 → 28。
- 5 条新单测 `tests/test_plot_export.py`（选绘图仪优先级、异步等待、0 字节不算成功）。
- 复现脚本 `repro/pdf_export_check.py <dwg副本> <out.pdf>`。
- **门窗宽度区分模板（不需要猜宽度）** — 天正不暴露门窗宽度：`GetXData` 返回
  `[null,null]`、没有 `Width`/`Rotation` 属性、`GetBoundingBox` 把宽度和高度混在
  一起（实测 1000 宽的窗量出来是 `1000×975`，1800 宽的是 `1800×1755`）。
  所以改成"登记 + 匹配"：
  - 新模块 `opening_library.py`：`register_opening_template(handle, width, kind)`
    登记真实宽度，按图纸名分区持久化（重启 MCP 服务仍在）；
  - `build_plan` 的 `openings` 支持 `width`：命中登记宽度（±50 mm）才克隆，
    不然返回 `stage: "missing_opening_width"`，说清楚要建哪一樘、多宽、怎么登记，
    **一个都不会克隆**；
  - 没给 `width` 时退回第一个模板，但结果里标 `width_unverified` + 警告；
  - 新增工具 `register_opening_template` / `list_opening_templates`（工具数 26）。
- 实测脚本 `repro/opening_width_check.py`。实测（`Drawing31.dwg` 副本）：
  4 → 5（成品包围盒 `1000×975`）；要 1500 宽时拒绝动手，计数停在 5。
- 8 条新单测 `tests/test_opening_library.py`、6 条
  `tests/test_scene_build_openings.py`。
- **端到端串联回归** `repro/e2e_chain_check.py`：一次 `build_plan` 跑完
  walls → openings（带宽度）→ dimensions（线性 + 轴网）。实测（`Drawing31.dwg`
  副本，10 墙 / 4 门窗 / 8 条 DOTE 轴线）：
  ```
  walls 10 -> 12 · openings 4 -> 6 · TDbDimension2 7 -> 12（+1 线性 +4 轴间）
  completed_stages ["walls","openings","dimensions"] · ok true
  ```
  `--fail-openings`（要 1500 宽但只有 1000 模板）：
  ```
  walls 10 -> 12（前序保留）· openings 停在 4 · dims 不变
  completed_stages ["walls"] · stage missing_opening_width
  ```

### Added (F5)

- **`build_plan` 现在能在内部做轴网标注（F5）** — `dimensions` 里 `kind: "axis"`
  不再被跳过，改为调用裸实现 `tianzheng_runner._annotate_axis_impl`
  （不经过 `_com`，所以不会在同一个 COM 工作线程上自锁）。
- **轴网预检** — 动手前先数 `DOTE` 图层的 `LINE`：为 0 就直接报
  「请先用绘制轴网 HZZW 建轴网」，并把 `axis_dote_lines` 写进返回值，不盲发注定
  失败的 ZWBZ。轴网标注成功的条目记在 `axis_labels`（含 before/after/delta）。
- 6 条新单测 `tests/test_scene_build_axis.py`（不需要 CAD）：轴网分支、偏移、
  缺轴线预检、失败诊断、线性标注回归、混合计划。

### Verification status

单元测试 `83 passed / 74 subtests`。

**轴网标注（F5）** 真实图纸实测通过（2026-11-18，`Drawing1.dwg`，8 条 DOTE 轴线）：

```
标注前  {"LINE": 8}
标注后  {"LINE": 8, "TDBDIMENSION2": 4, "TDBAXISLABELSET": 1}
build_plan -> dimension_count 1 · axis_dote_lines 8 · axis_labels[0].counts 0 -> 1
```

复现脚本 `repro/f5_axis_check.py`（`--inspect` 只看不发命令）。

**门窗宽度区分模板** 真实图纸实测通过（2026-11-18，`Drawing31.dwg` 临时副本）：

```
A. 声明宽度 1000 + 模板 4C4(1000)  -> TDbOpening 4 -> 5，成品包围盒 1000x975
B. 要 1500 宽，模板只有 1000       -> 拒绝动手，TDbOpening 停在 5，返回"请建 1500 的窗"
```

复现脚本 `repro/opening_width_check.py <dwg副本>`。

**端到端串联回归** 实测通过（2026-11-18，`Drawing31.dwg` 副本）：

```
walls 10 -> 12 · openings 4 -> 6 · TDbDimension2 7 -> 12 · TDbAxisLabelSet 1 -> 2
中途失败时：walls 保留 +2，openings/dims 一个不动，completed_stages ["walls"]
```

复现脚本 `repro/e2e_chain_check.py <dwg副本>`（`--fail-openings` 验部分保留）。

**PDF 导出** 实测通过（2026-11-18，`Drawing31.dwg` 副本，`Model` 布局）：

```
config DWG To PDF.pc3 · plot_type extents · plot_style monochrome.ctb
58 662 字节 · 文件头 %PDF- · PlotToFile 返回后等待 22 018 ms 才落盘
```

复现脚本 `repro/pdf_export_check.py <dwg副本> <out.pdf>`。

**GUI 点选** 实测通过（2026-11-18，`Drawing31.dwg` 副本）：

```
A. click_targets -> PickfirstSelectionSet {4CF, 4D0}（2/2 命中）
B. TDimRad -> 模型空间 56 -> 57，新增 CIRCLE 1 + TDBRADIUSDIM 1
```

复现脚本 `repro/gui_select_check.py <dwg副本>`。

## [0.7.0] — 2026-11-17

**A complete, common architectural plan can now be produced from natural language.**

### Added

- **轴网标注 (axis annotation)** — `ZWBZ` is now reliable (3/3 measured):
  `起始轴线 → (必要时)是否该对象[Y] → 终止轴线 → (必要时)[Y] → 跳过排除轴线 → 回车`,
  producing `TDbAxisLabelSet`(轴号) + `TDbDimension2`(轴间尺寸).
- **尺寸标注 (dimensions)** — two working commands:
  - `TQuickDim`（快速标注）: `ALL → Enter → 尺寸线位置 → Enter` → `TDbDimension2 +2`
  - `TDimMP`（逐点标注）: `p1 → p2 → 尺寸线位置 → Enter` → `TDbDimension2 +1`
- Type aliases `TCH_AXIS_LABEL ↔ TDbAxisLabelSet`, `TCH_DIMENSION2 ↔ TDbDimension2`
  (without them axis numbers and dimensions were always counted as 0).
- Prompt-driven flow helpers and command-output probing (`winmsg.command_output_size`,
  `command_tail`) so execution can react to what AutoCAD actually prints.

### Verified end-to-end (9/9, natural language only)

```
在 0,0 画轴网                       -> LINE +8 (DOTE)
轴网标注 0,y 4800,y                 -> TDbAxisLabelSet +1
画墙 0,0 8400,0 8400,6300 0,6300    -> TDbWall +4
在 1200,0 开一个宽 1000 的门         -> TDbOpening +1
在 5000,0 开一个宽 1800 的窗         -> TDbOpening +1
在 5400,1800 到 8100,4500 画一部楼梯  -> TDbLineStair +2
搜索房间，标注位置 3000,3000          -> TDbSpace +1（自动带名称与面积）
快速标注 0,-1500                     -> TDbDimension2 +2
逐点标注 0,6300 8400,6300 4200,7800  -> TDbDimension2 +1
```

Result: axis numbers ①②③④, dimension chains, walls, door/window openings, stair and a
room label (房间 49.45m²) — visually confirmed on screen.

### Fixed (root causes of "sometimes it works")

- **Never click the drawing area to focus.** That click starts a window selection
  (`指定对角点`), so the next typed coordinate became a selection corner, and one run
  even executed `_HELP` — a modal dialog that blocks every COM call. Focus is now moved
  with `SetFocus` on the DirectX view window (no mouse event).
- **First keystroke was swallowed** after activation (`0,0` → `,0`). Typing now pauses
  and sends a harmless warm-up key first.
- **The plugin brings AutoCAD to the foreground itself** before a drawing command
  (plain foreground change, no minimise/restore flash); `T20_ALLOW_FOCUS_STEAL=0`
  disables it. Measured working even when another window was active at call time.
- **Real ESC keystrokes can collide with desktop-automation hotkeys** — cancellation now
  posts ESC as window messages instead (a computer-use plugin binding Esc to "stop"
  aborted the session twice).
- **Tianzheng prompts may only render once input arrives**, so waiting for them
  deadlocks; fixed-pace typing plus an entity-count check replaced prompt waiting.
- ZWBZ no longer loops on failure (the visible "select axis → cancel → select again"
  thrash was auto-retry; it now fails once and reports).

### Documented limitation

- **改墙厚 `TWallThick` is NOT automated.** A guessed input sequence erased all four
  walls (4 → 0), and `TDbWall` exposes no width/thickness property over COM. Walls use
  Tianzheng's configured default thickness.

## [0.4.1] — 2026-11-17

### Fixed

- **A real ESC keystroke could abort the agent's desktop session.** Cancelling a
  pending CAD command used to type a real ESC via `SendInput`. If a computer-use
  plugin binds **Esc to its own "stop" shortcut**, that keystroke is read as "user
  stopped the agent" — measured twice, and it looked exactly like the user hitting
  stop. Cancellation now posts ESC as window messages (`post_escape`), which needs
  no foreground, produces no real keystroke, and cannot trip a global hotkey; a real
  ESC is only the last resort.

### Changed

- **轴网 `HZZW` corrected back to ✅.** The earlier "conditional" verdict was wrong:
  the failing runs were being rejected by the focus guard, not by Tianzheng's
  `PC2T20` branch. With the keyboard focused, `HZZW → 请选择插入点 → (x,y)` creates
  the grid as `DOTE` lines. The `PC2T20` branch was observed once and is now
  documented as a caveat instead of being treated as the normal path.

### Verified

13/13 end-to-end — 轴网 · 闭合墙体 · 楼板 · 房间 · 柱 · 门 · 窗 · 楼梯 · 阳台 ·
天正文字 · 线 · 圆 · 统计.

## [0.4.0] — 2026-11-17

Two more Tianzheng objects become automatable, and the parser stops losing input.

### Added

- **楼板 (slab)** — `TSlab`. The command wants "一封闭的多段线或圆", so the plugin
  creates a closed polyline through COM and then answers with the typed selection
  keyword **`L`** (last).板厚 is supported; measured chain:
  `L → Enter → Enter → 厚度`.
- **房间 (room)** — `TUpdSpace`. The real command name is `TUpdSpace`: **`TSPace` does
  not exist** and AutoCAD answers "未知命令". Chain: `ALL → Enter → 标注位置点`.
- **Generic prompt-template backend** (`tianzheng_custom` + `input_template` +
  `pre_step`), so a command whose prompts interleave literal keywords with user
  values is described in the catalog instead of hardcoded in the dispatcher.
- `native_tools.draw_closed_polyline` — closed boundary creation for pick-based
  commands.

### Fixed

- **A repeated final point now closes a wall loop.** The point extractor used to
  de-duplicate, silently swallowing the closing point of
  `画墙 0,0 8000,0 8000,6000 0,6000 0,0`. The loop stayed open (3 walls instead of 4)
  and `搜索房间` then found no enclosed area. A repeated point is now translated into
  Tianzheng's `闭合(C)` option.
- `板厚` was not a recognised parameter label, so "画楼板 …，板厚 120" silently used
  the default thickness.

### Verified

12/12 end-to-end on T30天正建筑 V2.0 + AutoCAD 2022 — 墙体(闭合) · 楼板 · 房间 · 柱 ·
门 · 窗 · 楼梯 · 阳台 · 天正文字 · 线 · 圆 · 统计, producing
`TDBWALL/TDBSLAB/TDBSPACE/TDBCOLUMN/TDBOPENING/TDBLINESTAIR/TDBBALCONY/TDBTEXT`.

## [0.3.1] — 2026-11-17

### Changed

- **The plugin no longer steals the foreground.** It used to call
  `SetForegroundWindow`, and when that was refused it fell back to a
  minimise/restore cycle — which made AutoCAD jump in front of whatever the user was
  doing (in practice: it kept interrupting a running game). Focus is now only
  attempted when `T20_ALLOW_FOCUS_STEAL=1`; otherwise a run that needs typed
  coordinates is refused with an explicit "click the drawing area" message instead
  of typing into an unknown window or hanging.
- **轴网 `HZZW` reclassified from ✅ to ⚠️ conditional.** The same command takes two
  branches depending on Tianzheng's axis-data state: `请选择插入点` (works, draws
  `DOTE` axes) or `PC2T20 选择需要转化的图元` (wants an entity selection; coordinates
  are ignored). The branch cannot be chosen from the command line, so the earlier
  "verified" claim was too optimistic and has been corrected in the catalog, README
  and tests.

### Added

- `sendinput.post_escape()` — cancels a pending command by posting ESC to the window
  and all descendants. This works **without** the foreground, so recovering a stuck
  AutoCAD never disturbs the user.
- `clear_pending()` runs before every command: a half-finished interactive loop from
  an earlier run makes every later COM call fail with `RPC_E_CALL_REJECTED`, which
  used to look like "the next command silently did nothing".
- Specific failure hints for the missing-focus and `PC2T20` cases.

## [0.3.0] — 2026-11-16

Full capability pass on **T30天正建筑 V2.0 (Build250811)** + **AutoCAD 2022**, all
verified by live entity-count deltas.

### Added

- **轴网 (axis grid)** — `HZZW` needs only an insertion point and draws the axes as
  `LINE` entities on the `DOTE` layer; verification is layer-scoped so unrelated
  lines don't count.
- **柱子 (column)** — `TGColumn` from a typed insertion point → `TDbColumn`.
- **楼梯 (stair)** — `TLStair` from two typed corners → `TDbLineStair`.
- **阳台 (balcony)** — `TBalcony` from four typed boundary points → `TDbBalcony`.
- **天正文字 (Tianzheng text)** — `TText` from insertion point + content → `TDbText`.
- **`verify_layer`** — success checks can be restricted to one layer (needed for axes).
- **Stepwise execution** — post the command, wait, then type each input and ESC.
  Posting `command + inputs` in one shot silently did nothing for pick-style commands.
- **One automatic retry** with a longer settle when verification fails; success is
  still only ever reported from a real entity delta.

### Fixed

- **Canonical type matching.** COM reports `TDbColumn`/`TDbWall` while the documented
  names are `TCH_COLUMN`/`TCH_WALL`. Previously only walls had a hand-added alias, so
  real columns were reported as "0 created" while they were visibly present. Matching
  now strips the `TCH`/`TDb` variants, so every type compares correctly.
- **Per-version Tianzheng folder is read from the AutoCAD profile** instead of a
  hardcoded year map. Measured: on T30-Arch V2.0, AutoCAD 2022 uses `SYS24x64`, not
  `sys22x64`; every other `sysXXx64` folder fails with `ARXLOAD 失败`.
- **`tch.ini` decoding** — the file is GBK, so the product name used to come back as
  mojibake from a UTF-8 read.
- **Environment discovery is no longer a fixed list** — registry keys are enumerated
  and all fixed drives are scanned, so a future Tianzheng version is found too.

### Documented

- Antivirus (360 Total Security) quarantining Tianzheng's DLL-hijack loader
  (`uxtheme.dll` in the AutoCAD folder) makes **every Tianzheng ARX fail to load** and
  the UI vanish. This was the root cause of a full-day "Tianzheng is broken" episode.
- Elevation mismatch (`TGStart.exe` runs CAD elevated) blocks COM with `0x80070522`.
- `IsQuiescent`, `PostMessage(WM_KEYDOWN)` and one-shot posting are all unreliable —
  see README for the measured behaviour.

### Not automated (honest scope)

- 楼板 `TSlab` (needs boundary/room pick loop), 轴网标注 `ZWBZ` (interactive axis
  selection), 房间 `TSPace`, and 图层管理器 `TCGL` (UI-only, creates no entity).

## [0.2.0] — 2026-11-16

### Added

- **Deterministic natural-language layer**: `nl_catalog.py` is now the single
  source of truth mapping Chinese/English intents to CAD commands, verification
  entity types and typed parameters; `nl_parser.py` normalises punctuation and
  units, distinguishes query from create intent, and validates input;
  `nl_dispatch.py` executes the plan and returns structured Chinese feedback.
- **Dialog driving** (`dialog.py`): `MC` opens the native `门窗参数` dialog, which
  blocks COM entirely, so its edit fields are filled with `WM_SETTEXT` and accepted
  with `BM_CLICK` before the insertion point is typed.
- **`diagnose_environment`**: reports install roots, product/build, per-CAD version
  folders and whether `DataStore.dbf` / `tchdata.dbf` are writable (report-only; it
  never modifies the installation).
- **Per-file `DataStore.dbf` check** — the per-version `sysXXx64` copy is the one that
  actually aborts a command, so it is checked separately from the root copy.

### Fixed

- Backends that return plain data (no `ok`/`success` flag) were treated as failures,
  so successful `create_test_drawing` and entity queries reported `ok: false`.
- `verify_type` no longer falls back to the command name, which could never match an
  entity and produced guaranteed false failures.

## [0.1.0] — 2026-11-16

### Added

- First working release: the wall creation loop, proven end to end on
  **T20天正建筑 V10.0** + **AutoCAD 2022** — `run_tianzheng_command("HZQT", ...)`
  creates real `TDbWall` objects (single segment `0 → 1`, polyline `1 → 3`).
- Objective success criteria: success is reported only when the verified entity type
  actually increased; failures return the exact payload, `LASTPROMPT` and a diagnosis.
- Asynchronous dispatch via `PostCommand` + polling (because `SendCommand` deadlocks
  when Tianzheng opens a panel) and ESC termination via driver-level `SendInput`.
- Drawing ownership isolation, persisted across restarts.
- dsh bundle packaging: `package.json`, `cordis.patch.yml`, `lib/index.js`, and a
  launcher that finds or bootstraps a Python with `pywin32` + `mcp`.

[0.3.0]: https://github.com/Yzm889/TianZheng-ai-plugin/releases/tag/v0.3.0
[0.2.0]: https://github.com/Yzm889/TianZheng-ai-plugin/releases/tag/v0.2.0
[0.1.0]: https://github.com/Yzm889/TianZheng-ai-plugin/releases/tag/v0.1.0
