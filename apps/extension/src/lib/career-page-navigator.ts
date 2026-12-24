/**
 * Career page navigator: detects career/landing pages, extracts job listings,
 * and provides AI-assisted form field mapping with human confirmation.
 *
 * This module never auto-submits forms. It only extracts job data, suggests
 * field mappings via AI, and waits for explicit human confirmation before
 * any form interactions occur.
 */

import { detectFormFields, FormField, applyFieldMappings, mapProfileToFields, FIELD_ID_ATTR } from "./form-fields";
import { generateWithRouter, TASKS, type AIConfig } from "./ai-router";
import { getProfileForAutofill, saveProfile as saveProfileManager } from "./profile-manager";
import { sendMessageToBackground } from "./messaging";

/**
 * Detected job listing from a career page
 */
interface DetectedJob {
  id: string;
  title: string;
  company: string;
  location: string;
  url: string;
  description: string;
  source: string;
  detectedAt: string;
}

/**
 * Career page detection result
 */
interface CareerPageResult {
  isCareerPage: boolean;
  url: string;
  jobs: DetectedJob[];
  extractedAt: string;
}

/**
 * Field mapping suggestion from AI
 */
interface FieldMappingSuggestion {
  fieldId: string;
  fieldName: string;
  suggestedValue: string;
  confidence: number;
}

/**
 * Check if the current page is a career/jobs page
 */
async function isCareerPage(): Promise<boolean> {
  try {
    const url = window.location.href;
    const careerPatterns = [
      "careers",
      "jobs",
      "recruit",
      "talent",
      "join-us",
      "work-with-us",
      "hiring",
    ];

    const lowerUrl = url.toLowerCase();
    return careerPatterns.some((pattern) => lowerUrl.includes(pattern));
  } catch {
    return false;
  }
}

/**
 * Extract job listings from a career page.
 * Looks for job cards, links, and metadata.
 */
async function extractJobListings(): Promise<DetectedJob[]> {
  try {
    const jobs: DetectedJob[] = [];
    const url = window.location.href;

    // Find job links on the page
    const jobLinkSelectors = [
      "a[href*='/jobs/']",
      "a[href*='/career/']",
      "a[href*='job']",
      ".job-title",
      ".position-title",
      ".career-listings a",
      ".job-listings a",
      ".jobs-list a",
    ];

    const jobLinks: HTMLElement[] = [];
    for (const selector of jobLinkSelectors) {
      const elements = Array.from(document.querySelectorAll(selector)) as HTMLElement[];
      jobLinks.push(...elements);
    }

    // Deduplicate links by href
    const seen = new Set<string>();
    for (const link of jobLinks) {
      const href = link.getAttribute("href");
      if (!href || seen.has(href)) continue;
      seen.add(href);

      // Extract basic job info from link text or nearby elements
      const titleEl = link.querySelector(".title, .job-title, h2, h3") as HTMLElement | null;
      const title = (titleEl?.textContent || link.textContent || "").trim();
      const companyEl = link.querySelector(".company, .employer") as HTMLElement | null;
      const company = (companyEl?.textContent || "").trim();

      if (title) {
        // Resolve relative URLs
        let fullUrl = href;
        try {
          const parsed = new URL(href, url);
          fullUrl = parsed.href;
        } catch {
          // Keep as-is
        }

        jobs.push({
          id: href,
          title: title || "Unknown Position",
          company: company || "Unknown Company",
          location: "",
          url: fullUrl,
          description: "",
          source: "career-page",
          detectedAt: new Date().toISOString(),
        });
      }
    }

    // If no structured job links found, try to extract from main content
    if (jobs.length === 0) {
      const main = document.querySelector("main") || document.body;
      const description = main?.textContent?.trim() || "";

      // Look for job-like patterns in the page text
      const lines = description.split("\n").filter((l) => l.trim().length > 20);
      // Take first few promising lines as potential jobs
      for (let i = 0; i < Math.min(lines.length, 5); i++) {
        const line = lines[i].trim();
        if (line.length > 30) {
          jobs.push({
            id: `auto-${i}`,
            title: line.substring(0, Math.min(80, line.length)),
            company: "",
            location: "",
            url: url,
            description: line,
            source: "career-page",
            detectedAt: new Date().toISOString(),
          });
        }
      }
    }

    return jobs;
  } catch (error) {
    console.error("[JobPilot Pro] Job listing extraction error:", error);
    return [];
  }
}

