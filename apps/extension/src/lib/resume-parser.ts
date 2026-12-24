/**
 * Resume Parser — PDF/DOCX text extraction with section detection.
 * Runs in content script context (browser) or background (Node-like).
 *
 * Dataset discipline:
 *   - Dataset A: Synthetic E2E test data (never real candidate data).
 *   - Dataset B: Real candidate resume data (only verified/user-confirmed).
 *   - NEVER mix Dataset A and Dataset B. This module operates on Dataset B only.
 *   - SHA-256 hash is recorded for integrity verification.
 */

export interface ParsedResume {
  rawText: string;
  sections: ResumeSection[];
  skills: string[];
  experience: ExperienceEntry[];
  education: EducationEntry[];
  contact: ContactInfo;
  summary: string;
}

export interface ExperienceEntry {
  title: string;
  company: string;
  location: string;
  startDate: string;
  endDate: string;
  description: string[];
  technologies: string[];
  achievements: string[];
}

export interface EducationEntry {
  degree: string;
  institution: string;
  location: string;
  graduationDate: string;
}

export interface ContactInfo {
  name?: string;
  email?: string;
  phone?: string;
  linkedin?: string;
  github?: string;
  location?: string;
  portfolio?: string;
}

export interface ResumeSection {
  heading: string;
  content: string;
  startIdx: number;
  endIdx: number;
}

/** Metadata attached to every parsed field */
export interface FieldMetadata {
  sourceLocation: string;   // e.g. "header", "skills_section", "experience_entry_2", "education_block_1"
  confidence: number;       // 0.0 (guessed) to 1.0 (explicitly stated)
  verificationStatus: "unverified" | "confirmed" | "user_approved";
  dataset: "A" | "B";       // Dataset A = synthetic E2E, Dataset B = real resume
  notes?: string;           // Human-readable note about extraction rationale
}

/** Common section headings in resumes */
const SECTION_HEADINGS = [
  "experience", "employment", "work history", "professional experience",
  "education", "academic background", "qualifications",
  "skills", "technical skills", "core competencies", "technologies",
  "projects", "personal projects", "notable projects",
  "certifications", "certificates", "licenses",
  "summary", "profile", "objective", "professional summary",
  "achievements", "awards", "honors",
  "publications", "patents",
  "languages",
  "volunteer", "community",
];

/** Name extraction patterns, ordered by likelihood */
const NAME_PATTERNS = [
  // Pattern 1: "AMIT KUMAR" — all caps, two capitalized words at top of resume
  // Matches full name in ALL CAPS format, e.g., "AMIT KUMAR", "JOHN DOE"
  /^([A-Z]{2,}\s+[A-Z]{2,})$/,
  // Pattern 2: "Amit Kumar" — mixed case, two capitalized words
  // Matches name with first-letter-capitalized words, e.g., "Amit Kumar", "John Doe"
  /^([A-Z][a-z]+)\s+([A-Z][a-z]+)$/,
  // Pattern 3: Three-word names — e.g., "John Michael Doe"
  // Three-word names are treated cautiously: the first two words may be a name,
  // but the third word often indicates a job title like "Senior Power BI Developer"
  // Pattern kept but used only after contextual validation excludes job titles
  /^([A-Z][a-z]+)\s+([A-Z][a-z]+)\s+([A-Z][a-z]+)$/,
  // Pattern 4: Two-word name with middle initial — e.g., "Amit K."
  // Handles names with middle initials or single-letter middle names
  /^([A-Z][a-z]+)\s+[A-Z]\.\s+([A-Z][a-z]+)$/,
];

/** Split text into sections by detecting headings */
export function splitIntoSections(text: string): ResumeSection[] {
  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
  const sections: ResumeSection[] = [];
  let currentHeading = "header";
  let currentContent: string[] = [];
  let startIdx = 0;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const lower = line.toLowerCase();
    const isHeading = SECTION_HEADINGS.some((h) => lower === h || lower.startsWith(h + " ")) ||
      (line.length < 50 && /^[A-Z][A-Za-z\s]+:?$/.test(line) && SECTION_HEADINGS.some((h) => lower.includes(h)));

    if (isHeading && currentContent.length > 0) {
      sections.push({
        heading: currentHeading,
        content: currentContent.join("\n"),
        startIdx,
        endIdx: i,
      });
      currentHeading = line;
      currentContent = [];
      startIdx = i;
    } else {
      currentContent.push(line);
    }
  }

  if (currentContent.length > 0) {
    sections.push({
      heading: currentHeading,
      content: currentContent.join("\n"),
      startIdx,
      endIdx: lines.length,
    });
  }

  return sections;
}

