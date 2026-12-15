# 4D project-mode findings and tips

Experiences from porting a FileMaker sample to a native 4D 21 R5 project and
verifying it headlessly with `tool4d` (measured on build 100233, macOS arm64).
Most of these are compiler, linker or runtime behaviours that an LSP pass does
not catch. They are generic 4D project-mode lessons; the CLI-component rules in
[AGENTS.md](AGENTS.md) remain authoritative for this template.

## Data and ORDA

- **`Dataclass.fromCollection()` returns an EntitySelection, not a status
  object.** Reading `.success` raises ORDA error 1500. Check `.length` against
  the input collection instead and log shortfalls per record:

  ```4d
  var $sel : cs.StudentsSelection
  $sel:=ds.Students.fromCollection($seed.Students)
  If ($sel.length#$seed.Students.length)
      // report partial import
  End if
  ```

- **Assign `Generate UUID` explicitly for every new entity that has a uuid
  column.** ORDA will happily save a new entity with an empty uuid. Add a unique
  B-tree index on the `uuid` field in `catalog.4DCatalog` as a safety net (type
  1 = regular B-tree, `unique_keys="true"`):

  ```xml
  <index kind="regular" unique_keys="true" uuid="C0010002000000000000000000000000" type="1">
      <field_ref uuid="F0010002000000000000000000000000" name="uuid">
          <table_ref uuid="A0010000000000000000000000000000" name="Students"/>
      </field_ref>
  </index>
  ```

- **Use `===` for exact string matching in ORDA queries.** `=` is linguistic /
  case-insensitive; master-data duplicate checks and drop-down name lookups
  should use `query("name === :1"; $name)` and compare the result to `Null`
  before `.drop()`.

- **`For each` over an Object iterates property names**, not values. This is
  convenient for building maps, but a `For each ($row; $object)` loop will hand
  you keys where you expected records.

- **Guard null entities before dereferencing.** `.first()` returns `Null` when
  nothing matches; `.drop()` on `Null` raises an error. Test `If ($e#Null)`
  before reading fields, dropping, or calling a method typed with an entity
  class. Detail forms should also tolerate being opened without `Form.uuid`
  (`Value type(Form.uuid)=Is text` before passing it into `query()`).

- **Treat blank text and `0` as different states.** In an ORDA Text column `""`
  survives round-trips while `Null` in an enterable list box is awkward;
  `Num("")` silently becomes `0` on save. Trim and check for blank before
  converting if blank means "no row" and `0` is a valid value.

## Variables, expressions and the compiler

- **`#DECLARE` needs an explicit return type** when the method returns a value:
  `#DECLARE($results : Object)` for no return, `#DECLARE : Boolean` or
  `#DECLARE($rows : Collection) : Collection` for a return. Without it, the
  compiler reports `$0 has not been explicitly declared` at `return` and every
  assignment of a call result becomes `Cannot make an assignment with those
  types`.

- **A local variable declared once in a method keeps its value across loop
  iterations.** Reset accumulators and temporary strings at the top of each
  pass; a drop-down or detail loop can otherwise read the previous row's value.

- **`Value type` on a typed local is not `Is real`.** An object property holding
  a numeric index reports `Is real`, but copying it into `var $i : Integer`
  changes the answer. Test the original object property (or accept `Is real`,
  `Is integer` and `Is longint`) before converting:

  ```4d
  var $idx : Variant
  $idx:=Form.testPick.index
  If ((Value type($idx)#Is real) & (Value type($idx)#Is integer) & (Value type($idx)#Is longint))
      return
  End if
  var $i : Integer
  $i:=$idx
  ```

