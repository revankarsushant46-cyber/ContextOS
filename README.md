# ContextOS

ContextOS saves a project’s folder, browser tabs, PDFs, and terminal working directories as a timestamped snapshot. Time Machine compares snapshots, and the Windows helper opens saved resources in priority order.

[Next release plan](ROADMAP.md) covers faster window discovery, checks before restoring, smart priorities and moving workspaces to another laptop.

## Start on Windows

1. Install Python 3.11 or newer if needed. ContextOS uses the Python standard library and requires zero package installs. When sharing the ZIP, have each person extract it first.
2. Double-click `Start ContextOS.cmd` in File Explorer on the laptop whose windows you want to capture. The dashboard opens in your default browser at `http://127.0.0.1:8765/`.
3. Keep the helper window open during the demo. To stop it, press Ctrl+C in that window. Start it again to reopen the saved timeline.

If the browser address starts with `file://`, use the Windows launcher above. The dashboard needs the local helper to load its scripts and read your workspaces.

VS Code must be installed to launch editor resources. PDFs use your Windows default PDF app. Terminal folders open in Windows Terminal when available, with Command Prompt as the fallback. If a launch fails, its entry shows the reason and the heap continues with the next resource.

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
3. In VS Code, run **Extensions: Install from VSIX** and select `ContextOS Capture.vsix`. Run **ContextOS: Pair VS Code** and paste the local capture pairing key. In ContextOS, **Open windows** groups tabs by paired VS Code window and editor group. Choose only the file tabs you want to save and track. The extension shares local file paths, with no file contents. [VS Code installation from VSIX](https://code.visualstudio.com/docs/configure/extensions/extension-marketplace#_install-from-a-vsix)
4. **Open windows** also lists Windows apps and File Explorer folders exposed by Windows Shell. Pick the specific folders to save. Explorer tracking uses the active window title and can only distinguish unambiguous folder matches. Some native apps and Explorer versions expose only the active tab. [Windows ShellWindows](https://learn.microsoft.com/en-us/windows/win32/shell/shellwindows)

**Open windows** reports each capture source separately. Open an app on the same Windows desktop where you started the helper and click **Refresh**. If you started the helper from a background task or remote development environment, stop it and start the launcher on your desktop. For File Explorer, open a regular local folder. For VS Code file tabs, pair the extension and open a local file. Available sources can still be used when another scan reports an error.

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
| Hash table | Duplicate checks and snapshot comparisons use resource keys. |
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
```
