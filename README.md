<div align="center">

<img src="web/favicon.svg" alt="ContextOS" width="72" />

# ContextOS

**Capture your workspace. Return to where you left off.**

A local, data-structure-driven workspace snapshot and restore assistant.

`Python 3.11+` · `JavaScript` · `Windows / macOS beta` · `Local-first`

[Download](#download-and-run) · [Offline recovery](#offline-recovery-demo) · [Restore controls](#check-and-control-a-restore) · [Data structures](#data-structures) · [Tests](#run-the-checks-on-windows)

</div>

---

ContextOS saves a project’s folders, browser tabs, documents and terminal working directories in a timestamped snapshot. Time Machine compares snapshots. The local helper reopens resources in priority order.

## Workspace at a glance

- **Capture:** Save selected project resources, optionally import eligible browser tabs or editor file paths, and use activity signals for suggested restore priorities.
- **Time Machine:** Compare snapshots to see added, removed or changed resources, including archived content changes.
- **Restore:** Preview resources, then open them in heap order; retry failed work without reopening already successful entries.
- **Offline vault:** Preserve selected files and public-page text copies with deduplication, size limits and recovery to a separate path.
- **Restore lab:** Step through AVL timestamp lookup, heap ordering and the data structures behind the workspace model.

```text
Browser dashboard ─── loopback HTTP ─── Python helper
      │                                     │
 Workspace working copy              Snapshot queue + AVL index
      │                                     │
 Diff / restore preview              Priority heap → OS launch
                                            │
                              Optional deduplicated local vault
```

**Privacy boundary:** the desktop saves data locally. Vault copy encryption is opt-in. Optional ranking sends only resource types and numeric priority/activity features, not document contents or browsing history. It is not a general backup of unsaved application state.

## Offline recovery and smart saves

In **Edit resource**, enable **Lock this priority** to keep your assigned score. Locked resources are excluded from model requests. **Timeline** shows the save trigger, ranking method and changes since the previous snapshot. **Inspect** shows the base and applied priorities, recent focus time and visits for scored resources.

Consecutive successful automatic saves reuse the previous automatic checkpoint when the resources, order, effective scores, ranking method and archived file hashes match. Activity counters alone do not create a version. A manual save always creates a new checkpoint.

Use **Timeline → Offline → Teleport offline** to load an archived snapshot into the working copy and reopen its saved copies in priority order. Live URLs without archives are skipped. Unarchived desktop resources still need their original paths. External applications can use their own network connections.

## Project recovery and transfer

The 2.1 portable packages include vault encryption support. For a source checkout, install the optional dependency from the repository root and restart the helper. On macOS use `python3`.

```shell
python -m pip install --only-binary=:all: --target .vault-deps "cryptography>=48,<52"
```

1. Add a VS Code project or a Finder/File Explorer folder. Under **Save snapshot → Project folder**, select one folder. Only explicitly selected manual snapshots include a folder tree. Automatic backups still watch selected individual files.
2. Save twice, changing a file between saves. ContextOS scans each tree and stores distinct file contents by SHA-256. Identical files share storage across snapshots. This is file-level deduplication. A changed file gets a whole new copy.
3. Choose **Offline recovery → Versions**, select a relative file path and save an older version. **Save copy** on the folder restores the entire saved tree into a new directory. **Teleport offline** can also open a terminal and editor tabs at their recovered paths. Explicitly archived individual files get their own independent copies.
4. Choose **Protect vault** in the sidebar to encrypt existing and future stored blobs with a passphrase. Keep an independent backup and store the passphrase safely. There is no reset. Encryption is optional and applies across all workspaces. Restarting locks the vault. Unlock it to resume automatic file copies. The implementation uses Fernet and a password-derived key. Metadata including names, paths and content hashes, temporary staging files, originals and restored copies remain outside vault encryption. Conversion needs free disk space. It does not securely erase old disk blocks.
5. Choose **Offline recovery → Export offline copies**. Use a separate transfer passphrase. Move the resulting .ctxpack file to a trusted second device. In **New workspace → Import offline copies**, pick the file, enter a new name and supply the passphrase. Import creates a separate workspace, saves the archive and writes readable copies under Recovered. No apps launch on import. Review files before trusting a project in your editor.
6. For cursor restoration, install the updated **ContextOS Capture 1.1.0** VSIX and pair the local VS Code extension. Save individual editor tabs while visible. ContextOS can restore their last reported line and column. On Mac the standard VS Code app path is required for cursor positioning. Window geometry, hidden cursors, unsaved edits and running processes are outside the capture.

**Limits.** One folder per manual save, up to 3,000 entries, 256 MiB total and 64 MiB per file. Folder recovery keeps file contents and empty directories. It skips links, Git history, common credential names, virtual environments and node_modules. Permissions, ownership and timestamps are not preserved. Exclusions cannot identify every secret embedded in a file. Review the project before archiving it. Transfer contains the selected snapshot’s primary copies, including webpage reader PDFs, resource names, priorities and relative editor or terminal links. It excludes other snapshots, live URLs as launch targets, application executables as launch targets, activity, pairing and account settings. Files themselves may contain private data or URLs. Use at most 256 MiB of archived content per transfer.

**Optional webpage layout.** When saving a public page, tick **Also save a layout PDF**. The worker attempts a separate static print with up to 12 same-host stylesheets or images, 3 MiB each and 12 MiB total. No signed-in session or site JavaScript runs. Styles, interactive elements and dynamic data may be missing. The reader formats stay available when layout capture fails.

## Optional PostgreSQL service

The [catalog setup and deployment guide](service/README.md) describes the local development database, tenant-scoped API and GitHub delivery pipeline. The desktop helper keeps its local files and works without PostgreSQL. Sending a snapshot summary requires an explicit command. File contents, private paths, tab URLs, pairing keys and NVIDIA credentials are excluded.

NVIDIA environment keys are consumed at startup so restored programs do not inherit them from ContextOS. Windows users can remove a saved credential in **Smart saves**. Removing a credential does not revoke it at the provider. Use the provider dashboard to revoke a compromised key.

## Download and run

| Computer | Portable ZIP | After extraction |
| --- | --- | --- |
| macOS · Apple silicon and Intel | [Download for Mac](https://github.com/revankarsushant46-cyber/ContextOS/releases/download/v2.1.0-beta.1/ContextOS-macOS.zip) | In Finder, double-click **Start ContextOS.command** |
| Windows x64 | [Download for Windows](https://github.com/revankarsushant46-cyber/ContextOS/releases/download/v2.1.0-beta.1/ContextOS-Windows-x64.zip) | Choose **Extract All**, then double-click **Start ContextOS.cmd** |

Use the ZIP for your computer. Both include Python and Playwright. GitHub’s **Code → Download ZIP** contains source only. These are unsigned test builds. The Mac build is not notarized and macOS may block it. Follow your device’s security policy.

1. Extract to a new writable local folder. Keep your old installation and its data. New extractions start with separate history. Run the launcher above and leave its terminal open. The dashboard opens at [127.0.0.1:8765](http://127.0.0.1:8765/). Press Control+C in the terminal to stop.
2. In **Vigilant → Save snapshot**, tick **Vigilant research notes** under **Keep offline** and save. Try **Offline recovery → Save copy** with Wi-Fi off.
3. Chrome or Edge is needed for optional web capture. VS Code is needed for editor restore. The sample PDF demo needs neither an API key nor an extension.

Keep the extracted folder private. Local history and unencrypted copies live under `app/local-data`. Share the original ZIP. Back up important files separately.

### On a Mac

**Open windows** lists running apps by bundle. Finder may request Automation permission for folder discovery. You can also choose folders manually. Focus tracking identifies the frontmost app without reading window titles. Choose the default document viewer or a listed app. Terminal opens in the saved folder. Windows-specific document title matching and protected API key storage are unavailable on Mac. For optional NVIDIA support, set `CONTEXTOS_NVIDIA_API_KEY` in Terminal and run the launcher from that session.

For development, use Python 3.11+ and run `python3 contextos.py --open` in the source folder. For optional web capture, install Playwright in the same Python environment. Run `python3 tests/verify_macos.py` and `python3 tests/verify_vault.py` to check the helper. To build the dual-architecture ZIP from a Git checkout, run `python3 tools/build_mac.py`. The builder checks the downloaded runtime and wheel hashes.

[Release roadmap](ROADMAP.md) tracks shipped milestones and portable demo checks. [Use cases & product roadmap](docs/USE_CASES_AND_PRODUCT_ROADMAP.md) maps ContextOS to real-world workflows, comparable tools, and the phased plan to build a full-fledged product.

## Run from source on Windows

1. Install Python 3.11 or newer if needed. The dashboard and local file vault use the Python standard library. Web capture has a separate one-time setup. When sharing the ZIP, have each person extract it first.
2. Double-click `Start ContextOS.cmd` in File Explorer on the laptop whose windows you want to capture. The dashboard opens in your default browser at `http://127.0.0.1:8765/`.
3. Keep the helper window open during the demo. To stop it, press Ctrl+C in that window. Start it again to reopen the saved timeline.

If the browser address starts with `file://`, use the Windows launcher above. The dashboard needs the local helper to load its scripts and read your workspaces.

VS Code must be installed to launch editor resources. PDFs use your Windows default PDF app. Terminal folders open in Windows Terminal when available, with Command Prompt as the fallback. If a launch fails, its entry shows the reason and the heap continues with the next resource.

## Offline recovery demo

1. While online, run **Install Web Capture.cmd** once on a PC with Chrome or Edge. This installs Playwright into the project's `.capture` folder using pip. Skip this step for file-only recovery.
2. Start the helper and open **Vigilant**. For a real external page, add a **Browser tab** named Example with `https://example.com/`. For a local demonstration, choose the bundled Vigilant dashboard instead.
3. Use **Save snapshot → Keep offline**. Check **Vigilant research notes**, select one public page, name the snapshot and save. Wait for **2/2 offline**. If fewer copies were saved, open **Offline recovery** to see why. Automatic snapshots include only the files you explicitly select in Smart saves. Webpage copies require a manual save.
4. Save the same PDF again. Check **Local vault** to see bytes saved by deduplication. To test recovery after a deletion, use a disposable copy of a document, add it to the workspace and archive it before removing that copy.
5. Stop and restart the helper with Wi-Fi off. Select the earlier snapshot, then **Offline recovery → Recover offline**. For an older version, use **Timeline → Offline**. The helper verifies each copy, writes a separate file under `local-data\Recovered` and requests a launch in priority order. The original remains untouched. It skips unarchived websites and tries other local resources at their original paths. Desktop apps can still have their own network requirements.
6. Use **Recovered files** to open the output folder. **Save copy**, **PDF**, **Text** and **Image** export individual files without launching them. Normal **Restore**, **Inspect** and **Teleport** still use original locations and can access the internet.

### Resume after restart in the local build

Start the helper from the same folder. The dashboard remembers your workspace, open view, selected snapshot and Time Machine comparison. After an unexpected helper exit, **Review session** lists the saved working copy or the remaining items from an interrupted restore. Confirm to open them or choose **Dismiss**. The last launch may already have succeeded, so check that item manually. An interrupted offline restore stays offline.

Session information is kept beside the workspace file in `local-data`. Press Control+C for a clean stop. Closing the terminal directly can trigger the recovery prompt. Browser-only crashes do not mark the helper as interrupted. Only persisted workspace changes and completed backups survive. Unsaved editor buffers, running processes and queued saves cannot be reconstructed.

### Automatic file backups in the local build

Open **Smart saves → Save snapshots automatically**, select files under **Back up files offline**, choose the threshold and save settings. Leave the helper running. It samples file metadata every five seconds and queues a snapshot after the threshold. Rapid changes can share one version. A path change requires selecting the new path. Turning automatic saves off clears file selections. Existing archived versions remain available. Check the offline count after each save for missing files or quota errors.

### What gets archived

- Each manual save accepts up to 20 supported files, 64 MiB each, plus a project folder and a public webpage. The queue records selected paths on submission and copies disk contents when the worker processes the request.
- Select a PDF, Word document or individual VS Code file. Supported extensions include PDF, DOC, DOCX, TXT, MD, PY, JS, TS, HTML, CSS, JAVA, C, CPP, H, CSV, JSON, IPYNB and XLSX. When both versions contain copies, Time Machine flags changed bytes.
- Web capture fetches one direct public HTTPS HTML response while online. It uses a fresh offline browser to print extracted text to a PDF and make a reader screenshot. The default reader excludes scripts, forms, external images and sign-in sessions. Redirects, private addresses, sensitive paths, query strings and fragments are unsupported. A JavaScript-heavy site may give little useful text. Check the saved result before relying on it.
- Copies stay unencrypted until you enable vault protection. Only select files and public pages you intend to preserve. File contents stay out of ranking requests. Keep a separate backup for disk failure. When moving the vault, keep `local-data\workspaces.json` and `local-data\workspaces-vault` together while the helper is stopped.
- The vault defaults to 1 GiB across all workspaces. **Manage storage** changes that limit. The least recently accessed unpinned screenshot is removed first when space runs low. **Pin previews** protects a snapshot's remaining screenshots. Other copies remain protected. If the vault fills up, the snapshot can still save its references with a warning. Temporary staging files, exported copies, metadata and the Playwright installation are outside the quota.

## Check and control a restore

**Preview** checks local files, folders and selected document viewers without launching anything. **Ready** means the local path exists. **Missing** marks unavailable targets. **Unverified** includes websites and registered apps. Preview does not contact websites or verify that an app will launch.

### Repair a moved resource

1. Select the original snapshot, click **Preview** and wait for the checks to finish.
2. On a missing item, click **Locate replacement**. Browse for the moved file, folder or app, or paste its full path. For a missing document viewer you can keep the same file and switch to the system default.
3. Choose **Update working copy**. If you previously removed the resource, **Add to working copy** brings it back. Use **Open working copy** on that row to launch just the replacement. Undo and redo work like other workspace edits.
4. Save a new snapshot to restore from the new location. The old preview still reports the old path as missing. Existing snapshots and offline copies stay intact.

If the helper can no longer find a timestamp when you preview, restore, load or teleport, the dashboard offers the latest version in that workspace. Check the displayed name and time before confirming. Closing the dialog cancels the switch.

When something is missing, **Restore except missing** runs the other items from that preview, including unverified links. Use **Offline recovery** for saved copies and to skip live web pages. A successful launch request means the operating system accepted the request.

- **Stop pending** leaves open applications alone. An in-progress launch can finish.
- **Retry failed only** retries failed requests from that run. After stopping, **Retry failed and pending** includes items the heap has yet to pop.
- Retries use the same snapshot and offline mode, preserve priority order and skip successful launches. These controls apply to the current helper session.

## College demo

1. Open **Vigilant**. Its two example snapshots are ready to compare. To record the flow yourself, select **Before the extra tab**, open the **More snapshot actions** menu, and choose **Load working copy**. The workspace tree now contains VS Code, three tabs, and one PDF.
2. Click **Save snapshot** and name it `Demo baseline`.
3. Click **Add resource**, choose **Browser tab**, enter `Release notes` and `http://127.0.0.1:8765/demo/releases`, and keep priority `55`. Save a second snapshot as `Demo updated`.
4. Open **Time Machine**. Choose the baseline for **Before** and the update for **After**. The comparison shows one added resource, `Release notes`.
5. Switch to **DSA Lab** to show a different working copy, then return to Vigilant. **Timeline** groups snapshots by date and shows the newest first, with the save time and source on each entry. **Inspect** previews a version. **Teleport** loads that version into the working copy and opens its resources in heap order. Use **Teleport to latest** in Timeline or **More snapshot actions** to jump to the newest version. **Preview** in the Snapshots panel shows the heap order without opening apps.
6. To demonstrate terminal restoration, add the bundled `demo\vigilant\backend` folder as a **Terminal folder** resource using its full path, then save and restore another snapshot. The terminal opens in that folder.

Select a snapshot and choose **Inspect snapshot** from **More snapshot actions** to preview saved pages, PDFs, or text from a DOCX without changing the working copy. The bundled example pages work offline. A website may prevent embedding, in which case **Open resource** opens it in your browser. Desktop-resource previews display the saved location and launch type. Restoring an app requests a launch without recreating its unsaved window contents.

Switch between **Light** and **Dark** in the dashboard header. ContextOS remembers your choice and respects the browser’s reduced-motion preference.

Use **Find a resource** to filter the working copy by name, location, or type. In **Add resource**, choose **PDF document** or **Word document** and click **Browse files** for the native Windows picker. Choose **Open with** to save your preferred app. If a document title matches an existing window, **Use open [app]** associates the document with that viewer and asks Windows to focus the window first on restore. Title matches can be ambiguous, and Windows may decline to focus an existing window. DOC files open in a desktop viewer.

### Open tabs and windows

1. For Chromium browsers such as Chrome, Edge, or Brave, open the browser’s extensions page. Turn on Developer mode, choose **Load unpacked**, and select this app’s `tab-capture` folder. Reload the extension if you already installed it. In Firefox, `about:debugging` → **This Firefox** → **Load Temporary Add-on** accepts `ContextOS Firefox Capture.zip`. Firefox’s temporary add-on must be loaded again after restarting Firefox. [Firefox temporary installation](https://extensionworkshop.com/documentation/develop/temporary-installation-in-firefox/)
2. In **Smart saves**, choose **Get capture pairing key**. Paste it into the extension in each browser profile you want to include, enable **Share eligible open tabs**, and click **Refresh tab list**. In ContextOS, **Import tabs** groups entries by browser profile and window. Review and select the tabs to add. The extension excludes private windows, strips URL queries and fragments, and skips common sensitive routes. Page titles, cookies, form contents, and browsing history are excluded. Unselected tab lists stay in the helper’s memory and expire when a source stops reporting for about 95 seconds. Browser tab data stays local, and smart scoring sends only numeric usage signals and resource types to the chosen provider.
3. In VS Code, run **Extensions: Install from VSIX** and select `ContextOS Capture.vsix`. Run **ContextOS: Pair VS Code** and paste the local capture pairing key. In ContextOS, **Open windows** groups tabs by paired VS Code window and editor group. Choose only the file tabs you want to save and track. The extension shares local file paths and visible cursor positions. It omits file contents. [VS Code installation from VSIX](https://code.visualstudio.com/docs/configure/extensions/extension-marketplace#_install-from-a-vsix)
4. **Open windows** also lists Windows apps and File Explorer folders exposed by Windows Shell. Pick the specific folders to save. Explorer tracking uses the active window title and can only distinguish unambiguous folder matches. Some native apps and Explorer versions expose only the active tab. [Windows ShellWindows](https://learn.microsoft.com/en-us/windows/win32/shell/shellwindows)

**Open windows** shows apps, paired VS Code tabs and Explorer folders as each scan finishes. Select items right away. Each source has its own refresh button. Other sources keep their selections. **Choose folder** opens a native folder picker when Windows cannot list tabs. App imports use one entry per launch target and keep window captions out of the saved name. Open an app on the same Windows desktop where you started the helper and click **Refresh**. If you started the helper from a background task or remote development environment, stop it and start the launcher on your desktop. For File Explorer, open a regular local folder. For VS Code file tabs, pair the extension and open a local file. Available sources can still be used when another scan reports an error.

**Windows Start menu** entries use the installed app's registered ID, so WhatsApp and WhatsApp Beta can be saved separately. A ChatGPT entry registered under the Codex package appears as **ChatGPT (Codex)**. ContextOS stores the app name and ID for these entries and reopens the app without selecting a conversation.

When Windows hides executable paths, ContextOS can suggest installed apps from recognizable window titles. Check the suggested app before adding it. Multiple titles for one suggested app share a single entry. Activity for a packaged app can also use this approximate title match when tracking is enabled. Use **Import tabs** for individual browser pages or **Browse for an app** to choose a missing executable.

### Activity and smart saves

1. Open **Smart saves** and enable focus tracking for the workspace. Click the pulse icon beside any saved resource or use the resource picker in **Activity** to see its focus duration and exact session times. Desktop tracking samples the foreground window about every five seconds when Windows sees recent input. Totals use up to the last 160 sessions per workspace.
2. Pair browser profiles or VS Code as described above to track a saved tab individually. The helper records sessions for matching saved resources only. Disconnect in an extension to stop sending signals from that source.
3. Turn on **Save snapshots automatically** and choose a threshold. The helper queues a snapshot after an edit settles for that long. If tracking is on, it also queues a snapshot once that much new focus time accumulates since the last save. A manual save of the same working copy clears the pending edit timer. Smart scores apply to the saved version, so the working copy retains its manual priorities.
4. Choose **Activity rules**, **Local Ollama**, or **NVIDIA API** under **Priority provider**. **Refresh priorities** shows suggested scores beside your assigned priorities. Enable **Refresh suggested priorities in the background** to check about every 90 seconds. The suggestions preserve the original working-copy priorities. Selecting smart ranking when you save captures new scores for that snapshot. **Inspect snapshot** labels the scoring method. [Ollama generation API](https://docs.ollama.com/api/generate)

#### Connect NVIDIA API

In **Smart saves → NVIDIA API**, use **Connect API key** or **Replace API key**, enter the key, then click **Verify and save key**. ContextOS tests it before replacing the last working key, then encrypts it for the current Windows account. **Save settings** activates that provider for the workspace. The dashboard shows the last successful check or connection problem. [Windows DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)

You can also stop the helper and set the key in PowerShell from the ContextOS folder. Paste it at the hidden prompt and press Enter.

```powershell
$env:CONTEXTOS_NVIDIA_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'NVIDIA API key' -AsSecureString)).Password
python -B .\contextos.py --open
```

Open **Smart saves**, select **NVIDIA API**, and click **Test NVIDIA connection**. Leave **Model ID** blank to use `nvidia/nemotron-3.5-lightning-30b-a3b`, or copy the exact model ID from NVIDIA Build. Click **Save settings** after the test succeeds. To check a snapshot, save with **Rank restore order using recent activity** selected and open **Inspect snapshot**. It reports **NVIDIA API priorities** when the model returned scores. [NVIDIA model API](https://docs.api.nvidia.com/nim/reference/nvidia-nemotron-3-5-lightning-30b-a3b-infer)

ContextOS can use a Windows-protected key or read one from the helper’s environment. It sends only resource types, assigned priorities, and numeric focus totals to NVIDIA. The connection test uses sample numbers. If the API is unavailable, saves continue with activity rules.

## Data structures

Open **Restore lab** from **Restore order** or **Data structures**. Pick a snapshot to see the timestamps visited by the AVL search. Use **Next step** to remove the highest priority from the heap, or press **Play** to watch the full sequence. Select any resource in the restore order to jump to the point just before it opens. The diagram shows up to three levels of the heap. The list includes every resource. This simulation runs locally and never launches apps.

| Structure | Where to see it |
| --- | --- |
| General tree | The workspace root branches into Code, Browser, Documents, and Apps. |
| AVL tree | Snapshot timestamps are indexed for logarithmic lookup. Time Machine displays nodes visited for both selections. |
| Max heap | Restore pops each resource in priority order and logs the remaining heap size. Equal priorities use their saved order. Smart scoring assigns inputs to the heap. |
| Hash table | Resource keys detect duplicates. SHA-256 keys track references to identical vault objects. |
| LRU cache | An ordered dictionary tracks unpinned screenshots by access time for storage cleanup. |
| Two stacks | Undo and Redo traverse working-copy edits. |
| FIFO queue | The Python helper captures the working copy at request time and processes manual and automatic snapshot requests in arrival order. |

Workspace state is stored in `local-data\workspaces.json`. The helper listens on this computer's loopback address and serves the demo pages locally. Resource capture stores paths, URLs, and priorities. If you need unsaved editor changes or running processes after a restart, use your app’s own recovery features.

## Run the checks on Windows

From the extracted project directory, run these commands in PowerShell with Python 3.11 or later. The checks use temporary workspaces, simulate desktop launches and mock model responses. No API key is needed.

```powershell
python -B tests/verify_contextos.py
python -B tests/verify_contextos_upgrade.py
python -B tests/verify_contextos_navigation.py
python -B tests/verify_contextos_nvidia.py
python -B tests/verify_vault.py
python -B tests/verify_portable.py
```

After installing web capture, run the optional checks. The UI test uses Chrome and a temporary local server.

```powershell
python -B tests/verify_vault.py --web
python -B tests/verify_recovery_ui.py
python -B tests/verify_capture_ui.py
```

### Automated regression checks
The ContextOS CI and delivery workflow runs on pull requests and pushes to main or release branches.
The HTTP boundary, NVIDIA mock, vault and Mac routing checks run on Linux,
Windows and macOS. Windows-only desktop checks additionally run on Windows.
Run `python -B tests/verify_http_boundary.py` locally for the HTTP smoke and
authorization checks. Browser/GUI tests remain optional and use synthetic
local state. No provider credentials are required.

Release branches under `release/` also build and test both ZIPs, including the Windows dashboard test. For a new prerelease, update the tag and title in `.github/workflows/verify.yml` and the download links here. Include `[portable]` in the main push's head commit message to build and publish after regression, database, API delivery and all packaged runtime checks pass. Existing releases are never overwritten.