- **`=` binds tighter than `+`.** `If ($a=$b+"　"+$c)` is parsed as
  `($a=$b)+"　"+$c` and fails with error 15 ("operation not compatible with the
  two arguments"). Build the expected string in a Text variable first, then
  compare.

- **4D Boolean expressions do not reliably short-circuit type-sensitive
  operations.** Validate the type of an argument in one `If` before comparing
  or using it in the next; do not combine `OB Instance of` / numeric comparisons
  with `|` or `&` shortcuts.

- **`CONFIRM` returns nothing.** `If (CONFIRM(...))` can pass the LSP and then
  fail compiled mode with "The argument of an IF statement must be a boolean".
  Call `CONFIRM(...)` as a statement and test the `OK` variable (`If (OK=1)`).

- **`OPEN URL` does nothing, silently, for non-ASCII POSIX file paths.** A PDF
  named `成績表_05023.pdf` never opens, though ASCII paths work. Hand files to
  the OS opener with `4D.SystemWorker.new` (`/usr/bin/open "<posix path>"` on
  macOS, `cmd /c start "" "<path>"` on Windows) and check the worker result.

- **Weekday calculation without locale surprises:** `Day number($date)` returns
  a deterministic value with Sunday = 1; index a Sunday-first weekday collection
  (`Day number($d)-1`) instead of relying on display formatting. Format dates
  explicitly with `String(Year of($d); "0000")` rather than parsing localized
  date strings.

## Forms, dialogs and printing

- **Do not write to `Form` from methods that can run headlessly outside a form
  window.** Assigning `Form.statusText` in a startup/acceptance method raises
  `-10701 Undefined Object`. Keep `Form` writes in UI callers, or wrap tests
  with `FORM LOAD("FormName")` … `FORM UNLOAD` (no argument for `FORM UNLOAD`).

- **Non-blocking `DIALOG(...; *)` windows close themselves on `ACCEPT`/`CANCEL`.**
  Calling `CLOSE WINDOW(Current form window)` in a button method for such a
  dialog raises an error. Close them through the standard dialog buttons only.

- **Form and object methods are only wired through the form JSON.** A file at
  `Forms/<Form>/method.4dm` is dead code unless `"method": "method.4dm"` is set
  in the `.4DForm`. Object methods need
  `"method": "ObjectMethods/<Object>.4dm"` **and** an `"events"` array.

- **`Print form` emits `On Printing Detail` only, never `On Load`.** A printer
  form method should handle `On Printing Detail`. Without `markerHeader` /
  `markerBody` markers the detail area is zero-height and the output is blank
  pages with a valid MediaBox; keep the printer form narrower and shorter than
  the paper (for example 595×760 pt for A4, edges ≤ 577 pt) so print margins do
  not clip it.

- **Let CSS own control heights.** Give buttons a class (`"class": "btn"`) and
  omit `height` in the form JSON; a JSON height overrides the stylesheet and can
  mix square and rounded controls in Liquid Glass themes. Use
  `"stroke": "automatic"` for body text so it stays legible in dark mode, and
  fixed colors only on fixed-color bands.

- **Headless form screenshots differ from the running app.** `FORM SCREENSHOT`
  with only a form name does not resolve stylesheets; `FORM LOAD` first applies
  them. `tool4d` reports the Liquid Glass theme but its off-screen compositor
  renders buttons without labels, and `SVG EXPORT TO PICTURE` yields a valid
  SVG-format picture whose `PICTURE PROPERTIES` report 0×0 because rasterization
  happens at display time. Assert the picture format, not pixel dimensions, in
  headless tests; verify labels and layout in the full GUI.

- **Validate generated `.4DForm` files before running them.** Schema validation,
  object-method wiring checks, documented-rule checks and layout overlap
  calculations catch broken bindings and geometry independently of 4D. When
  regenerating forms from a script, confirm the script preserves values that
  are not generated (for example `menuBar`) and diff the JSON rather than
  trusting a clean rewrite.

## `tool4d` headless runs and compile gate

- **Run the compile gate with `MESSAGES OFF`.** `Compile project` can pop a
  progress dialog that aborts `tool4d`. A working pattern:

  ```4d
  MESSAGES OFF
  var $r : Object
  $r:=Compile project({targets: ["arm64_macOS_lib"; "x86_64_generic"]})
  File("/PACKAGE/compile.json").setText(JSON Stringify($r; *))
  QUIT 4D
  ```

  Treat compiler errors or a missing result as failure even if `tool4d` exits 0.
  The LSP passing a file is not a substitute for a compiled-mode pass; type and
  `If`-condition errors can appear only at compile time.

- **Capture test errors narrowly and restore the handler.** Install one
  `ON ERR CALL` trap that increments a shared error counter, and let each test
  compare the counter delta; one trapped error then fails one test instead of
  aborting the suite. Keep shared scalar state in `Storage` (for example
  `Storage.err.count`): a process variable shared between caller and error
  handler produces a redefinition error (520.19) in compiled mode, and `Storage`
  accepts only shared objects, not scalars (`-10727`).

- **Verify JSON → ORDA date typing explicitly.** ISO date strings parsed from
  JSON can arrive as dates or text depending on context; pin
  `Value type($entity.date)=Is date` in an acceptance test so a silent
  text-typed regression cannot pass.

- **A whole-project compile marker is worth keeping in the test plan.** LSP
  validation checks syntax and declarations, while the real compiler catches
  compiled-only rules, `#DECLARE` return typing, `If` argument types and
  expression precedence. Run both gates from the same source revision.

## Practical verification sequence

1. Run the LSP validation on changed methods with an absolute project path.
2. Run schema, wiring and layout checks on changed `.4DForm` files and DTD
   validation on `catalog.4DCatalog`.
3. Run the headless acceptance suite (`tool4d --project … --skip-onstartup
   --startup-method Test_all`) and inspect the result JSON for per-test pass/fail.
4. Run the headless `Compile project` gate and confirm `success: true` with an
   empty error list.
5. For printing or file-opening features, verify the actual artifact (PDF text
   content/size, opened file) rather than only the method return value.
