import { GoogleGenerativeAI } from "@google/generative-ai"

const API_KEY = process.env.GEMINI_API_KEY

if (!API_KEY) {
  throw new Error("GEMINI_API_KEY not set. Get free key from https://aistudio.google.com")
}

const genAI = new GoogleGenerativeAI(API_KEY)

export const gemini = genAI.getGenerativeModel({
  model: "gemini-1.5-flash",
  generationConfig: {
    temperature: 0.3,
    maxOutputTokens: 2048,
  }
})

export async function generateJSON<T>(prompt: string): Promise<T> {
  const result = await gemini.generateContent(prompt)
  const text = result.response.text()
  try {
    return JSON.parse(text.replace(/```json|```/g, "").trim())
  } catch {
    const match = text.match(/\{[\s\S]*\}/)
    if (match) return JSON.parse(match[0])
    throw new Error(`Failed to parse JSON from Gemini: ${text}`)
  }
}

export async function generateText(prompt: string): Promise<string> {
  const result = await gemini.generateContent(prompt)
  return result.response.text()
}