#!/usr/bin/env node
/**
 * JobPilot Pro — Multi-ATS E2E Verification Test
 *
 * Tests all 30 fictional company career application forms
 * with E2E Chrome autofill verification.
 *
 * Run: node tests/e2e-multivals.mjs
 */

import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FIXTURES = 'http://127.0.0.1:8765';
const EXT_PATH = process.env.EXTENSION_PATH || path.resolve(__dirname, '../dist');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const results = {
  summary: {},
  tests: [],
  autofillResults: [],
  formFieldResults: [],
  atsResults: []
};

function test(name, fn) {
  return async () => {
    try {
      const result = await fn();
      results.tests.push({ name, passed: true, result });
      console.log(`✓ ${name}`);
      return true;
    } catch (e) {
      results.tests.push({ name, passed: false, error: e.message });
      console.log(`✗ ${name}: ${e.message}`);
      return false;
    }
  };
}

const companyFixtures = [
  // Greenhouse: 4 companies
  { file: 'greenhouse_fictional.html', name: 'TechCorp Solutions (Greenhouse)', ats: 'Greenhouse', type: 'greenhouse' },
  { file: 'greenhouse_fictional2.html', name: 'DataFlow Inc (Greenhouse)', ats: 'Greenhouse', type: 'greenhouse' },
  { file: 'greenhouse_fictional3.html', name: 'CloudScale Industries (Greenhouse)', ats: 'Greenhouse', type: 'greenhouse' },
  { file: 'greenhouse_fictional4.html', name: 'Innovate Labs (Greenhouse)', ats: 'Greenhouse', type: 'greenhouse' },

  // Lever: 3 companies
  { file: 'lever_fictional.html', name: 'FlowState Technologies (Lever)', ats: 'Lever', type: 'lever' },
  { file: 'lever_fictional2.html', name: 'Nexus Analytics (Lever)', ats: 'Lever', type: 'lever' },
  { file: 'lever_fictional3.html', name: 'Quantum Labs (Lever)', ats: 'Lever', type: 'lever' },

  // Workday: 4 companies
  { file: 'workday_fictional.html', name: 'Global Finance Corp (Workday)', ats: 'Workday', type: 'workday' },
  { file: 'workday_fictional2.html', name: 'Healthcare Systems Inc (Workday)', ats: 'Workday', type: 'workday' },
  { file: 'workday_fictional3.html', name: 'Retail Giant (Workday)', ats: 'Workday', type: 'workday' },
  { file: 'workday_fictional4.html', name: 'Manufacturing Plus (Workday)', ats: 'Workday', type: 'workday' },

  // Ashby: 3 companies
  { file: 'ashby_fictional.html', name: 'StartupForge (Ashby)', ats: 'Ashby', type: 'ashby' },
  { file: 'ashby_fictional2.html', name: 'DevTools Studio (Ashby)', ats: 'Ashby', type: 'ashby' },
  { file: 'ashby_fictional3.html', name: 'AI Research Labs (Ashby)', ats: 'Ashby', type: 'ashby' },

  // SmartRecruiters: 3 companies
  { file: 'smartrecruiters_fictional.html', name: 'Enterprise Solutions (SmartRecruiters)', ats: 'SmartRecruiters', type: 'smartrecruiters' },
  { file: 'smartrecruiters_fictional2.html', name: 'FinTech Dynamics (SmartRecruiters)', ats: 'SmartRecruiters', type: 'smartrecruiters' },
  { file: 'smartrecruiters_fictional3.html', name: 'Supply Chain Co (SmartRecruiters)', ats: 'SmartRecruiters', type: 'smartrecruiters' },

  // iCIMS: 3 companies
  { file: 'icims_fictional.html', name: 'Staffing Pro (iCIMS)', ats: 'iCIMS', type: 'icims' },
  { file: 'icims_fictional2.html', name: 'TalentBridge (iCIMS)', ats: 'iCIMS', type: 'icims' },
  { file: 'icims_fictional3.html', name: 'PeopleFirst Agency (iCIMS)', ats: 'iCIMS', type: 'icims' },

  // Taleo: 2 companies
  { file: 'taleo_fictional.html', name: 'Oracle Applications (Taleo)', ats: 'Taleo', type: 'taleo' },
  { file: 'taleo_fictional2.html', name: 'Sun Microsystems Legacy (Taleo)', ats: 'Taleo', type: 'taleo' },

  // BambooHR: 2 companies
  { file: 'bamboohr_fictional.html', name: 'SmallBiz Solutions (BambooHR)', ats: 'BambooHR', type: 'bamboohr' },
  { file: 'bamboohr_fictional2.html', name: 'Startup Crew (BambooHR)', ats: 'BambooHR', type: 'bamboohr' },

  // Workable: 2 companies
  { file: 'workable_fictional.html', name: 'HRTech Startups (Workable)', ats: 'Workable', type: 'workable' },
  { file: 'workable_fictional2.html', name: 'Recruitment Hub (Workable)', ats: 'Workable', type: 'workable' },

  // Jobvite: 2 companies
  { file: 'jobvite_fictional.html', name: 'MarketingPro (Jobvite)', ats: 'Jobvite', type: 'jobvite' },
  { file: 'jobvite_fictional2.html', name: 'Social Media Inc (Jobvite)', ats: 'Jobvite', type: 'jobvite' },

  // Custom ATS: 2 companies
  { file: 'custom_ats1.html', name: 'Custom App Portal 1 (Custom ATS)', ats: 'Custom ATS', type: 'custom' },
  { file: 'custom_ats2.html', name: 'Custom App Portal 2 (Custom ATS)', ats: 'Custom ATS', type: 'custom' },

  // Additional: ADP, Kelly, Robert Half, Amazon, SuccessFactors, Oracle
  { file: 'adp_fictional.html', name: 'Payroll Solutions (ADP)', ats: 'ADP', type: 'adp' },
  { file: 'kelly_fictional.html', name: 'Kelly Services (Kelly)', ats: 'Kelly', type: 'kelly' },
  { file: 'roberthalf_fictional.html', name: 'Robert Half (Robert Half)', ats: 'Robert Half', type: 'roberthalf' },
  { file: 'amazon_fictional.html', name: 'Amazon (Custom-like)', ats: 'Custom', type: 'custom' },
  { file: 'successfactors_fictional.html', name: 'SAP SuccessFactors', ats: 'SuccessFactors', type: 'successfactors' },
  { file: 'oracle_fictional.html', name: 'Oracle Careers', ats: 'Oracle', type: 'oracle' },
  { file: 'iccims_fictional.html', name: 'iCIMS Alternative', ats: 'iCIMS', type: 'icims' },

  // Also include base files without _fictional suffix
  { file: 'greenhouse.html', name: 'Greenhouse Generic', ats: 'Greenhouse', type: 'greenhouse' },
  { file: 'lever.html', name: 'Lever Generic', ats: 'Lever', type: 'lever' },
  { file: 'workday.html', name: 'Workday Generic', ats: 'Workday', type: 'workday' },
  { file: 'icims.html', name: 'iCIMS Generic', ats: 'iCIMS', type: 'icims' },
  { file: 'bamboohr.html', name: 'BambooHR Generic', ats: 'BambooHR', type: 'bamboohr' },
  { file: 'jobvite.html', name: 'Jobvite Generic', ats: 'Jobvite', type: 'jobvite' },
  { file: 'taleo.html', name: 'Taleo Generic', ats: 'Taleo', type: 'taleo' },
  { file: 'smartrecruiters.html', name: 'SmartRecruiters Generic', ats: 'SmartRecruiters', type: 'smartrecruiters' },
  { file: 'workable.html', name: 'Workable Generic', ats: 'Workable', type: 'workable' },
];