/**
 * Generate AI-assisted field mapping suggestions for a job application.
 * Uses the AI router to analyze the job and profile, then suggests form field mappings.
 */
async function generateFieldMappings(
  job: DetectedJob,
  profile: any,
  config: AIConfig
): Promise<FieldMappingSuggestion[]> {
  try {
    // Build a screening question prompt for the AI
    const prompt = `You are helping a job candidate fill out an application form for the following job.

Job Details:
- Title: ${job.title}
- Company: ${job.company}
- Location: ${job.location}
- Description: ${job.description}
- URL: ${job.url}

Candidate Profile:
${profile ? JSON.stringify(profile, null, 2) : "No profile available."}

Please analyze this job and candidate profile, then suggest specific values for common application form fields. Focus on:
1. Personal information (name, email, phone, location)
2. Current designation/title
3. Current company
4. Experience (total years, relevant years)
5. Education
6. Skills
7. Expected salary/notice period

Return suggestions as a JSON array of objects with: fieldName, suggestedValue, confidence (0-1).
Only include fields where you have moderate-to-high confidence (>= 0.5).
Be conservative - only suggest values you are fairly certain about.`

    // Use the screening_question task for field mapping suggestions
    console.log("[JobPilot Pro] generateFieldMappings: Calling generateWithRouter with config:", JSON.stringify(config).substring(0, 200));

    // Add timeout wrapper to prevent indefinite hanging
    const aiTimeoutMs = config.timeoutMs || 150000;
    console.log("[JobPilot Pro] generateFieldMappings: Creating aiPromise");
    const aiPromise = generateWithRouter(
      "screening_question",
      "You are a career assistant helping candidates fill application forms accurately.",
      prompt,
      config
    );
    console.log("[JobPilot Pro] generateFieldMappings: aiPromise created, creating timeoutPromise");
    const timeoutPromise = new Promise<never>((_, reject) =>
      setTimeout(() => reject(new Error("AI generation timed out")), aiTimeoutMs)
    );
    console.log("[JobPilot Pro] generateFieldMappings: timeoutPromise created, racing promises");

    let result: any;
    try {
      result = await Promise.race([aiPromise, timeoutPromise]);
      console.log("[JobPilot Pro] generateFieldMappings: Promise race completed");
    } catch (timeoutError) {
      console.warn("[JobPilot Pro] AI generation timed out or failed:", timeoutError);
      // Return empty suggestions so the confirmation dialog still appears with "No field mappings could be generated automatically" message
      return [];
    }

    console.log("[JobPilot Pro] generateFieldMappings: AI router result:", result);
    if (!result.success || !result.content) {
      console.warn("[JobPilot Pro] AI field mapping generation failed:", result);
      return [];
    }

    // Try to parse the JSON response - handle markdown code fences
    let suggestions: any[];
    try {
      // Strip markdown code fences if present (```json ... ``` or ``` ... ```)
      let content = result.content.trim();
      if (content.startsWith("```")) {
        // Extract content between first ``` and last ```
        const firstNewline = content.indexOf("\n");
        const lastBackticks = content.lastIndexOf("```");
        if (firstNewline !== -1 && lastBackticks !== -1 && lastBackticks > firstNewline) {
          content = content.substring(firstNewline + 1, lastBackticks).trim();
        }
      }
      suggestions = JSON.parse(content);
    } catch {
      // Fallback: extract field names from the content
      console.warn("[JobPilot Pro] Failed to parse AI response, using fallback");
      return [];
    }

    // Convert to FieldMappingSuggestion format
    const resultSuggestions: FieldMappingSuggestion[] = suggestions
      .filter((s: any) => s.suggestedValue && s.confidence >= 0.5)
      .map((s: any) => ({
        fieldId: `field-${s.fieldName.toLowerCase().replace(/\s+/g, "-")}`,
        fieldName: s.fieldName,
        suggestedValue: String(s.suggestedValue),
        confidence: s.confidence,
      }));

    return resultSuggestions;
  } catch (error) {
    console.error("[JobPilot Pro] Field mapping generation error:", error);
    return [];
  }
}

