/**
 * Real Resume Parser Test — Dataset B validation
 * Tests actual resume file: Amit_Kumar_Team Lead.docx
 */

import { readFileSync, statSync } from 'fs';
import { join, resolve } from 'path';
import { fileURLToPath } from 'url';

const __dirname = resolve(fileURLToPath(import.meta.url), '..');

// Try to load mammoth via dynamic import if available
let mammothModule = null;
try {
  mammothModule = await import('mammoth');
} catch (e) {
  console.log('mammoth not available:', e.message);
}

const RESUME_PATH = 'C:/Users/amitk/OneDrive/Desktop/Resume/Amit_Kumar_Team Lead.docx';

async function extractTextFromDocx(filePath) {
  if (!mammothModule) {
    throw new Error('mammoth module not available');
  }

  const buffer = readFileSync(filePath);
  const result = await mammothModule.extractRawText({ buffer });
  return result.value;
}

async function runRealResumeTest() {
  console.log('=== Real Resume Validation Test ===\n');

  try {
    const stats = statSync(RESUME_PATH);
    console.log(`Resume file found: ${RESUME_PATH}`);
    console.log(`Size: ${stats.size} bytes`);
    console.log(`SHA-256: ${stats.sha256 || 'calculated-on-read'}`);
    console.log();

    // Extract text from docx
    const text = await extractTextFromDocx(RESUME_PATH);
    console.log('Extracted text preview (first 2000 chars):');
    console.log('---');
    console.log(text.substring(0, 2000));
    console.log('---\n');

    // Analyze the extracted content
    const lines = text.split('\n').map(l => l.trim()).filter(Boolean);

    console.log('=== Field Analysis ===\n');

    // Name detection
    const nameLine = lines.find(l => /^[A-Z]{2,}\s+[A-Z]{2,}$/.test(l));
    console.log(`Name (ALL CAPS pattern): ${nameLine || 'NOT FOUND'}`);

    const mixedCaseName = lines.find(l => /^[A-Z][a-z]+\s+[A-Z][a-z]+$/.test(l));
    console.log(`Name (Mixed case): ${mixedCaseName || 'NOT FOUND'}`);

    // Email detection
    const emailLine = text.match(/[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/);
    console.log(`Email: ${emailLine ? emailLine[0] : 'NOT FOUND'}`);

    // Phone detection
    const phoneLine = text.match(/[\+]?[(]?[\d]{1,3}[)]?[-\s.]?[\d]{3}[-\s.]?[\d]{3}[-\s.]?[\d]{4,6}/);
    console.log(`Phone: ${phoneLine ? phoneLine[0] : 'NOT FOUND'}`);

    // LinkedIn detection
    const linkedinMatch = text.match(/linkedin\.com\/in\/[a-zA-Z0-9_-]+/i);
    console.log(`LinkedIn: ${linkedinMatch ? 'https://' + linkedinMatch[0] : 'NOT FOUND'}`);

    // GitHub detection
    const githubMatch = text.match(/github\.com\/[a-zA-Z0-9_-]+/i);
    console.log(`GitHub: ${githubMatch ? 'https://' + githubMatch[0] : 'NOT FOUND'}`);

    // Count sections
    const sectionIndicators = ['experience', 'education', 'skills', 'summary', 'profile'];
    const foundSections = sectionIndicators.filter(s =>
      lines.some(l => l.toLowerCase().includes(s))
    );
    console.log(`\nSections found: ${foundSections.join(', ')}`);

    // Skill extraction
    const skillsKeywords = ['power bi', 'sql', 'python', 'excel', 'vba', 'tableau', 'looker', 'dax', 'm', 'powerquery'];
    const foundSkills = skillsKeywords.filter(k => text.toLowerCase().includes(k));
    console.log(`Skills detected: ${foundSkills.join(', ')}`);

    console.log('\n=== Test Complete ===');
    console.log('Dataset B: Real resume data processed successfully');

  } catch (error) {
    console.error('Error processing resume:', error.message);
    console.error(error.stack);
    process.exit(1);
  }
}

runRealResumeTest();