# 4D project-mode UI, runtime and tooling notes

Practical findings from porting a FileMaker sample application to a 4D 21 R5
project (project forms, ORDA, headless tests). Everything below was reproduced
with `tool4d` 21 R5 or observed in a real `4D.app` run. These are the traps
that static validation, `fourdform` previews and a green compile do not catch.

## Timers, numbers and IDs

* `SET TIMER` takes **ticks**, not seconds (60 ticks = 1 second). `SET TIMER(5)`
  fires roughly every 1/12 second; use `SET TIMER(60*5)` for a 5-second refresh.
* `String(number; "000")` does not widen on overflow: `String(1001; "000")`
  returns `"<<<"`. Zero-pad manually with a short `While (Length($s)<width)`
  loop, and sort padded ticket numbers numerically:
  `$rows.orderByMethod(Formula(Num($1.value.number)<Num($1.value2.number)))`.
  String order puts `"1000"` before `"999"`.
* `Generate UUID` returns **32 uppercase hex characters without hyphens**.
  Do not assert or store it as a 36-character canonical UUID string.
* `Char()` accepts 0..255 only; `Char(12288)` raises error 15 at runtime. Embed
  non-Latin-1 literals (for example U+3000) directly in source strings. In
  4D 21 source literals, `"\n"` does produce `Char(Line feed)`.

## Booleans, windows and ORDA results

* `&` and `|` evaluate **both** operands. Use `&&` when the right side depends
  on a guard from the left side, for example
  `(Value type(Form.recepWin)=Is real) && App_WindowExists(Form.recepWin)`
  before `CALL FORM`. The same pattern applies to ORDA save checks: verify
  `$result.success` before touching other result properties.
* ORDA `.save()` returns an object whose `errorMessage` can be Null. Building a
  log line with `String($result.errorMessage)` or concatenating a Null message
  can itself raise error 15; log `String($result.errorCode)` only, and format
  booleans explicitly (`Choose($flag; "1"; "0")`).
* Number allocation can race: wrap save in a small retry loop that recomputes
  the next number after a unique-index conflict, and propagate a failed issue
  instead of treating `""` as a valid number.

## Listbox data sources keep no selection state

Replacing a listbox collection data source (`Form.rows:=$stats.rows`) clears
the visible highlight even when the new collection contains an equivalent
object. Re-select explicitly after every rebuild:

1. Remember the selected record's stable ID before rebuilding.
2. Rebuild `Form.rows` and re-find the object to restore `Form.selected`.
3. Guard with `Current form window#0`, then call
   `LISTBOX SELECT ROW(*; "lbQueue"; $rowPos; lk replace selection)`.
   To clear a stale selection, call row `0` with `lk remove from selection`.
4. When a second window changed the data (for example a reception window
   issuing a new ticket), refresh that window with `CALL FORM` rather than
   assuming it will reload by itself.

## Verify forms in real 4D, not only static preview

* `customBackgroundPicture` on a `style:"custom"` button rendered cropped and
  offset in real 4D even though the `fourdform` static preview looked correct.
  A static `picture` object with `"pictureFormat":"scaled"` plus an overlaid
  invisible `button` (`"display":false`, `"focusable":false`, same rect,
  `onClick` method) rendered reliably and kept the click target.
* Validate new/changed forms with the real capture chain
  (`dialog_screenshot_with_data` + `FORM SCREENSHOT`) before trusting a layout.
  On macOS the returned capture can be 1300×740 with an alpha bounding box of
  1280×720, clipping the form's bottom 40 px; do not misdiagnose that crop as
  a layout regression.
* Headless `FORM LOAD` for every form is a cheap structural acceptance check,
  and object methods need to be exercised through project methods or a real
  GUI click path — `FORM LOAD` never runs button code.

## FileMaker seed fidelity and test data

* Dump the original `.fmp12` with `fmp2json` and copy seed values verbatim,
  including multi-line comments, `\n` line breaks and trailing full-width
  spaces. Trimming or re-typing strings during a port silently changes UI text.
* Seeding only runs when the settings table is empty, so changes to seed data
  are invisible on an existing `Data/` file. Re-run tests with a fresh
  `--create-data` directory (remove old `Data` first) and assert seed content
  in a test.

## Tooling checks and unintended diffs

* `tool4d-lsp-stdio validate` is sensitive to path anchoring in projects with
  nested `.ref`/`.4DProject` layouts: pass an absolute `--project` and absolute
  `.4dm` paths, otherwise it reports "file not found". A clean validate result
  (0 diagnostics) is still only syntax-level.
* Launching the real `4D.app` GUI can rewrite `catalog.4DCatalog` (indentation,
  collation locale, UUID encoding) and `catalog_editor.json` even without
  intentional catalog edits. Check `git status` after GUI runs and revert those
  normalized files before committing; validate the catalog and object-method
  bindings separately with `xmllint`/`boon`/`check_object_methods`.
