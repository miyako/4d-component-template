# 4D app-flow findings: windows, dialogs, catalog indexes

Field notes from fixing and extending a FileMaker → 4D 21 R5 port
(`miyako/FMP_Reservation`, a reservation/reception app) — measured with
`tool4d` 21 R5 BETA (100227) on macOS arm64. These are generic project-mode
lessons that complement the component rules in [AGENTS.md](AGENTS.md) and
the sibling project-findings notes; every item below was an actual defect or
limitation hit while auditing the port, not a hypothetical.

## Startup and window flow

- **A non-blocking `DIALOG(form; data; *)` in the startup method makes the
  code after it dead.** `DIALOG` with `*` returns immediately while the form
  stays open, so an `$data.action` flag the form sets later is never read and
  the app can never advance to the next screen — the "start" button appeared
  to do nothing. The launcher/home dialog must be **blocking**; only the
  persistent board stays non-blocking:

  ```4d
  $win:=Open form window("home")
  DIALOG("home"; $data)        // blocks until accept/cancel
  CLOSE WINDOW($win)           // safe even if the user closed the window
  If ($data.action="start")
      Recep_OpenBoard         // Open form window + DIALOG(...; *)
  End if
  ```

- **`CLOSE WINDOW` on an already-closed window is a no-op, not an error**
  (measured on 21 R5 BETA). The documented "close the window after a blocking
  `DIALOG`" pattern is safe even when the user closed the window first, so no
  extra guard is needed there.

- **Match singleton windows by title, but set the title yourself.**
  `Get window title` returns the form's `windowTitle` in the GUI, yet an
  explicit `SET WINDOW TITLE("Manage"; $win)` right after `Open form window`
  makes the match deterministic across environments. When the window already
  exists, `CALL FORM($win; Formula(RefreshMethod))` **before**
  `BRING TO FRONT`, or a reused window shows stale data.

- **`CALL FORM` to a closed window errors.** Keep the caller's window
  reference in the callee's form data (`$data.recepWin`) and guard every
  callback with a `WINDOW LIST` membership check first:

  ```4d
  // App_WindowExists
  ARRAY LONGINT($wins; 0)
  WINDOW LIST($wins)
  For ($i; 1; Size of array($wins))
      If ($wins{$i}=$win) $exists:=True End if
  End for
  ```

- **Mutations in one window do not reach sibling windows.** When the board
  issued a ticket, an already-open manage window kept a stale queue until
  something else refreshed it. Notify explicitly: scan `WINDOW LIST` for the
  other window's title and `CALL FORM` its refresh method. Symmetrically,
  when a refresh rebuilds a bound collection (`Form.rows:=…`), re-assign
  `Form.selected` to the matching new row or the user's selection silently
  disappears.

## Catalog

- **A `<primary_key>` without a matching `<index>` makes 4D delete the PK
  index.** A catalog that declares `<primary_key>` but no
  `<index kind="regular" unique_keys="true" type="7">` for the PK field opens
  fine, then the data-file update logs
  `IndexManager Index on <Table>.<field> has been deleted` and drops the
  index the engine had auto-created — `ds.Table.get(id)` and relations lose
  their index silently. Ship an explicit PK index for every table (UUID
  scheme: `C` + table id + field id, zero-padded to 32 hex chars).

- **Make business-key indexes unique when duplicates are meaningless.** A
  queue number stored under a plain B-tree allowed silent duplicates;
  `unique_keys="true"` turns a would-be corrupt row into a loud `save()`
  failure. Safe to tighten on an empty or already-clean table — the index
  rebuilds on the next data-file open.

## ORDA and values

- **EntitySelection order is undefined without `orderBy`.** `.last()` on
  `ds.Table.all()` returns whatever storage order happens to be; use
  `orderBy(…)` or compute the maximum explicitly.

- **Zero-padded numeric text breaks ordering at the width boundary.**
  `String(n; "000")` sorts correctly only while every value has the same
  width — `"999" > "1000"` lexicographically, so `orderBy`/`first()`/`last()`
  on the text column misbehaves once a 4-digit value appears. Scan
  `Num(field)` for the numeric maximum instead of trusting text order.

- **`Num()` coerces silently.** `Num("abc")` and `Num("")` both return `0`; a
  non-numeric or blank Text value becomes a valid-looking number. Validate
  before converting when `0` is a meaningful value.

## Compile gate catches what the LSP misses

- **Using a variable with no `var` declaration passes LSP `validate` and
  interpreted runs, but fails `Compile project`** with
  `The variable $X has not been explicitly declared`. A headless test that
  assigned `$entity:=…` without `var $entity : 4D.Entity` ran fine until the
  compiled-mode gate went red. Keep the `Compile project` step in the
  verification sequence — it is the only check that sees this class of error.

## tool4d window limitations (measured, 21 R5 BETA 100227)

- `WINDOW LIST` returns an **empty array** even after `Open form window`,
  `Get window title` returns `""` for every window, and `DIALOG` **without**
  `*` returns without waiting for input. tool4d processes the window commands
  (they appear in `tool4d.HDLS` logs) but does not host real OS windows, so
  **window-title singleton guards, `BRING TO FRONT`, cross-window `CALL FORM`
  and blocking-dialog return values cannot be verified under tool4d**.
  Exercise them in the full 4D app, or keep headless suites on the logic
  layer (`Recep_*`, `ds` queries) and treat window choreography as
  review-only.

## Verification performed for these notes

- LSP `validate`: 0 diagnostics on every changed `.4dm`.
- `catalog.4DCatalog`: xmllint `--dtdvalid` clean; IndexManager log switched
  from `Index … has been deleted` to `Index … built` for both PKs.
- Form gates: `boon` schema OK on all 5 forms; `check_object_methods.py`,
  `check_documented_rules.py`, `form_audit.py`, `form_layout_calc.py` clean.
- `Test_Headless` (tool4d, real `.4DD`): 7/7 PASS.
- `compileTest` → `Compile project({targets:["arm64_macOS_lib";
  "x86_64_generic"]})`: `success: true`, `errors: []`.
- Not verified: real-GUI click-through of the startup transition (tool4d has
  no OS windows — see above).
