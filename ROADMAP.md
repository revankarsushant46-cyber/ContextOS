# ContextOS • Next release plan

## Offline recovery milestone

The local build can preserve selected files and a public page reader copy, verify and recover versions after a restart, and limit unpinned screenshot storage. See the [offline recovery demo](README.md#offline-recovery-demo). The milestones below track capture reliability, validation of original locations, smart saves and portability.

## Goal

A student can switch from Vigilant to DSA Lab, return to an earlier version of Vigilant and recover from a moved file without relaunching everything. Keep the Python helper, browser dashboard, extension pairing and existing data structures. Each milestone ends with a test that can be shown in the college demo.

## 1. Independent capture scans • implemented

Windows apps, paired editor files and Explorer folders load independently. Refresh a single source without clearing the other choices. Title-only matches are marked as suggestions. Use **Choose folder** if Explorer times out, returns a virtual folder or denies access.

The capture UI test simulates a five-second Explorer delay, checks that apps remain selectable, adds a folder with a mocked native picker and confirms duplicate imports leave a second workspace untouched.

## 2. Restore checks and retry • implemented

Preview uses the AVL lookup and reports Ready, Missing or Unverified in heap order. Users can skip missing items, stop pending launches and retry failures without reopening successful items. Recovery uses the original timestamp and offline mode.

**Locate replacement** repairs missing paths in the working copy with undo and redo. **Open working copy** launches just the replacement. The old snapshot remains unchanged. If a requested timestamp is unavailable, the dashboard asks before switching to a specific newer version.

Run `python tests/verify_relink.py` and `python tests/verify_relink_ui.py` to check the repair flow, including rollback, history preservation and confirmation when another save arrives.

## 3. Explain each save and each priority • implemented

- Timeline shows why a snapshot was saved, what changed since the last version, and whether the ranking used manual values, local rules or a model. It uses the same comparison as Time Machine.
- Edit a resource to lock its priority. Timeline and Inspect show the ranking method, base score, focus duration, visits and final score for ranked resources. For example, 90 seconds and two visits add seven points under the local rule.
- Identical consecutive automatic saves reuse a checkpoint. The FIFO worker compares resource metadata, scores, ranking method and offline copies. Manual checkpoints remain separate.
- Optional models receive only the resource kind and numeric signals for unlocked items.

**Acceptance test**
Run `python -B tests/verify_smart_history.py` to simulate a disconnected model and check fallback. A locked priority stays unchanged. Two equivalent automatic requests create one version. Two deliberate manual saves create two versions with increasing timestamps.

## 4. Make the college demo portable • implemented

- **Setup & demo** (`setup-check` and `reset-demo`) checks the local helper, Python version, workspace store, default PDF viewer, VS Code editor, terminal app, bundled demo files, web capture runtime, paired extensions, and vault encryption support without exposing secrets. **Reset Vigilant demo** creates or resets an isolated `Vigilant Demo` workspace while leaving personal workspaces untouched.
- **Portable workspace transfer** (`export-workspace-preview`, `import-workspace-preview`, `import-workspace`) exports a selected workspace as `.ctxws.json` with relative project paths where possible, flags external URLs and device-specific absolute paths for review, and strictly excludes credentials, pairing keys, activity history, vault blobs, and unselected workspaces. Importing requires confirming a replacement project root before restoring.
- **Unified Restore lab** (`lab-state`) connects the live workspace tree, hash-table duplicate checks (with an interactive read-only probe), undo/redo stacks, FIFO save queue, AVL lookup path & tree height, and animated max-heap removals from real helper responses—even on empty-snapshot workspaces.

**Acceptance test**
Run `python -B tests/verify_portable.py` to verify setup diagnostics (no pairing-key leak), isolated demo reset, `.ctxws.json` export secret exclusion, path-traversal rejection, relocated root import, Time Machine diff (`1` added tab, `5` unchanged resources), exact priority ordering (`100, 90, 65, 55, 45, 30`), and unified lab responses.

See [Use cases & product roadmap](docs/USE_CASES_AND_PRODUCT_ROADMAP.md) for real-world application mapping and the phased plan to evolve ContextOS into a full-fledged product.

## Suggested demonstration

1. Save the five-resource Vigilant baseline and try adding a duplicate URL.
2. Add Release notes, undo and redo the edit, then save the second version.
3. Switch to DSA Lab and return to Vigilant through Timeline.
4. Use Time Machine to identify the extra tab. Inspect the AVL lookup and heap replay.
5. Show one unavailable file, restore the remaining entries and repair the missing file without opening duplicates.

## Release checks

Run the existing structure, helper, navigation and browser checks after each milestone. Use synthetic workspaces and mocked launches for automated tests. Confirm registered app capture, Explorer behaviour and actual desktop launches separately in an interactive Windows session. Keep the public demo limited to sample data.
