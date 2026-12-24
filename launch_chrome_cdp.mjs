#!/usr/bin/env node
/**
 * Script to launch Chrome with the JobPilot extension loaded for CDP testing.
 * Uses --disable-features=DisableLoadExtensionCommandLineSwitch to enable
 * --load-extension in Chrome 158+ which otherwise blocks it.
 */
import { spawn } from 'child_process';
import { mkdir, rm } from 'fs/promises';
import path from 'path';

const CHROME_PATH = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const EXT_PATH = 'D:/jobpilot-pro/apps/extension/dist';
const USER_DATA_DIR = 'C:/Users/amitk/AppData/Local/jobpilot-ext-test';
const PORT = 9224;
const FIXTURE_URL = 'http://127.0.0.1:8765/blank.html';

async function launch() {
  // Clean up and create user data dir
  try {
    await rm(USER_DATA_DIR, { recursive: true, force: true });
  } catch (e) { /* ignore */ }
  await mkdir(USER_DATA_DIR, { recursive: true });

  const args = [
    '--no-sandbox',
    '--disable-dev-shm-usage',
    '--disable-gpu',
    '--remote-debugging-port=' + PORT,
    '--remote-allow-origins=*',
    '--user-data-dir=' + USER_DATA_DIR,
    '--disable-features=DisableLoadExtensionCommandLineSwitch',
    '--load-extension=' + EXT_PATH,
    '--disable-extensions-except=' + EXT_PATH,
    '--no-first-run',
    '--no-default-browser-check',
    FIXTURE_URL
  ];

  console.log('Launching Chrome with extension:', EXT_PATH);
  console.log('Args:', args.join(' '));

  const proc = spawn(CHROME_PATH, args, {
    detached: true,
    stdio: 'inherit'
  });

  proc.on('error', (err) => {
    console.error('Failed to start Chrome:', err);
  });

  console.log('Chrome launched with PID:', proc.pid);

  // Wait for CDP to be ready
  const checkReady = async () => {
    try {
      const res = await fetch(`http://127.0.0.1:${PORT}/json/version`);
      const data = await res.json();
      console.log('Chrome CDP ready, WebSocket:', data.webSocketDebuggerUrl);
      return true;
    } catch {
      return false;
    }
  };

  let attempts = 0;
  while (attempts < 10) {
    if (await checkReady()) {
      console.log('Chrome is ready');
      return;
    }
    attempts++;
    await new Promise(r => setTimeout(r, 500));
  }
  console.error('Chrome failed to start or CDP not ready after 5 seconds');
}

launch().catch(console.error);