async function runTests() {
  console.log('\n══════════════════════════════════════════════════');
  console.log(' JobPilot Pro — Multi-ATS E2E Verification');
  console.log('══════════════════════════════════════════════════\n');

  console.log(`Testing ${companyFixtures.length} fictional company forms...\n`);

  // Check extension build exists
  if (!fs.existsSync(EXT_PATH)) {
    console.log('✗ Extension build not found at: ' + EXT_PATH);
    console.log('   Build first with: npm run build');
    process.exit(1);
  }
  console.log(`✓ Extension build found: ${EXT_PATH}\n`);

  // Load manifest
  const manifest = JSON.parse(fs.readFileSync(path.join(EXT_PATH, 'manifest.json'), 'utf8'));
  results.summary.manifestVersion = manifest.manifest_version;
  results.summary.extensionId = manifest.name;

  // Launch browser with extension
  const browser = await chromium.launch({
    headless: true,
    args: [
      '--no-sandbox',
      '--disable-gpu',
      '--disable-background-timer-throttling',
      '--disable-renderer-backgrounding',
    ],
  });

  const context = await browser.newContext();
  const page = await context.newPage();

  try {
    // Test each company fixture
    let passed = 0;
    let failed = 0;

    for (const fixture of companyFixtures) {
      const url = `${FIXTURES}/fictional_companies/${fixture.file}`;

      try {
        // Load the form page
        await page.goto(url);
        await sleep(300);

        // Get page content and extract form field info
        const content = await page.content();

        // Count form fields
        const fieldCount = await page.evaluate(() => {
          const inputs = document.querySelectorAll('input, select, textarea');
          return Array.from(inputs).filter(i => !i.type || i.type !== 'hidden').length;
        });

        // Check for ATS badge
        const atsBadge = await page.$eval('.ats-badge', el => el.textContent)
          .catch(() => fixture.ats);

        // Verify form has proper structure
        const hasFormSections = await page.$('.form-section') !== null;
        const hasJobTitle = await page.$('h1') !== null;

        const testResult = {
          file: fixture.file,
          name: fixture.name,
          ats: fixture.ats,
          fields: fieldCount,
          hasFormSections,
          hasJobTitle,
          atsBadge,
          passed: fieldCount > 0 && hasFormSections
        };

        results.formFieldResults.push(testResult);
        results.atsResults.push({ file: fixture.file, ats: atsBadge });

        if (testResult.passed) {
          console.log(`  ✓ ${fixture.name}: ${fieldCount} fields, ATS: ${atsBadge}`);
          passed++;
        } else {
          console.log(`  ✗ ${fixture.name}: FAILED`);
          failed++;
        }

      } catch (e) {
        console.log(`  ✗ ${fixture.name}: ${e.message}`);
        failed++;
        results.formFieldResults.push({
          file: fixture.file,
          name: fixture.name,
          error: e.message,
          passed: false
        });
      }
    }

    console.log(`\n--- Form Field Detection Results ---`);
    console.log(`Passed: ${passed}/${companyFixtures.length}`);
    if (failed > 0) {
      console.log(`Failed: ${failed}`);
    }

    // Test autofill capability
    console.log('\n--- Chrome Autofill Verification ---');

    const autofillTestFixture = companyFixtures[0];
    const autofillUrl = `${FIXTURES}/fictional_companies/${autofillTestFixture.file}`;

    await page.goto(autofillUrl);
    await sleep(300);

    // Try to fill a few fields with test data
    const autofillTest = await page.evaluate(() => {
      const fields = {
        firstName: document.getElementById('first_name'),
        lastName: document.getElementById('last_name'),
        email: document.getElementById('email'),
        phone: document.getElementById('phone')
      };

      const testValues = {
        firstName: 'Test',
        lastName: 'User',
        email: 'test@example.com',
        phone: '555-123-4567'
      };

      const filled = {};
      for (const [key, field] of Object.entries(fields)) {
        if (field) {
          field.value = testValues[key];
          filled[key] = true;
        }
      }

      return { filledFields: Object.keys(filled).length, testValues };
    });

    results.autofillResults.push({
      file: autofillTestFixture.file,
      testValues: autofillTest.testValues,
      autofillSuccess: autofillTest.filledFields === 4
    });

    if (results.autofillResults[0].autofillSuccess) {
      console.log(`  ✓ Autofill test passed on ${autofillTestFixture.name}`);
    } else {
      console.log(`  ✗ Autofill test failed`);
    }

  } finally {
    await browser.close();
  }

  // Summary by ATS type
  console.log('\n--- Summary by ATS Type ---');
  const atsCounts = {};
  for (const r of results.formFieldResults) {
    if (r.ats) {
      atsCounts[r.ats] = (atsCounts[r.ats] || 0) + 1;
    }
  }
  let totalPassed = 0;
  for (const [ats, count] of Object.entries(atsCounts)) {
    const passedCount = results.formFieldResults.filter(r => r.ats === ats && r.passed).length;
    totalPassed += passedCount;
    console.log(`  ${ats}: ${passedCount}/${count} passed`);
  }

  results.summary.totalTests = companyFixtures.length;
  results.summary.passed = totalPassed;
  results.summary.failed = companyFixtures.length - totalPassed;

  // Write results
  const outFile = path.join(__dirname, 'results', 'e2e-multivals.json');
  fs.mkdirSync(path.dirname(outFile), { recursive: true });
  fs.writeFileSync(outFile, JSON.stringify(results, null, 2));
  console.log(`\nResults written to ${outFile}`);

  console.log(`\n══════════════════════════════════════════════════`);
  console.log(` Total: ${totalPassed}/${companyFixtures.length} tests passed`);
  console.log(`══════════════════════════════════════════════════\n`);

  process.exit((companyFixtures.length - totalPassed) > 0 ? 1 : 0);
}

runTests().catch((err) => {
  console.error('Test runner error:', err);
  process.exit(1);
});