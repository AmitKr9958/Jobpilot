/**
 * Script to load the JobPilot extension via CDP Extensions.loadUnpacked
 */
import { CDP } from "./apps/extension/tests/cdp-client.mjs";

const EXTENSION_PATH = "D:/jobpilot-pro/apps/extension/dist";

async function main() {
  console.log("Connecting to Chrome CDP...");
  const c = await CDP.connect(9224);

  console.log("Getting initial targets...");
  const initialTargets = await c.targets();
  console.log("Initial targets:", JSON.stringify(initialTargets, null, 2));

  console.log("\nLoading extension via Extensions.loadUnpacked...");
  try {
    const loadResult = await c.send("Extensions.loadUnpacked", { path: EXTENSION_PATH });
    console.log("Extension load result:", JSON.stringify(loadResult, null, 2));

    if (loadResult.loaded) {
      console.log("\n✓ Extension loaded successfully!");
      console.log("  Extension ID:", loadResult.extensionId);
      console.log("  Service Worker URL:", loadResult.serviceWorker);
    }
  } catch (e) {
    console.error("Failed to load extension:", e.message);
  }

  // Wait for targets to update
  console.log("\nWaiting for extension targets to appear...");
  await new Promise(r => setTimeout(r, 5000));

  const targets = await c.targets();
  console.log("All targets after extension load:", JSON.stringify(targets, null, 2));

  // Find extension targets
  const extTargets = targets.filter(t => t.url?.startsWith("chrome-extension://"));
  if (extTargets.length > 0) {
    console.log("\n✓ Found extension targets:");
    extTargets.forEach(t => {
      console.log("  Type:", t.type, "URL:", t.url);
      const idMatch = t.url?.match(/chrome-extension:\/\/([a-p]{32})/);
      if (idMatch) {
        console.log("  Extension ID:", idMatch[1]);
      }
    });
  } else {
    console.log("\n✗ No extension targets found");
  }

  c.close();
  console.log("\nDone.");
}

main().catch(console.error);