# ContextOS • Next release plan

## Goal

A student can switch from Vigilant to DSA Lab, return to an earlier version of Vigilant and recover from a moved file without relaunching everything. Keep the Python helper, browser dashboard, extension pairing and existing data structures. Each milestone ends with a test that can be shown in the college demo.

## 1. Make capture trustworthy

**Why first**
Open windows waits for every source before drawing results. File Explorer uses a single Windows Shell scan with a five-second timeout. A delay or permission problem can make a successful app scan look broken.

**Changes**
- In `web/app.js`, display Windows apps, VS Code and File Explorer independently as each response arrives. Give each source its own Refresh action. Keep selections when another source refreshes. Ignore results from a closed dialog or a previously selected workspace.
- In `desktop_capture.py`, distinguish a timeout, unavailable Windows Shell, empty folder list and unsupported virtual folder. Add a native folder chooser for paths that Windows cannot enumerate. Never guess a folder from its title.
- In `activity.py`, prefer a confirmed app ID or executable. Label a title-only match as Suggested. Group identical targets, keep WhatsApp and WhatsApp Beta separate, and avoid storing chat titles. Explain that browser and editor tabs require paired extensions.
- Run the helper from the normal Windows desktop for the live test. Use a temporary workspace for regression tests.

**Acceptance test**
Simulate a five-second Explorer delay. Select ChatGPT and WhatsApp Beta while the folder scan runs. Refresh Explorer, choose a folder manually and verify the two previous selections survive. Import again and check that no duplicate keys are added. Confirm an unrelated workspace receives no new entries.

## 2. Check a snapshot before opening it

**Why next**
The current worker logs Launch requested when the operating system accepts the request. A missing target is discovered during restoration. An unavailable PDF should be repairable without reopening the other resources.

**Changes**
- Add a read-only restore check in `contextos.py`. Accept a workspace ID and a saved timestamp. Resolve the version through the existing AVL index. Report each entry as Ready, Missing or Unverified, with a reason. Validate URLs locally without fetching them. A valid URL does not prove the page is reachable.
- In the preview, offer Locate, Skip and Restore available. A replacement belongs to a working copy until explicitly saved as a new snapshot. Preserve the historical version and keep the original priority.
- Keep max-heap ordering and saved-position tie breaking. Record launched, skipped and failed requests separately. Allow retry of failed entries alone and cancellation of pending requests. Do not close existing applications.
- When an exact version is unavailable, offer the newest available version with its timestamp and resource count. Require a deliberate choice before switching.

**Acceptance test**
Move the demo PDF in a temporary copy. Preview must open zero apps, flag one missing resource and leave the historical version intact. Restore the four available entries, locate the PDF and retry just that one. Verify the saved paths of the original snapshot remain unchanged.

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
