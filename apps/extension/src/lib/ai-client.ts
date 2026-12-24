/**
 * AI client for JobPilot Pro Chrome Extension
 *
 * Provides a unified interface for communicating with AI models
 * via OpenAI-compatible APIs (Ollama, OpenRouter, etc.)
 */

import { generateId } from "./messaging";
import { getCredential } from "./credentials";

export interface AIProvider {
  baseUrl: string;
  apiKey: string;
  model: string;
  temperature: number;
  maxTokens: number;
  timeout: number;
}

export interface AIAnswer {
  content: string;
  confidence: number;
  score?: number;
  usage: {
    promptTokens: number;
    completionTokens: number;
    totalTokens: number;
  };
}

export interface AIAnswerRequest {
  question: string;
  jobId?: string;
  profile?: any;
  context?: string;
  provider?: string;
  model?: string;
  temperature?: number;
}

const DEFAULT_PROVIDERS: Record<string, AIProvider> = {
  ollama: {
    baseUrl: "http://127.0.0.1:11434/v1",
    apiKey: "ollama",
    model: "qwen2.5:3b",
    temperature: 0.3,
    maxTokens: 4096,
    timeout: 300000,
  },
  openrouter: {
    baseUrl: "https://openrouter.ai/api/v1",
    apiKey: "",
    model: "google/gemma-4-26b-a4b-it:free",
    temperature: 0.3,
    maxTokens: 4096,
    timeout: 60000,
  },
  groq: {
    baseUrl: "https://api.groq.com/openai/v1",
    apiKey: "",
    model: "openai/gpt-oss-20b",
    temperature: 0.3,
    maxTokens: 4096,
    timeout: 60000,
  },
};

/**
 * Get AI provider configuration
 */
export function getProviderConfig(provider: string): AIProvider {
  const selected = DEFAULT_PROVIDERS[provider as keyof typeof DEFAULT_PROVIDERS] || DEFAULT_PROVIDERS.ollama;
  return { ...selected };
}

/**
 * Generate an AI response
 */
