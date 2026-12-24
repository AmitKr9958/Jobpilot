# JobPilot Pro - Synthetic Career Website Lab

This synthetic career website lab provides a comprehensive test environment for validating the JobPilot Pro Chrome extension across diverse job application scenarios.

## Overview

- **30 Fictional Companies** with unique brand identities
- **10 ATS-Style Templates** simulating real application systems
- **50+ Application Scenarios** covering edge cases and real-world patterns

## Security Compliance

This lab is designed for testing only:
- ✅ NO real company data is used
- ✅ NO actual submissions are sent
- ✅ All forms have clear "TEST MODE" indicators
- ✅ Confirmation dialogs require explicit user action

## Directory Structure

```
career-website-lab/
├── README.md                          # This file
├── companies/                         # 30 fictional company implementations
│   ├── company-01/                    # Each company has career.html
│   ├── company-02/
│   └── ...
├── ats-templates/                     # 10 ATS template implementations
│   ├── ats-template-01-greenhouse/
│   ├── ats-template-02-lever/
│   └── ...
├── scenarios/                         # 50+ application test scenarios
│   ├── scenario-001-initial-application.json
│   └── ...
└── config/
    ├── chrome-extension-test.mjs        # Chrome loading script
    └── test-runner.mjs                  # Test orchestration
```

## ATS Templates

1. **Greenhouse** - Common interview question formats, multiple-step process
2. **Lever** - Minimalist design, structured questions
3. **Workday** - Complex multi-step forms with file uploads
4. **SmartRecruiters** - Job board style listings
5. **Ashby** - Modern async-friendly forms
6. **ICIMS** - Enterprise-style with security checks
7. **BambooHR** - HRIS-integrated applications
8. **Jobvite** - Social media integration forms
9. **Taleo** - Oracle's legacy enterprise ATS
10. **Workable** - Modern startup-friendly ATS

## Running Tests

```bash
# Load extension in Chrome
node tests/career-website-lab/config/chrome-extension-test.mjs

# Run specific scenario
npx playwright test tests/career-website-lab/scenarios/...
```

## Test Data

All test data uses synthetic/fictional information. See `config/test-data.js` for the test profile.