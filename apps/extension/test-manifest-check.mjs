// Validate manifest.json against MV3 spec
import fs from 'fs';
const manifest = JSON.parse(fs.readFileSync('dist/manifest.json', 'utf8'));

console.log('Manifest validation:');
console.log('====================');
console.log('manifest_version:', manifest.manifest_version);
console.log('name:', manifest.name);
console.log('version:', manifest.version);
console.log('background:', manifest.background);
console.log('content_scripts:', JSON.stringify(manifest.content_scripts, null, 2));
console.log('permissions:', manifest.permissions);
console.log('host_permissions:', manifest.host_permissions);
console.log('action:', manifest.action);
console.log('side_panel:', manifest.side_panel);
console.log('icons:', manifest.icons);

// Check required files exist
const requiredFiles = [
  'background.js',
  'content.js',
  'popup.js',
  'side_panel.js',
  'popup.html',
  'side_panel.html',
  'icons/logo-16.png',
  'icons/logo-32.png',
  'icons/logo-48.png',
  'icons/logo-128.png',
];

console.log('\nRequired files check:');
for (const file of requiredFiles) {
  const exists = fs.existsSync(`dist/${file}`);
  console.log(`${exists ? '✓' : '✗'} ${file}`);
}

// Validate manifest structure
console.log('\nValidation:');
if (manifest.manifest_version !== 3) {
  console.log('✗ manifest_version must be 3');
}
if (!manifest.background?.service_worker) {
  console.log('✗ background.service_worker required');
}
if (!manifest.content_scripts?.[0]?.js?.[0]) {
  console.log('✗ content_scripts[0].js required');
}
if (!manifest.action?.default_popup) {
  console.log('✗ action.default_popup required');
}
if (!manifest.side_panel?.default_path) {
  console.log('✗ side_panel.default_path required');
}

console.log('\nDone');
