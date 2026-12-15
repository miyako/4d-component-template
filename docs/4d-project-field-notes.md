# Field notes: agent findings from a real 4D project port

Generic, verified findings from a second review pass on a 4D 21 R5
project-mode application (a FileMaker `.fmp12` sample ported to ORDA +
project forms, ~65 `.4dm` methods, 6 forms). Every item below was
reproduced on tool4d 21R5 (build 100227) or observed in the runtime, not
inferred from documentation. Earlier generic lessons from the same port
live in the miyako/skills issue tracker; this file keeps the ones that
are useful to *any* agent or developer touching `.4dm`/`.4DForm`/
`.4DCatalog` sources — including inside a component's embedded project.

The meta-lesson up front: **`validate`, `check-syntax` and
`Compile project` all passed while two real runtime bugs were live** —
a method writing attributes its table did not have, and `"null"` text
rendered into every formatted column fed by a Null value. Syntax green
is necessary, not sufficient.

## Null is the default bug farm

* `String($n; "###,###,##0")` on a **Null** value returns the literal
  text `"null"`, not `""` — verified by probe. Any formatted display
  column fed by a nullable Real/Integer attribute (payments, fees,
  counts) needs a guard or a `_Fmt_num`-style helper first. The same
  applies to `String(Null)` → `"null"`.
* `+` concatenation with a Null operand raises error 15. Build label
  text field-by-field through a `_Fmt_text` coalescer, not one long
  `$a+$b+$c` chain over entity attributes.
* A Null **entity relation** is more forgiving than a Null **value**:
  `$member.plan.planName` on a plan-less member evaluated to `""` in the
  probe, while `$fee.paidAmount` (Null Real) formatted as `"null"`.
  Do not generalize one measurement to the other — probe both shapes.
* JSON `null` (e.g. from `fmp2json`-style extraction or `JSON Parse`)
  lands in ORDA attributes as real Nulls. Seed/import code that assigns
  `$e.field:=$row.field` verbatim inherits every Null downstream; the
  display layer is where it detonates.

## Schema drift is invisible until runtime

* Assigning an attribute an ORDA entity does not have raises
  `-10729 Unknown member method` — **at run time only**. A form method
  writing `createdStamp`/`modifiedStamp` to a table whose catalog has no
  such fields compiled clean, passed `check-syntax`, passed
  `Compile project`, and would have failed on the first user save. When
  a save "mysteriously" fails in the GUI but tests are green, diff the
  attributes the method writes against the catalog — the compiler will
  not do it for you.
* The inverse fix is a judgment call: drop the writes, or add the
  missing fields. Adding `createdStamp`/`modifiedStamp` (type 8) to the
  table was chosen here to keep the audit trail consistent with sibling
  tables.

## `.4DForm` JSON: unknown keys are silently ignored

* `"droppable": true` on an input is not a property — the schema has
  `"dropping": "none" | "automatic" | "custom"`, and automatic
  drag & drop (including picture drops into picture inputs) needs **no**
  opt-in at all. boon/schema validation passes either way, so dead keys
  accumulate unnoticed. When a form "feature" does not work, check the
  property name against the object reference before assuming the
  runtime is broken.
* `pages[0]` with `"objects": {}` is the **always-visible** page, not an
  empty first page — index 0 renders on every page. Do not "fix" it by
  deleting the entry; `pages` needs at least two entries.
* Object methods (form buttons) are the least-tested code in a project:
  headless `FORM LOAD` exercises structure, never the click path. Keep
  write logic in project methods the test suite can call, or accept
  that UI-only paths (CONFIRM dialogs, `Select document`) stay
  unverified until a GUI run.

## Text normalization bites at the print boundary

* FileMaker/JSON-sourced text mixes CR, LF and CRLF. A single-line
  print input fed by `Replace string($x; Char(Carriage return); " / ")`
  still carries `Char(10)` through. Flatten **both** before display.
* `markerHeader`/`markerBody` and one `Print form(form; formData)` per
  sheet remain the reliable classic-engine pattern (see the skills
  issue for the zero-page-job failure modes).

## Derived data goes stale at dialog boundaries

* A non-blocking `DIALOG(...; *)` returns control to the caller *after*
  the user edits. Every list/summary built from mutable data must be
  rebuilt at **each** return point (button, double-click, delete), not
  just on load — plan member counts computed on launcher load were stale
  after any member edit until the form was reopened.
* Guard the open path too: `ds.Table.get($id)` returns Null for a record
  deleted between list refresh and dialog open; degrade to a new record
  or assert, never let `Form.entity.attr` run on Null.

## Cheap runtime oracle

When syntax checks cannot settle a semantic question (does
`String(Null;fmt)` return `"null"`? does an unknown entity attribute
raise?), add a temporary `_Probe.4dm` project method, run it headless —

```sh
tool4d --project Project/App.4DProject \
  --data /tmp/probe.4DD --create-data \
  --startup-method=_Probe --skip-onstartup
```

— then delete it. A fresh `--create-data` file plus `LOG EVENT` output
answers in one run what documentation arguments cannot.
