/**
 * Script to load the JobPilot extension via CDP Extensions.loadUnpacked
 * Debug version with proper handling
 */
import { CDP } from "./apps/extension/tests/cdp-client.mjs";

const EXTENSION_PATH = "D:/jobpilot-pro/apps/extension/dist";

async function main() {
  console.log("Connecting to Chrome CDP...");
  const c = await CDP.connect(9224);

  // Listen for method events
  c.on((msg) => {
    if (msg.method === "Target.targetsUpdated") {
      const targets = msg.params.targets;
      const swTargets = targets.filter(t => t.type === "service_worker");
      const extTargets = targets.filter(t => t.url?.startsWith("chrome-extension://"));
      if (extTargets.length > 0) {
        console.log("\n✓ Extension targets detected:", extTargets.length);
        extTargets.forEach(t => {
          console.log("  ", t.type, t.url);
          const idMatch = t.url?.match(/chrome-extension:\/\/([a-p]{32})/);
          if (idMatch) {
            console.log("  Extension ID:", idMatch[1]);
          }
        });
      }
    }
    if (msg.method === "Log.entryAdded") {
      const entry = msg.params.entry;
      if (entry.text?.includes("JobPilot") || entry.text?.includes("extension")) {
        console.log("LOG:", entry.level, entry.text);
      }
    }
  });

  console.log("Getting initial targets...");
  const initialTargets = await c.targets();
  console.log("Initial targets count:", initialTargets.length);

  console.log("\nLoading extension via Extensions.loadUnpacked...");
  const result = await c.send("Extensions.loadUnpacked", { path: EXTENSION_PATH });
  console.log("Extension load response:", JSON.stringify(result, null, 2));

  // The response should have an 'id' field (extension ID)
  const extensionId = typeof result === 'object' ? result.id : result;
  console.log("\nExtension ID returned:", extensionId);

  // Wait for service worker to appear
  console.log("\nWaiting 5 seconds for service worker to initialize...");
  await new Promise(r => setTimeout(r, 5000));

  // Now check targets via new request
  console.log("\nGetting updated targets...");
  const updatedTargets = await c.targets();
  console.log("Total targets:", updatedTargets.length);

  // Show all targets that look like extension-related
  const extTargets = updatedTargets.filter(t =>
    t.url?.startsWith("chrome-extension://") ||
    t.type === "service_worker" ||
    t.title?.includes("JobPilot") ||
    t.title?.includes("extension")
  );

  if (extTargets.length > 0) {
    console.log("\n✓ Found extension targets:");
    extTargets.forEach(t => {
      console.log("  Type:", t.type, "Title:", t.title, "URL:", t.url);
    });
  } else {
    console.log("\n✗ No extension targets found in list");

    // Try to navigate to the extension popup directly
    console.log("\nTrying to navigate to extension popup...");
    const popupUrl = `chrome-extension://${extensionId}/popup.html`;
    try {
      const pageId = await c.newPage(popupUrl);
      console.log("Created page:", pageId);
      await new Promise(r => setTimeout(r, 3000));

      const popupTargets = await c.targets();
      console.log("Targets after navigating to popup:", popupTargets.filter(t => t.url?.startsWith("chrome-extension://")));
    } catch (e) {
      console.log("Popup navigation error:", e.message);
    }
  }

  c.close();
  console.log("\nDone.");
}

main().catch(console.error);