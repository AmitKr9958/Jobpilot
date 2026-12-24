/**
 * Synthetic test data for JobPilot Pro career website lab
 * All data is fictional and for testing purposes only
 */

export const testProfile = {
  fullName: "Alex Chen",
  firstName: "Alex",
  lastName: "Chen",
  email: "alex.chen.test@gmail.com",
  phone: "+1 (555) 123-4567",
  location: "San Francisco, CA",
  currentDesignation: "Senior Software Engineer",
  currentCompany: "TechFlow Solutions",
  totalExperience: 5,
  linkedin: "https://linkedin.com/in/alexchen-dev",
  github: "https://github.com/alexchen-dev",
  portfolio: "https://alexchen.dev",
  education: [
    {
      degree: "Bachelor of Science",
      field: "Computer Science",
      institution: "University of California, Berkeley",
      graduationYear: 2018,
      gpa: 3.7
    }
  ],
  skills: [
    "JavaScript", "TypeScript", "React", "Node.js",
    "Python", "AWS", "Docker", "Kubernetes",
    "PostgreSQL", "MongoDB", "GraphQL", "CI/CD"
  ],
  workExperience: [
    {
      role: "Senior Software Engineer",
      company: "TechFlow Solutions",
      duration: "2021-Present",
      description: "Led frontend development for enterprise SaaS platform"
    },
    {
      role: "Software Engineer",
      company: "StartupXYZ",
      duration: "2019-2021",
      description: "Full-stack development for customer-facing products"
    }
  ],
  salaryExpectations: {
    min: 140000,
    max: 180000,
    currency: "USD",
    period: "yearly"
  },
  noticePeriod: "2 weeks"
};

export const testResumes = {
  pdfUrl: "/static/test-resume.pdf",
  pdfBase64: "JVBERi0xLjQKJcOkw7zDtsO...",
  docxUrl: "/static/test-resume.docx"
};

export const testCompanies = Array.from({ length: 30 }, (_, i) => ({
  id: `company-${String(i + 1).padStart(2, '0')}`,
  name: `TechVenture Corp ${i + 1}`,
  industry: ["Technology", "Finance", "Healthcare", "E-commerce", "SaaS"][i % 5],
  location: ["San Francisco, CA", "New York, NY", "Austin, TX", "Seattle, WA", "Remote"][i % 5],
  size: ["50-200", "200-500", "500-1000", "1000+", "Small startup"][i % 5]
}));