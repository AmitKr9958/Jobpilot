/**
 * Script to load the JobPilot extension via CDP Extensions.loadUnpacked
 */
import WebSocket from "ws";

const PORT = 9224;
const EXTENSION_PATH = "D:/jobpilot-pro/apps/extension/dist";
const WS_URL = `ws://127.0.0.1:${PORT}/devtools/browser`;

async function main() {
  const ws = new WebSocket(WS_URL);

  ws.on("open", () => {
    console.log("Connected to Chrome CDP");

    // Load extension via CDS
    const loadMsg = {
      id: 1,
      method: "Extensions.loadUnpacked",
      params: { path: EXTENSION_PATH }
    };
    ws.send(JSON.stringify(loadMsg));
    console.log("Sent:", JSON.stringify(loadMsg));
  });

  ws.on("message", (data) => {
    const msg = JSON.parse(data);
    console.log("Received:", JSON.stringify(msg, null, 2));

    if (msg.error) {
      console.error("Extension load error:", msg.error);
    }

    if (msg.result) {
      console.log("Extension load result:", msg.result);

      if (msg.result.loaded) {
        console.log("\n✓ Extension loaded successfully!");
        console.log("  Extension ID:", msg.result.extensionId);
        console.log("  Service Worker URL:", msg.result.serviceWorker);

        // Now get all targets to find the extension
        setTimeout(() => {
          ws.send(JSON.stringify({ id: 2, method: "Target.getTargets" }));
        }, 2000);
      }
    }

    if (msg.method === "Target.targetsUpdated") {
      const swTargets = msg.params.targets?.filter(
        (t) => t.type === "service_worker" || t.type === "background_page" || t.url?.startsWith("chrome-extension://")
      );
      if (swTargets && swTargets.length > 0) {
        console.log("\n✓ Found extension targets:");
        swTargets.forEach(t => {
          console.log("  ", t.type, t.url);
          const idMatch = t.url?.match(/chrome-extension:\/\/([a-p]{32})/);
          if (idMatch) {
            console.log("  Extension ID:", idMatch[1]);
          }
        });
      }
    }
  });

  ws.on("error", (e) => {
    console.error("WebSocket error:", e.message);
  });

  // Timeout after 15 seconds
  setTimeout(() => {
    console.log("Timeout reached, closing connection");
    ws.close();
    process.exit(0);
  }, 15000);
}

main();