/**
 * Show a confirmation dialog to the user before applying field mappings.
 * Returns a Promise that resolves to true if the user confirms, false if cancelled.
 * SECURITY: This function NEVER auto-submits. It requires explicit human confirmation
 * before applying any field mappings.
 */
function showConfirmationDialog(
  job: DetectedJob,
  suggestions: FieldMappingSuggestion[]
): Promise<boolean> {
  return new Promise((resolve) => {
    // Create a modal dialog for user confirmation
    const existingModal = document.getElementById("jobpilot-confirmation-modal");
    if (existingModal) {
      existingModal.remove();
    }

    const modal = document.createElement("div");
    modal.id = "jobpilot-confirmation-modal";
    modal.style.cssText = `
      position: fixed;
      top: 0; left: 0; right: 0; bottom: 0;
      background: rgba(0, 0, 0, 0.5);
      display: flex;
      align-items: center;
      justify-content: center;
      z-index: 999999;
      font-family: system-ui, sans-serif;
    `;

    const modalContent = document.createElement("div");
    modalContent.style.cssText = `
      background: white;
      padding: 2rem;
      border-radius: 8px;
      max-width: 500px;
      width: 90%;
      max-height: 90vh;
      overflow-y: auto;
      box-shadow: 0 4px 20px rgba(0, 0, 0, 0.3);
    `;

    // Job info section
    const jobSection = document.createElement("div");
    jobSection.style.marginBottom = "1.5rem";
    jobSection.style.paddingBottom = "1.5rem";
    jobSection.style.borderBottom = "1px solid #e2e8f0";

    const jobTitle = document.createElement("h3");
    jobTitle.textContent = `Job: ${job.title} at ${job.company}`;
    jobTitle.style.margin = "0 0 0.5rem 0";
    jobTitle.style.fontSize = "1.25rem";

    const jobInfo = document.createElement("p");
    jobInfo.innerHTML = `
      <strong>URL:</strong> <a href="${job.url}" target="_blank" style="color: #3182ce; text-decoration: underline;">${job.url}</a><br/>
      <strong>Location:</strong> ${job.location || "Not specified"}
    `;
    jobInfo.style.margin = "0.5rem 0 0 0";
    jobInfo.style.fontSize = "0.875rem";

    jobSection.appendChild(jobTitle);
    jobSection.appendChild(jobInfo);

    // Suggestions section
    const suggestionsSection = document.createElement("div");
    suggestionsSection.style.marginTop = "1.5rem";
    suggestionsSection.style.paddingTop = "1.5rem";
    suggestionsSection.style.borderTop = "1px solid #e2e8f0";

    const suggestionsTitle = document.createElement("h4");
    suggestionsTitle.textContent = "AI Suggested Field Mappings";
    suggestionsTitle.style.margin = "0 0 1rem 0";
    suggestionsTitle.style.fontSize = "1rem";
    suggestionsTitle.style.color = "#4a5568";

    const suggestionsList = document.createElement("ul");
    suggestionsList.style.padding = "0";
    suggestionsList.style.margin = "0";

    suggestions.forEach((suggestion, index) => {
      const li = document.createElement("li");
      li.style.listStyle = "none";
      li.style.margin = "0.5rem 0";
      li.style.padding = "0.5rem";
      li.style.background = "#f7fafc";
      li.style.borderRadius = "4px";

      const span = document.createElement("span");
      span.style.display = "block";
      span.style.fontSize = "0.875rem";
      span.textContent = `${suggestion.fieldName}: ${suggestion.suggestedValue} (confidence: ${(suggestion.confidence * 100).toFixed(0)}%)`;

      const desc = document.createElement("span");
      desc.style.fontSize = "0.75rem";
      desc.style.color = "#718096";
      desc.style.marginLeft = "1rem";
      desc.textContent = `Suggested by AI`;

      li.appendChild(span);
      li.appendChild(desc);
      suggestionsList.appendChild(li);
    });

    if (suggestions.length === 0) {
      const noSuggestions = document.createElement("p");
      noSuggestions.textContent = "No field mappings could be generated automatically.";
      noSuggestions.style.fontSize = "0.875rem";
      noSuggestions.style.color = "#718096";
      suggestionsList.appendChild(noSuggestions);
    }

    suggestionsSection.appendChild(suggestionsTitle);
    suggestionsSection.appendChild(suggestionsList);

    // Action buttons
    const buttonSection = document.createElement("div");
    buttonSection.style.marginTop = "2rem";
    buttonSection.style.display = "flex";
    buttonSection.style.justifyContent = "flex-end";
    buttonSection.style.gap = "1rem";

    const confirmBtn = document.createElement("button");
    confirmBtn.id = "jobpilot-confirm-btn";
    confirmBtn.textContent = "Apply Mappings";
    confirmBtn.style.cssText = `
      padding: 0.5rem 1rem;
      background: #3182ce;
      color: white;
      border: none;
      border-radius: 4px;
      cursor: pointer;
      font-size: 0.875rem;
    `;
    confirmBtn.onclick = () => {
      document.body.removeChild(modal);
      resolve(true); // User confirmed
    };

    const cancelBtn = document.createElement("button");
    cancelBtn.id = "jobpilot-cancel-btn";
    cancelBtn.textContent = "Cancel";
    cancelBtn.style.cssText = `
      padding: 0.5rem 1rem;
      background: #edf2f7;
      color: #4a5568;
      border: none;
      border-radius: 4px;
      cursor: pointer;
      font-size: 0.875rem;
    `;
    cancelBtn.onclick = () => {
      document.body.removeChild(modal);
      resolve(false); // User cancelled
    };

    buttonSection.appendChild(confirmBtn);
    buttonSection.appendChild(cancelBtn);

    modalContent.appendChild(jobSection);
    modalContent.appendChild(suggestionsSection);
    modalContent.appendChild(buttonSection);
    modal.appendChild(modalContent);
    document.body.appendChild(modal);
  });
}