export async function generateAIAnswer(
  request: AIAnswerRequest
): Promise<AIAnswer> {
  const {
    question,
    profile: candidateProfile,
    context: aiContext,
    provider = "ollama",
    model,
    temperature = 0.3,
  } = request;

  const cleanQuestion = (question || "").toString();
  const config = getProviderConfig(provider);
  const selectedModel = model || config.model;

  // Build the prompt based on context
  const prompt = buildPrompt(
    cleanQuestion,
    candidateProfile || {},
    aiContext || ""
  );

  // Check for session token early to determine direct Ollama vs backend flow
  let sessionToken: string | null = null;
  if (provider === "ollama") {
    sessionToken = await getCredential("backend_session");
  }

  try {
    let endpoint = `${config.baseUrl}/chat/completions`;
    let headers: Record<string, string> = {
      "Content-Type": "application/json",
      Authorization: `Bearer ${config.apiKey}`,
    };
    if (provider === "ollama") {
      const localGw = await new Promise<any>((resolve) =>
        chrome.storage.local.get(["ai_backend_url", "backendUrl"], resolve)
      );
      const backendUrl = String(
        localGw?.ai_backend_url || localGw?.backendUrl || "http://localhost:8000"
      ).replace(/\/+$/, "");
      const backendOrigin = new URL(backendUrl);
      const localBackend = backendOrigin.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]", "::1"].includes(backendOrigin.hostname);
      if ((!localBackend && backendOrigin.protocol !== "https:") || backendOrigin.username || backendOrigin.password || backendOrigin.search || backendOrigin.hash) {
        throw new Error("Use HTTPS for a remote backend gateway. HTTP is permitted only for localhost.");
      }
      if (sessionToken) {
        endpoint = `${backendUrl}/api/v1/ai/chat/completions`;
        headers = { "Content-Type": "application/json", Authorization: `Bearer ${sessionToken}` };
      } else {
        // Direct local Ollama via extension service worker when no backend session is saved.
        // Use Ollama's native /api/chat endpoint (not the OpenAI-compatible /v1/chat/completions).
        endpoint = "http://127.0.0.1:11434/api/chat";
        headers = { "Content-Type": "application/json" };
      }
    }
    const isOllamaDirect = provider === "ollama" && !sessionToken;

    const ollamaOptions = isOllamaDirect
      ? { temperature, num_predict: config.maxTokens }
      : undefined;

    // Build request body based on whether this is direct Ollama call or backend/API
    const requestBody: any = {
      model: selectedModel,
      messages: [
        { role: "system", content: getSystemPrompt(aiContext || "") },
        { role: "user", content: prompt },
      ],
      stream: false,
    };

    if (isOllamaDirect) {
      // Ollama native API: temperature and num_predict at top level
      requestBody.temperature = temperature;
      requestBody.num_predict = config.maxTokens;
    } else if (!sessionToken && provider === "ollama") {
      // Direct Ollama via backend gateway (sessionToken path uses backend's adapter)
      requestBody.temperature = temperature;
      requestBody.max_tokens = config.maxTokens;
    } else {
      // OpenAI-compatible API format
      requestBody.temperature = temperature;
      requestBody.max_tokens = config.maxTokens;
    }

    const response = await fetch(endpoint, {
      method: "POST",
      headers,
      body: JSON.stringify(requestBody),
    });

    if (!response.ok) {
      const error = await response.text();
      if (provider === "ollama" && (response.status === 401 || response.status === 403)) {
        throw new Error("Your backend session is missing or expired. Sign in to JobPilot and replace the session token in AI Settings.");
      }
      console.error("[JobPilot Pro] AI API error:", error);
      throw new Error(`AI API error: ${response.status}`);
    }

    const data = await response.json();

    // Extract content - format depends on response path:
    // - Backend gateway normalizes to OpenAI format (choices[0].message)
    // - Direct Ollama returns native format (message)
    let content = "";
    let usage = { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 };

    if (sessionToken) {
      // Backend gateway response - OpenAI compatible format
      content = data.choices?.[0]?.message?.content || "";
      usage = data.usage || { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 };
    } else {
      // Direct Ollama native format
      content = data.message?.content || "";
      usage = {
        prompt_tokens: data.prompt_eval_count || 0,
        completion_tokens: data.eval_count || 0,
        total_tokens: (data.prompt_eval_count || 0) + (data.eval_count || 0),
      };
    }

    return {
      content,
      confidence: 0.8, // Default confidence; AI can provide specific confidence
      usage: {
        promptTokens: usage.prompt_tokens || 0,
        completionTokens: usage.completion_tokens || 0,
        totalTokens: usage.total_tokens || 0,
      },
    };
  } catch (error) {
    console.error("[JobPilot Pro] AI answer generation error:", error);
    throw error;
  }
}

/**
 * Build the prompt for AI processing
 */
function buildPrompt(
  question: string,
  profile: any,
  context: string
): string {
  const contextDescriptions: Record<string, string> = {
    "job_match_analysis": "This is a job matching analysis where you need to analyze the compatibility between a job description and a candidate profile.",
    "screening_question": "This is a screening question from a job application. You need to generate a concise, professional answer based on the candidate's verified profile information.",
    "cover_letter": "This is for generating a cover letter for a specific job application.",
    "resume_optimization": "This is for optimizing a resume for a specific job description.",
    "interview_preparation": "This is for preparing interview questions and answers based on the job and candidate profile.",
  };

  const contextDesc = contextDescriptions[context] || "This is a general AI question.";

  const profileSection = profile
    ? `\nCandidate Profile:\n${JSON.stringify(profile, null, 2)}`
    : "";

  const jobSection = question.includes("Job Description")
    ? `\nJob Description:\n${question}`
    : "";

  return `You are a professional career coach and AI assistant helping a job candidate.

${contextDesc}

Here is the candidate's profile:
${profileSection}

${jobSection}

The user's question:
${question}

Please provide a comprehensive, accurate answer using ONLY the information in the candidate's profile. Do not invent or assume any information that is not in the profile.`
    .trim();
}

