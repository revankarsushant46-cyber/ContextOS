'use strict';

const vscode = require('vscode');
const http = require('node:http');
const { randomUUID } = require('node:crypto');

function send(key, data) {
  return new Promise(resolve => {
    const payload = JSON.stringify(data);
    const request = http.request({ hostname: '127.0.0.1', port: 8765, path: '/api/editor-focus', method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(payload), 'X-ContextOS-Key': key } }, response => {
      response.resume();
      resolve(response.statusCode === 200);
    });
    request.on('error', () => resolve(false));
    request.setTimeout(2500, () => request.destroy());
    request.end(payload);
  });
}

function savedPath(tab) {
  const input = tab?.input;
  return input instanceof vscode.TabInputText && input.uri.scheme === 'file' ? input.uri.fsPath : '';
}

function activate(context) {
  const client = randomUUID();
  const label = () => vscode.workspace.name || 'VS Code window';
  const keyName = 'local-helper-pairing';
  let pending = Promise.resolve();

  function sync() {
    pending = pending.then(async () => {
      const key = await context.secrets.get(keyName);
      if (!key) return false;
      const positions = new Map(vscode.window.visibleTextEditors
        .filter(editor => editor.document.uri.scheme === 'file')
        .map(editor => [editor.document.uri.fsPath, [editor.selection.active.line + 1, editor.selection.active.character + 1]]));
      const tabs = vscode.window.tabGroups.all.flatMap((group, index) => group.tabs.map(tab => ({
        target: savedPath(tab), group: index + 1, cursor: positions.get(savedPath(tab)),
      }))).filter(tab => tab.target && tab.target.length <= 500).slice(0, 90);
      const active = vscode.window.state.focused ? savedPath(vscode.window.tabGroups.activeTabGroup.activeTab) : '';
      return send(key, { client, label: label(), tabs, active });
    }).catch(() => false);
    return pending;
  }

  const pair = vscode.commands.registerCommand('contextos.pair', async () => {
    const key = await vscode.window.showInputBox({ title: 'Pair VS Code with ContextOS', password: true,
      prompt: 'Paste the local pairing key from Smart saves. ContextOS sees local file paths, focus and visible cursor positions, without file contents.' });
    if (!key?.trim()) return;
    if (!await send(key.trim(), { client, label: label() })) {
      vscode.window.showErrorMessage('ContextOS could not pair. Start the local helper and check the pairing key.');
      return;
    }
    await context.secrets.store(keyName, key.trim());
    await sync();
    vscode.window.showInformationMessage('VS Code is paired with the local ContextOS helper.');
  });
  const disconnect = vscode.commands.registerCommand('contextos.disconnect', async () => {
    const key = await context.secrets.get(keyName);
    await context.secrets.delete(keyName);
    await pending;
    if (key) await send(key, { client, label: label(), disconnect: true });
    vscode.window.showInformationMessage('VS Code is disconnected from ContextOS.');
  });
  const timer = setInterval(sync, 15000);
  context.subscriptions.push(pair, disconnect, { dispose: () => clearInterval(timer) },
    vscode.window.onDidChangeWindowState(sync), vscode.window.tabGroups.onDidChangeTabs(sync),
    vscode.window.tabGroups.onDidChangeTabGroups(sync), vscode.window.onDidChangeActiveTextEditor(sync));
  sync();
}

module.exports = { activate };