/**
 * Apply field mappings to the form after user confirmation.
 * Sets field values and dispatches input/change events.
 */
async function applyMappingsToForm(
  suggestions: FieldMappingSuggestion[]
): Promise<void> {
  try {
    // Get the current document and form fields
    const fields = detectFormFields(document);

    // Map suggestions to field mappings
    const fieldMap: Map<string, string> = new Map();
    suggestions.forEach((s) => {
      fieldMap.set(s.fieldId, s.suggestedValue);
    });

    // Apply mappings using existing infrastructure
    const profile: any = {};
    suggestions.forEach((s) => {
      if (s.fieldName === "fullName") profile.fullName = s.suggestedValue;
      else if (s.fieldName === "firstName") profile.firstName = s.suggestedValue;
      else if (s.fieldName === "lastName") profile.lastName = s.suggestedValue;
      else if (s.fieldName === "email") profile.email = s.suggestedValue;
      else if (s.fieldName === "phone") profile.phone = s.suggestedValue;
      else if (s.fieldName === "location") profile.location = s.suggestedValue;
      else if (s.fieldName === "currentDesignation") profile.currentDesignation = s.suggestedValue;
      else if (s.fieldName === "company") profile.currentCompany = s.suggestedValue;
      else if (s.fieldName === "totalExperience") profile.totalExperience = s.suggestedValue;
      else if (s.fieldName === "education") profile.education = s.suggestedValue;
      else if (s.fieldName === "skills") profile.skills = s.suggestedValue.split(",")
        .map((s: string) => s.trim())
        .filter((s: string) => s.length > 0);
    });

    // Use the existing mapProfileToFields function
    const mappings = mapProfileToFields(profile, fields);

    if (mappings.length > 0) {
      const result = applyFieldMappings(mappings, document);
      console.log("[JobPilot Pro] Mappings applied:", result);

      // Store the applied profile for future reference
      await saveProfileManager(profile);
    }
  } catch (error) {
    console.error("[JobPilot Pro] Apply mappings error:", error);
  }
}

