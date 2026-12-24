/**
 * Script to load the JobPilot extension via CDP Extensions.loadUnpacked
 * This is the correct method for Chrome 158+ which no longer supports --load-extension
 * or when --headless=new is used with extensions in non-interactive mode.
 */
import WebSocket from "ws";

const PORT = 9224;
const EXTENSION_PATH = "D:/jobpilot-pro/apps/extension/dist";
const WS_URL = `ws://127.0.0.1:${PORT}/devtools/browser`;

async function loadExtension() {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(WS_URL);
    let id = 0;

    ws.on("open", () => {
      console.log("Connected to Chrome CDP");

      const send = (method, params = {}) => {
        const msgId = ++id;
        return new Promise((res, rej) => {
          ws.send(JSON.stringify({ id: msgId, method, params }));
          setTimeout(() => {
            console.log("Waiting for response to:", method);
          }, 100);
          pending.set(msgId, { resolve: res, reject: rej });
        });
      };

      const pending = new Map();
      const handleMessage = (data) => {
        const msg = JSON.parse(data);

        if (msg.id && pending.has(msg.id)) {
            const { resolve, reject } = pending.get(msg.id);
            pending.delete(msg.id);

            if (msg.result) {
              console.log("Response:", JSON.stringify(msg.result, null, 2));
              if (msg.method === "Extensions.onExtensionInstalled") {
                console.log("Extension installed:", msg.params);
              }
              resolve(msg.result);
            }
            if (msg.error) {
              console.error("Error:", msg.error);
              reject(new Error(msg.error.message || JSON.stringify(msg.error)));
            }
        }
      };

      ws.on("message", handleMessage);

      // Load the extension
      send("Extensions.loadUnpacked", { path: EXTENSION_PATH })
        .then(result => {
          console.log("Extension load result:", result);
          resolve();
        })
        .catch(e => {
          console.error("Failed to load extension:", e);
          reject(e);
        });
    });

    ws.on("error", (e) => {
      console.error("WebSocket error:", e.message);
      reject(e);
    });

    ws.on("close", () => {
      console.log("WebSocket closed");
    });
  });
}

// Run
loadExtension().catch(console.error);