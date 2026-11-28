const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');
const vscode = require('vscode');

async function openOpenJev({ root, shell_pid, ancestors }) {
  const folder = vscode.workspace.workspaceFolders?.find(({ uri }) =>
    uri.scheme === 'file' && fs.realpathSync(uri.fsPath) === root
  );
  if (!folder || !vscode.workspace.isTrusted) {
    throw new Error('Run the launcher in a trusted Kagopita workspace terminal.');
  }

  const terminals = vscode.window.terminals;
  const pids = await Promise.all(terminals.map(terminal => terminal.processId));
  const candidates = Array.isArray(ancestors) ? ancestors : [shell_pid];
  const parentTerminal = terminals[pids.indexOf(
    candidates.find(pid => Number.isSafeInteger(pid) && pids.includes(pid))
  )];
  if (!parentTerminal) {
    throw new Error('Run python3 run_local.py directly from the integrated terminal shell.');
  }

  const cwd = path.join(root, 'openjev');
  const python = path.join(cwd, '.venv', 'bin', 'python');
  fs.accessSync(python, fs.constants.X_OK);
  const terminal = vscode.window.createTerminal({
    name: 'OpenJev',
    cwd,
    shellPath: python,
    shellArgs: ['-m', 'openjev'],
    env: { OPENJEV_BACKEND: 'mlx', OPENJEV_MLX_CACHE_LIMIT_GB: '4' },
    location: { parentTerminal }
  });
  terminal.show(true);
}

function activate(context) {
  // The private directory both limits access and keeps the macOS socket path short.
  const directory = fs.mkdtempSync('/tmp/kagopita-vscode-');
  const address = path.join(directory, 'terminal.sock');
  const server = net.createServer({ allowHalfOpen: true }, socket => {
    let request = '';
    socket.setEncoding('utf8');
    socket.setTimeout(5000, () => socket.destroy());
    socket.on('error', () => socket.destroy());
    socket.on('data', chunk => {
      request += chunk;
      if (request.length > 8192) socket.destroy();
    });
    socket.on('end', async () => {
      try {
        await openOpenJev(JSON.parse(request));
        socket.end(JSON.stringify({ ok: true }));
      } catch (error) {
        socket.end(JSON.stringify({ error: error.message }));
      }
    });
  });
  server.on('error', error => {
    vscode.window.showErrorMessage(`Kagopita terminal extension: ${error.message}`);
  });
  server.listen(address);
  context.subscriptions.push({
    dispose() {
      server.close();
      fs.rmSync(directory, { recursive: true, force: true });
    }
  });
}

module.exports = { activate };