/**
 * Main career page detection and job extraction workflow.
 * Returns detected jobs or null if not a career page.
 */
async function detectCareerPageAndJobs(): Promise<CareerPageResult | null> {
  const isCareer = await isCareerPage();
  if (!isCareer) {
    return null;
  }

  const jobs = await extractJobListings();
  const extractedAt = new Date().toISOString();

  return {
    isCareerPage: true,
    url: window.location.href,
    jobs,
    extractedAt,
  };
}

/**
 * Full workflow: detect career page → extract jobs → AI field mappings → user confirmation
 * SECURITY: This function NEVER auto-submits. It requires explicit human confirmation
 * before applying any field mappings.
 */
async function runCareerPageWorkflow(config: AIConfig): Promise<{
  success: boolean;
  jobs: DetectedJob[];
  suggestions: FieldMappingSuggestion[];
  profile?: any;
  confirmed?: boolean;
  message?: string;
}> {
  console.log("[JobPilot Pro] runCareerPageWorkflow: Starting workflow");

  // Step 1: Detect career page
  console.log("[JobPilot Pro] runCareerPageWorkflow: Step 1 - Detecting career page");
  const careerResult = await detectCareerPageAndJobs();
  console.log("[JobPilot Pro] runCareerPageWorkflow: Career detection result:", careerResult);
  if (!careerResult || careerResult.jobs.length === 0) {
    console.log("[JobPilot Pro] runCareerPageWorkflow: No jobs found, returning early");
    return { success: false, jobs: [], suggestions: [], message: "No jobs found on this career page" };
  }

  // Step 2: Get user profile
  console.log("[JobPilot Pro] runCareerPageWorkflow: Step 2 - Getting user profile");
  const profile = await getProfileForAutofill();
  console.log("[JobPilot Pro] runCareerPageWorkflow: Profile:", profile);

  // Step 3: Generate field mappings for first job
  console.log("[JobPilot Pro] runCareerPageWorkflow: Step 3 - Generating field mappings");
  const job = careerResult.jobs[0];
  console.log("[JobPilot Pro] runCareerPageWorkflow: Job:", job);
  const suggestions = await generateFieldMappings(job, profile, config);
  console.log("[JobPilot Pro] runCareerPageWorkflow: Suggestions:", suggestions);

  // Step 4: SECURITY - Show confirmation dialog for human review
  // The dialog returns true when user clicks "Confirm & Fill"
  console.log("[JobPilot Pro] runCareerPageWorkflow: Step 4 - Showing confirmation dialog");
  const confirmed = await showConfirmationDialog(job, suggestions);
  console.log("[JobPilot Pro] runCareerPageWorkflow: User confirmed:", confirmed);

  if (!confirmed) {
    return {
      success: false,
      jobs: careerResult.jobs,
      suggestions,
      profile,
      confirmed: false,
      message: "User cancelled - no changes made",
    };
  }

  // Step 5: Apply mappings after human confirmation
  try {
    console.log("[JobPilot Pro] runCareerPageWorkflow: Step 5 - Applying mappings");
    await applyMappingsToForm(suggestions);
    return {
      success: true,
      jobs: careerResult.jobs,
      suggestions,
      profile,
      confirmed: true,
      message: "Field mappings applied after user confirmation",
    };
  } catch (error) {
    console.error("[JobPilot Pro] runCareerPageWorkflow: Error applying mappings:", error);
    return {
      success: false,
      jobs: careerResult.jobs,
      suggestions,
      profile,
      confirmed: true,
      message: `Error applying mappings: ${error instanceof Error ? error.message : String(error)}`,
    };
  }
}

export {
  isCareerPage,
  detectCareerPageAndJobs,
  extractJobListings,
  generateFieldMappings,
  showConfirmationDialog,
  applyMappingsToForm,
  runCareerPageWorkflow,
};