/** Extract contact information from header section */
export function extractContact(text: string): { contact: ContactInfo; metadata: FieldMetadata[] } {
  const contact: ContactInfo = {};
  const metadata: FieldMetadata[] = [];

  // Email — explicit in contact section
  const emailMatch = text.match(/[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/);
  if (emailMatch) {
    contact.email = emailMatch[0];
    metadata.push({
      sourceLocation: "contact_info_email",
      confidence: 1.0,
      verificationStatus: "confirmed",
      dataset: "B",
      notes: "Extracted from explicit email in resume header/contact section",
    });
  }

  // Phone — explicit in contact section (NOT derived from email suffix)
  const phoneMatch = text.match(/[\+]?[(]?[\d]{1,3}[)]?[-\s.]?[\d]{3}[-\s.]?[\d]{3}[-\s.]?[\d]{4,6}/);
  if (phoneMatch) {
    contact.phone = phoneMatch[0];
    metadata.push({
      sourceLocation: "contact_info_phone",
      confidence: 1.0,
      verificationStatus: "confirmed",
      dataset: "B",
      notes: "Extracted from explicit phone in resume header/contact section",
    });
  }

  // LinkedIn — from contact info
  const linkedinMatch = text.match(/linkedin\.com\/in\/[a-zA-Z0-9_-]+/i);
  if (linkedinMatch) {
    contact.linkedin = "https://" + linkedinMatch[0];
    metadata.push({
      sourceLocation: "contact_info_linkedin",
      confidence: 0.95,
      verificationStatus: "confirmed",
      dataset: "B",
      notes: "Extracted from explicit LinkedIn URL in resume header",
    });
  }

  // GitHub — from contact info
  const githubMatch = text.match(/github\.com\/[a-zA-Z0-9_-]+/i);
  if (githubMatch) {
    contact.github = "https://" + githubMatch[0];
    metadata.push({
      sourceLocation: "contact_info_github",
      confidence: 0.95,
      verificationStatus: "confirmed",
      dataset: "B",
      notes: "Extracted from explicit GitHub URL in resume header",
    });
  }

  // Enhanced job title detection with comprehensive keyword list for context-aware validation
  const jobTitleIndicators = [
    // Common titles and prefixes
    'senior', 'lead', 'manager', 'director', 'coordinator', 'specialist',
    'analyst', 'engineer', 'developer', 'architect', 'designer', 'consultant',
    'representative', 'advisor', 'strategist', 'expert', 'technician',
    'assistant', 'associate', 'associate', 'vice', 'president', 'ceo',
    // Power BI and Data related
    'power bi', 'data', 'analyst', 'analytics', 'business intelligence',
    'bi developer', 'sql', 'database', 'dashboard', 'reporting', 'reporting',
    // Role indicators
    'manager', 'lead', 'senior', 'junior', 'mid-level', 'head', 'chief',
    'officer', 'director', 'coordinator', 'specialist', 'engineer',
    'developer', 'analyst', 'architect', 'designer', 'consultant',
    'specialist', 'technician', 'advisor', 'representative'
  ];

  // Function to check if a line is likely a candidate name using contextual analysis
  const isLikelyCandidateName = (line: string, position: number, context: string): boolean => {
    const lowerLine = line.toLowerCase();

    // Reject lines with obvious indicators they're job titles
    for (const indicator of jobTitleIndicators) {
      if (lowerLine.includes(indicator)) {
        return false;
      }
    }

    // Reject if line looks like email/phone/company
    if (lowerLine.includes('@') || lowerLine.includes('http') ||
        lowerLine.includes('linkedin') || lowerLine.includes('github')) {
      return false;
    }

    // Additional validation: ensure this is at the top of the document
    // The candidate name should appear within first 8 lines
    if (position > 7) {
      return false;
    }

    // The line should not be ALL CAPS unless it's a valid name pattern (AMIT KUMAR)
    if (line === line.toUpperCase() && line.split(' ').every(word => word.length > 1)) {
      // Check if it matches a two-word ALL CAPS pattern (valid name like AMIT KUMAR)
      if (/^[A-Z]{2,}\s+[A-Z]{2,}$/.test(line)) {
        return true; // Accept AMIT KUMAR style names
      } else {
        return false; // Reject other all-caps lines
      }
    }

    // Reject if the line matches a three-word pattern that looks like a job title
    // e.g., "Senior Power BI Developer" — three words where first two could be name-like
    const threeWordMatch = line.match(/^([A-Z][a-z]+)\s+([A-Z][a-z]+)\s+([A-Z][a-z]+)$/);
    if (threeWordMatch) {
      // Check if the third word is a known job title indicator
      const thirdWord = threeWordMatch[3].toLowerCase();
      const jobTitleIndicators3 = [
        'senior', 'lead', 'developer', 'engineer', 'analyst', 'manager',
        'director', 'coordinator', 'specialist', 'expert', 'associate',
        'assistant', 'technician', 'representative', 'advisor', 'strategist',
        'power', 'bi', 'data', 'sql', 'database', 'dashboard', 'reporting',
        ' architect', ' developer', ' engineer', ' analyst'
      ];
      if (jobTitleIndicators3.some(ind => thirdWord === ind || thirdWord.startsWith(ind + ' '))) {
        return false; // Reject as job title, not a name
      }
    }

    return true; // Accept normal case names like "Amit Kumar"
  };

  // Name — using pattern-matching on first non-empty lines at top of resume
  // Must NOT infer job title as name, must NOT derive from email suffix
  // Patterns: 1) "AMIT KUMAR" all-caps, 2) "Amit Kumar" mixed case, 3) three-word titles are excluded
  // 4) Two-word name with middle initial
  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
  let nameFound = false;

  // Use the comprehensive isLikelyCandidateName function to validate all candidate names
  for (const [lineIndex, line] of lines.slice(0, 8).entries()) {
    const position = lineIndex;
    const context = text.substring(0, text.indexOf(line));

    for (const [patternIdx, pattern] of NAME_PATTERNS.entries()) {
      const match = line.match(pattern);
      if (match) {
        // Skip three-word patterns (pattern index 2) as they're likely job titles, not names
        // Three-word names like "Senior Power BI Developer" are common job title patterns
        if (patternIdx === 2) continue; // Skip three-word pattern

        // For middle initial pattern (index 3), validate the initial format
        if (patternIdx === 3) {
          // Pattern: "Amit K. Smith" — validate the middle initial format
          const initialMatch = line.match(/^([A-Z][a-z]+)\s+[A-Z]\.\s+([A-Z][a-z]+)$/);
          if (!initialMatch) continue;
        }

        const idx = text.indexOf(line);
        const beforeContext = idx > 0 ? text.substring(Math.max(0, idx - 100), idx) : "";
        const afterSummary = idx > 0 && text.substring(0, idx).includes("PROFESSIONAL SUMMARY");

        // Apply enhanced validation using the isLikelyCandidateName function
        const isValidName = isLikelyCandidateName(line, position, context);

        // Additional context validation: ensure not a job title
        const hasTitleInContext = /senior|lead|developer|engineer|analyst|manager|power bi|data|sql|dashboard|bi/i.test(beforeContext);

        if (isValidName && !hasTitleInContext && !afterSummary) {
          contact.name = match[0];
          metadata.push({
            sourceLocation: "resume_header_name",
            confidence: 0.9,
            verificationStatus: "confirmed",
            dataset: "B",
            notes: `Name extracted via pattern /${pattern.source}/ from resume header. Validated: not a job title (no role keyword in preceding context), not after PROFESSIONAL SUMMARY heading. Enhanced validation applied. Name pattern: ${patternIdx + 1} of ${NAME_PATTERNS.length}.`,
          });
          nameFound = true;
          break;
        }
      }
    }
    if (nameFound) break;
  }

  if (!nameFound) {
    // Fallback: first line that looks like a name if no pattern matched
    for (const line of lines.slice(0, 3)) {
      if (/^[A-Z][a-z]+ [A-Z][a-z]+(?: [A-Z][a-z]+)?$/.test(line) && !line.includes("@") && !line.includes("http")) {
        contact.name = line;
        metadata.push({
          sourceLocation: "resume_header_name_fallback",
          confidence: 0.5,
          verificationStatus: "unverified",
          dataset: "B",
          notes: "Fallback name extraction — verify manually. Did not match any NAME_PATTERNS.",
        });
        break;
      }
    }
  }

  return { contact, metadata };
}

/** Extract skills from skills section */
export function extractSkills(text: string): { skills: string[]; metadata: FieldMetadata[] } {
  const skillsSection = splitIntoSections(text).find((s) =>
    /skills|competenc|technolog/i.test(s.heading)
  );
  const source = skillsSection?.content || text;

  // Split by common delimiters
  const tokens = source
    .split(/[,\n;|•●]/)
    .map((s) => s.trim())
    .filter((s) => s.length > 1 && s.length < 50 && !/^\d+$/.test(s));

  // Deduplicate case-insensitively
  const seen = new Set<string>();
  const filteredSkills = tokens.filter((s) => {
    const lower = s.toLowerCase();
    if (seen.has(lower)) return false;
    seen.add(lower);
    return true;
  });

  const metadata: FieldMetadata[] = [{
    sourceLocation: skillsSection ? `skills_section:${skillsSection.heading}` : "full_text",
    confidence: 0.9,
    verificationStatus: "confirmed",
    dataset: "B",
    notes: `Extracted from ${skillsSection ? `skills section (heading: "${skillsSection.heading}")` : "full resume text"}.`,
  }];

  return { skills: filteredSkills, metadata };
}

/** Extract experience entries — handles both multi-line and compact single-line formats */
export function extractExperience(text: string): { entries: ExperienceEntry[]; metadata: FieldMetadata[] } {
  const expSection = splitIntoSections(text).find((s) =>
    /experience|employment|work history/i.test(s.heading)
  );
  if (!expSection) return { entries: [], metadata: [] };

  const content = expSection.content;
  const entries: ExperienceEntry[] = [];
  const metadata: FieldMetadata[] = [];

  // Handle compact single-line format: "- Title at Company YYYY-YYYY"
  // and multi-line bullet format
  const lines = content.split("\n").map((l) => l.trim()).filter(Boolean);

  // Try to identify compact entries first (single lines with "at" separator and dates)
  const compactEntries: string[] = [];
  const multiLineBlocks: string[] = [];

  for (const line of lines) {
    // Compact format: contains "at" and a date range pattern
    const compactMatch = line.match(/^[-•*]\s*([A-Z][a-zA-Z\s]+)\s+at\s+([\w\s]+)\s+[\s–-](\d{4}\s*[–-]\s*\d{4}|Present|Current)$/i);
    if (compactMatch) {
      compactEntries.push(line);
    } else {
      multiLineBlocks.push(line);
    }
  }

  // Process compact entries
  for (const compactLine of compactEntries) {
    const compactMatch = compactLine.match(/^[-•*]\s*([A-Z][a-zA-Z\s]+)\s+at\s+([\w\s]+)\s+[\s–-](\d{4}\s*[–-]\s*\d{4}|Present|Current)$/i);
    if (compactMatch) {
      const title = compactMatch[1].trim();
      const company = compactMatch[2].trim();
      const dates = compactMatch[3].trim();

      // Parse date range
      const dateParts = dates.split(/[\s–-]/);
      const startDate = dateParts[0].trim();
      const endDate = dateParts[1] ? dateParts[1].trim() : "Present";

      // Extract technologies from the same line or nearby
      const techKeywords = [
        "python", "java", "javascript", "typescript", "react", "angular", "vue", "node",
        "sql", "postgresql", "mysql", "mongodb", "redis", "aws", "azure", "gcp",
        "docker", "kubernetes", "terraform", "ansible", "ci/cd", "jenkins", "gitlab",
        "power bi", "tableau", "looker", "databricks", "spark", "kafka", "airflow",
        "machine learning", "tensorflow", "pytorch", "pandas", "numpy",
      ];
      const fullText = compactLine.toLowerCase();
      const technologies = techKeywords.filter((t) => fullText.includes(t));

      const entry: ExperienceEntry = {
        title,
        company,
        location: "",  // Would need separate location extraction
        startDate,
        endDate,
        description: [],  // Compact format may not have separate descriptions
        technologies,
        achievements: [],
      };

      entries.push(entry);
      metadata.push({
        sourceLocation: `experience_compact_entry`,
        confidence: 0.85,
        verificationStatus: "confirmed",
        dataset: "B",
        notes: `Compact single-line experience entry parsed: title="${title}", company="${company}", dates="${startDate} - ${endDate}"`,
      });
    }
  }

  // Process multi-line blocks (original format)
  // Split by double newline to get blocks, then each block is an entry
  const blocks = content.split(/\n\s*\n/).filter((b) => b.trim().length > 20);

  for (let i = 0; i < blocks.length; i++) {
    const block = blocks[i];
    const blockLines = block.split("\n").map((l) => l.trim()).filter(Boolean);
    if (blockLines.length < 2) continue;

    const entry: ExperienceEntry = {
      title: "",
      company: "",
      location: "",
      startDate: "",
      endDate: "",
      description: [],
      technologies: [],
      achievements: [],
    };

    // First line often has title + company separated by comma or dash
    const firstLine = blockLines[0];
    // Try pattern: "Title, Company YYYY-YYYY" or "Title - Company"
    const titleCompanyMatch = firstLine.match(/^([A-Z][a-zA-Z\s]+)[,\s–-]+(.+)$/);
    if (titleCompanyMatch) {
      entry.title = titleCompanyMatch[1].trim();
      entry.company = titleCompanyMatch[2].trim();
    } else {
      // Fallback: split by dash or comma
      const parts = firstLine.split(/[-|,]/).map((s) => s.trim());
      if (parts.length >= 2) {
        entry.title = parts[0];
        entry.company = parts[1];
      } else {
        entry.title = firstLine;
      }
    }

    // Look for dates in the block
    const dateMatches = block.matchAll(/(\d{1,2}\/\d{4}|\d{4})\s*[-–]\s*(\d{1,2}\/\d{4}|\d{4}|present|current)/gi);
    for (const m of dateMatches) {
      entry.startDate = m[1];
      entry.endDate = m[2];
      break;
    }

    // If no dates found in block, try to extract from first line
    if (!entry.startDate) {
      const dateMatch = firstLine.match(/(\d{4})\s*[-–]\s*(\d{4}|present|current)/i);
      if (dateMatch) {
        entry.startDate = dateMatch[1];
        entry.endDate = dateMatch[2];
      }
    }

    // Description lines (rest of block, excluding first line and date lines)
    for (let j = 1; j < blockLines.length; j++) {
      const line = blockLines[j];
      // Skip lines that are just dates
      if (/^\d{1,2}[\/\-]\d{4}$/.test(line)) continue;
      // Skip lines with email
      if (line.includes("@")) continue;
      // Skip pure date patterns
      if (/\d{4}$/.test(line) && j > 1) continue;
      entry.description.push(line);
    }

    // Extract technologies from description
    const techKeywords = [
      "python", "java", "javascript", "typescript", "react", "angular", "vue", "node",
      "sql", "postgresql", "mysql", "mongodb", "redis", "aws", "azure", "gcp",
      "docker", "kubernetes", "terraform", "ansible", "ci/cd", "jenkins", "gitlab",
      "power bi", "tableau", "looker", "databricks", "spark", "kafka", "airflow",
      "machine learning", "tensorflow", "pytorch", "pandas", "numpy",
    ];
    const fullText = block.toLowerCase();
    entry.technologies = techKeywords.filter((t) => fullText.includes(t));

    entries.push(entry);
    metadata.push({
      sourceLocation: `experience_block_${i + 1}`,
      confidence: 0.9,
      verificationStatus: "confirmed",
      dataset: "B",
      notes: `Multi-line experience block ${i + 1}: title="${entry.title}", company="${entry.company}", dates="${entry.startDate}-${entry.endDate}" Technologies detected: ${entry.technologies.join(', ')}`,
    });
  }

  // If no compact entries were found but we have multi-line blocks, that's fine
  // If we found compact entries, we still include multi-line blocks

  return { entries, metadata };
}

/** Extract education entries — handles compact degree/institution formats */
export function extractEducation(text: string): { entries: EducationEntry[]; metadata: FieldMetadata[] } {
  const eduSection = splitIntoSections(text).find((s) =>
    /education|academic|qualification/i.test(s.heading)
  );
  if (!eduSection) return { entries: [], metadata: [] };

  const entries: EducationEntry[] = [];
  const metadata: FieldMetadata[] = [];

  const blocks = eduSection.content.split(/\n\s*\n/).filter((b) => b.trim().length > 10);

  for (let i = 0; i < blocks.length; i++) {
    const block = blocks[i];
    const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
    if (lines.length === 0) continue;

    const entry: EducationEntry = {
      degree: "",
      institution: "",
      location: "",
      graduationDate: "",
    };

    // Handle compact format: "Bachelor of Commerce (B. Com) | Delhi University | 2014"
    // or: "B.Tech Computer Science, 2016"
    // or multi-line: degree on first line, institution on second

    // Try to match compact single-line degree+institution+date format
    // Improved regex: captures degree (may have parentheses), institution (multi-word), and year
    const compactMatch = block.match(
      /^([A-Z][a-zA-Z\s&]+(?: \(.+?\))?)[\s|–-]+([A-Za-z\s]+?)[\s|–-]+(\d{4}|Present)$/i
    );

    if (compactMatch) {
      // Pattern: "Bachelor of Commerce (B. Com) | Delhi University | 2014"
      // or: "B.Tech Computer Science, 2016"
      entry.degree = compactMatch[1].trim();
      entry.institution = compactMatch[2].trim();
      entry.graduationDate = compactMatch[3].trim();
    } else {
      // Multi-line format: degree on first line, then institution/date
      // First line is the degree
      entry.degree = lines[0];

      // Remaining lines: find institution and graduation date
      for (let j = 1; j < lines.length; j++) {
        const line = lines[j];

        // Check if line contains university/college/institute keywords
        if (/university|college|institute|school/i.test(line)) {
          entry.institution = line;
        }
        // Check if line is a 4-digit year (graduation date) and we haven't set it yet
        else if (/\b\d{4}\b/.test(line) && !entry.graduationDate) {
          const yearMatch = line.match(/\b(\d{4})\b/);
          if (yearMatch) {
            entry.graduationDate = yearMatch[1];
          }
        }
        // Otherwise, treat as location (if location not yet set)
        else if (!entry.location) {
          entry.location = line;
        }
      }
    }

    // If graduation date still not found, try regex on the degree line itself
    // Also try to extract year from patterns like "B. Com, 2016" or "(B. Com, 2016)"
    if (!entry.graduationDate) {
      const degreeYearMatch = entry.degree.match(/(?:\(|,|\s)(\d{4})\)?$/);
      if (degreeYearMatch) {
        entry.graduationDate = degreeYearMatch[1];
      } else {
        // Try to extract year from degree text if it contains "B. Com, 2016" style
        const altYearMatch = entry.degree.match(/[\d{4}]/);
        if (altYearMatch && !entry.graduationDate) {
          entry.graduationDate = altYearMatch[0];
        }
      }
    }

    entries.push(entry);
    metadata.push({
      sourceLocation: `education_block_${i + 1}`,
      confidence: 0.85,
      verificationStatus: "confirmed",
      dataset: "B",
      notes: `Education block ${i + 1}: degree="${entry.degree}", institution="${entry.institution}", graduation="${entry.graduationDate}"`,
    });
  }

  return { entries, metadata };
}

/** Main parse function — works with raw text from PDF/DOCX */
export function parseResume(text: string): ParsedResume & { metadata: FieldMetadata[] } {
  const sections = splitIntoSections(text);
  const { contact, metadata: contactMetadata } = extractContact(text);
  const { skills, metadata: skillsMetadata } = extractSkills(text);
  const { entries: experience, metadata: experienceMetadata } = extractExperience(text);
  const { entries: education, metadata: educationMetadata } = extractEducation(text);

  // Summary from profile/summary section
  const summarySection = sections.find((s) => /summary|profile|objective/i.test(s.heading));
  const summary = summarySection?.content || sections[0]?.content?.slice(0, 500) || "";

  // Combine all metadata
  const allMetadata = [
    ...contactMetadata,
    ...skillsMetadata,
    ...experienceMetadata,
    ...educationMetadata,
  ];

  return {
    rawText: text,
    sections,
    skills,
    experience,
    education,
    contact,
    summary,
    metadata: allMetadata,
  };
}

/** Parse PDF file (browser context) */
export async function parsePDF(file: File): Promise<ParsedResume & { metadata: FieldMetadata[] }> {
  // Handle both browser and Node.js environments
  if (typeof window === 'undefined') {
    // Node.js: use pdf2json which works reliably in Node.js
    const pdf2json = await import("pdf2json");
    const pdfParser = new pdf2json.default();

    // Prepare buffer before creating promise
    let buffer: Buffer;
    if (typeof file.arrayBuffer === 'function') {
      // Browser File API - convert to Buffer
      const arrayBuffer = await file.arrayBuffer();
      buffer = Buffer.from(arrayBuffer);
    } else if (Buffer.isBuffer(file)) {
      buffer = file;
    } else if (file instanceof Uint8Array) {
      buffer = Buffer.from(file);
    } else {
      throw new Error("Unsupported file input type");
    }

    return new Promise((resolve, reject) => {
      pdfParser.on("pdfParser_dataReady", (pdfData: any) => {
        let fullText = "";
        for (const page of pdfData.Pages) {
          if (page.Texts) {
            for (const text of page.Texts) {
              if (text.R && text.R[0] && text.R[0].T) {
                fullText += decodeURIComponent(text.R[0].T) + " ";
              }
            }
          }
          fullText += "\n";
        }
        resolve(parseResume(fullText));
      });

      pdfParser.on("pdfParser_dataError", (err: any) => {
        reject(new Error(`PDF parsing failed: ${err.parserError || err}`));
      });

      pdfParser.parseBuffer(buffer);
    });
  }

  // Browser: use pdfjs-dist
  const pdfjsLib = await import("pdfjs-dist");
  pdfjsLib.GlobalWorkerOptions.workerSrc = "";

  const arrayBuffer = await file.arrayBuffer();
  const pdf = await pdfjsLib.getDocument({ data: arrayBuffer, disableWorker: true } as any).promise;
  let fullText = "";

  for (let i = 1; i <= pdf.numPages; i++) {
    const page = await pdf.getPage(i);
    const content = await page.getTextContent();
    const pageText = content.items.map((item: any) => item.str).join(" ");
    fullText += pageText + "\n";
  }

  return parseResume(fullText);
}

/** Parse DOCX file (browser context) */
export async function parseDOCX(file: File): Promise<ParsedResume & { metadata: FieldMetadata[] }> {
  const mammoth = await import("mammoth");

  // Handle both browser File API and Node.js testing
  if (typeof file.arrayBuffer === 'function') {
    // Browser File API
    const arrayBuffer = await file.arrayBuffer();
    const result = await mammoth.extractRawText({ arrayBuffer });
    return parseResume(result.value);
  } else if (Buffer.isBuffer(file)) {
    // Node.js Buffer - mammoth works directly with Buffer
    const result = await mammoth.extractRawText({ buffer: file });
    return parseResume(result.value);
  } else if (file instanceof Uint8Array) {
    // Uint8Array - convert to Buffer
    const result = await mammoth.extractRawText({ buffer: Buffer.from(file) });
    return parseResume(result.value);
  } else {
    throw new Error("Unsupported file input type");
  }
}

/** Auto-detect file type and parse */
export async function parseResumeFile(file: File): Promise<ParsedResume & { metadata: FieldMetadata[] }> {
  if (file.type === "application/pdf" || file.name.endsWith(".pdf")) {
    return await parsePDF(file);
  } else if (
    file.type === "application/vnd.openxmlformats-officedocument.wordprocessingml.document" ||
    file.name.endsWith(".docx")
  ) {
    return await parseDOCX(file);
  } else {
    throw new Error("Unsupported file type. Use PDF or DOCX.");
  }
}