/**
 * Get the system prompt for AI processing
 */
function getSystemPrompt(context: string): string {
  const prompts: Record<string, string> = {
    "job_match_analysis":
      "You are a job matching expert. Analyze job descriptions and candidate profiles to provide match scores and recommendations.",
    "screening_question":
      "You are a career assistant helping candidates answer screening questions. Be concise, professional, and accurate.",
    "cover_letter":
      "You are a professional cover letter writer. Generate personalized, compelling cover letters.",
    "resume_optimization":
      "You are an expert resume writer and ATS specialist. Optimize resumes for job descriptions.",
    "interview_preparation":
      "You are an interview coach helping candidates prepare for job interviews.",
    default: "You are a helpful AI assistant.",
  };

  return prompts[context] || prompts.default;
}

/**
 * Generate a screening question answer
 */
export async function generateScreeningAnswer(
  question: string,
  profile: any,
  context: { jobId?: string; jobTitle?: string; company?: string }
): Promise<AIAnswer> {
  const jobContext = context.jobId
    ? `Job ID: ${context.jobId}${context.jobTitle ? `, Job Title: ${context.jobTitle}` : ""}${context.company ? `, Company: ${context.company}` : ""}`
    : "";

  return generateAIAnswer({
    question,
    profile,
    context: "screening_question",
    jobId: context.jobId,
    model: "qwen2.5:3b",
    temperature: 0.4,
  });
}

/**
 * Generate a job match recommendation
 */
export async function generateJobMatch(
  job: any,
  profile: any
): Promise<AIAnswer> {
  return generateAIAnswer({
    question: `
Job Title: ${job.title || "N/A"}
Company: ${job.company || "N/A"}
Location: ${job.location || "N/A"}
Salary: ${job.salary || "N/A"}

Job Description: ${job.description || "N/A"}

Candidate Profile: ${JSON.stringify(profile)}

Please analyze the match between this job and the candidate. Provide:
1. Match score (0-100)
2. Strengths (matching skills, experience, etc.)
3. Gaps (missing skills, requirements)
4. Recommendation (apply, review, skip)
5. Priority level (High, Medium, Low)
`,
    profile,
    context: "job_match_analysis",
  });
}

/**
 * Generate a cover letter
 */
export async function generateCoverLetter(
  job: any,
  resume: any,
  profile: any
): Promise<AIAnswer> {
  const context = `
Job Title: ${job.title || "N/A"}
Company: ${job.company || "N/A"}
Job Description: ${job.description || "N/A"}

Relevant Resume Sections:
${resume?.summary || "N/A"}
${resume?.experience?.map((e: any) => `${e.title} at ${e.company} (${e.duration}): ${e.summary}`).join("\n") || "N/A"}
${resume?.education?.map((e: any) => `${e.degree} at ${e.institution} (${e.year})`).join("\n") || "N/A"}
${resume?.skills?.join(", ") || "N/A"}

Candidate Profile: ${JSON.stringify(profile)}
`;

  return generateAIAnswer({
    question: `Write a professional cover letter for this job. The letter should:
1. Be tailored to the specific job and company
2. Highlight relevant skills and experience from the resume
3. Be concise (3-4 paragraphs)
4. Have a professional tone
5. Include a call to action

${context}`,
    profile,
    context: "cover_letter",
  });
}

/**
 * Generate interview questions
 */
export async function generateInterviewQuestions(
  job: any,
  profile: any
): Promise<AIAnswer> {
  const candidates = ["technical", "behavioral", "hr", "scenario", "domain"];
  const candidate = candidates[Math.floor(Math.random() * candidates.length)];

  return generateAIAnswer({
    question: `
Job Title: ${job.title || "N/A"}
Company: ${job.company || "N/A"}

Candidate Profile: ${JSON.stringify(profile)}

Generate interview questions for a ${candidate} interview round.
Include questions and suggested answers based on the candidate's profile.
`,
    profile,
    context: "interview_preparation",
    temperature: 0.5,
  });
}
