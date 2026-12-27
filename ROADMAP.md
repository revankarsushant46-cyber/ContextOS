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

## 3. Explain each save and each priority

- Add a Timeline entry showing why a snapshot was saved, what changed since the last version, and whether the ranking used manual values, local rules or a model. Reuse Time Machine’s key comparison.
- Add a per-resource priority lock. Display base priority, observed focus duration, visit count, applied score and fallback reason. For example, 90 seconds and two visits add seven points under the existing local rule.
- Suppress identical automatic snapshots using a stable comparison of resource keys, metadata and effective priority. Keep intentional manual checkpoints, even when identical. Process accepted jobs in FIFO order.
- Preserve the current provider boundary. Only resource kinds and numerical signals should reach optional scoring services. Never send URLs, file paths, window captions, conversations or credentials as scoring inputs.

**Acceptance test**
Disconnect the model, trigger an automatic save and verify the displayed fallback. A locked priority stays unchanged. Two equivalent automatic requests create one version. Two deliberate manual saves create two versions with increasing timestamps.

## 4. Make the college demo portable

- Add a setup check for the Windows helper, Python version, default document viewer, editor and paired extensions. Include a clean Vigilant demo reset isolated from personal workspaces.
- Export a selected workspace with relative project paths where possible. Show an export review for URLs and absolute paths. Exclude credentials, pairing keys, activity history and unselected workspaces. Import into a new workspace and confirm a replacement project root before restoring.
- Extend Restore lab with a single demonstration that connects the workspace tree, duplicate checks, undo/redo stacks, pending FIFO jobs, AVL path and heap removals. Use the real helper responses.

**Acceptance test**
Extract a fresh copy on a second Windows laptop. Import Vigilant, remap its root and compare the two demo snapshots. The difference must be one added tab and five unchanged resources. The six priorities must appear in the order 100, 90, 65, 55, 45, 30.

## Suggested demonstration

1. Save the five-resource Vigilant baseline and try adding a duplicate URL.
2. Add Release notes, undo and redo the edit, then save the second version.
3. Switch to DSA Lab and return to Vigilant through Timeline.
4. Use Time Machine to identify the extra tab. Inspect the AVL lookup and heap replay.
5. Show one unavailable file, restore the remaining entries and repair the missing file without opening duplicates.

## Release checks

Run the existing structure, helper, navigation and browser checks after each milestone. Use synthetic workspaces and mocked launches for automated tests. Confirm registered app capture, Explorer behaviour and actual desktop launches separately in an interactive Windows session. Keep the public demo limited to sample data.
