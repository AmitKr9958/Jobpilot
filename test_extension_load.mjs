/**
 * Script to discover extension ID from Chrome targets
 */
import WebSocket from "ws";

const PORT = 9224;
const WS_URL = `ws://127.0.0.1:${PORT}/devtools/browser`;

async function discoverExtension() {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(WS_URL);

    ws.on("open", () => {
      console.log("Connected to Chrome CDP");

      ws.send(JSON.stringify({ id: 1, method: "Target.getTargets" }));
    });

    ws.on("message", (data) => {
      const msg = JSON.parse(data);
      console.log("Message:", JSON.stringify(msg, null, 2));

      if (msg.method === "Target.targetsUpdated") {
        const swTargets = msg.params.targets?.filter(
          (t) => t.type === "service_worker" || t.type === "background_page"
        );
        console.log("Service worker / background targets:", JSON.stringify(swTargets, null, 2));

        // Try to find the extension ID from the target URLs
        for (const t of msg.params.targets || []) {
          if (t.url && t.url.startsWith("chrome-extension://")) {
            const idMatch = t.url.match(/chrome-extension:\/\/([a-p]{32})\//);
            if (idMatch) {
              console.log("Discovered extension ID:", idMatch[1]);
            }
          }
        }
      }

      if (msg.error) {
        console.error("Error:", msg.error);
        resolve(null);
      }
    });

    ws.on("error", (e) => {
      console.error("WebSocket error:", e.message);
      reject(e);
    });

    // Timeout after 10 seconds
    setTimeout(() => {
      console.log("Timeout - closing");
      ws.close();
      resolve(null);
    }, 10000);
  });
}

await discoverExtension();