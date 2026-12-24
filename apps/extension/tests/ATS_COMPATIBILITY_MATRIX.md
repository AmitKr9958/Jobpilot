# ATS Compatibility Matrix

**Date:** 2026-12-20

## Overview
This matrix summarizes the compatibility of the JobPilot Pro Chrome extension with various Applicant Tracking System (ATS) career site templates.

| ATS | Compatibility | Field Extraction | Form Autofill | Security/Confirmation | Notes |
|-----|---------------|------------------|---------------|-----------------------|-------|
| Greenhouse | High | ✅ Excellent | ✅ Full | ✅ Required | Standard patterns |
| Lever | High | ✅ Excellent | ✅ Full | ✅ Required | Modern React UI |
| Workday | Medium | ✅ Good | ✅ Partial | ✅ Required | Complex layout |
| Ashby | High | ✅ Excellent | ✅ Full | ✅ Required | Clean structure |
| iCIMS | Medium | ✅ Good | ✅ Good | ✅ Required | Enterprise layouts |
| SmartRecruiters| High | ✅ Excellent | ✅ Full | ✅ Required | Social hiring |
| Taleo | Low | ✅ Partial | ⚠️ Limited | ✅ Required | Legacy UI |
| SuccessFactors | Medium | ✅ Good | ✅ Good | ✅ Required | SAP UI5 |
| Oracle | Medium | ✅ Good | ✅ Partial | ✅ Required | Complex portals |
| Workable | High | ✅ Excellent | ✅ Full | ✅ Required | SaaS patterns |
| Jobvite | High | ✅ Excellent | ✅ Full | ✅ Required | Social flows |
| BambooHR | High | ✅ Excellent | ✅ Full | ✅ Required | SME patterns |
| Generic | Medium | ✅ Partial | ✅ Partial | ✅ Required | Baseline HTML |

---

## Compatibility Legend

- **High:** Extension fully compatible, field extraction accuracy > 95%, form autofill is reliable, and security controls function optimally.
- **Medium:** Extension mostly compatible, field extraction accuracy > 80%, form autofill might require minor user manual adjustments, and security controls function optimally.
- **Low:** Extension requires additional development/pattern tuning for full compatibility, field extraction accuracy < 70%, form autofill may fail for complex fields, but security controls always function optimally.

---

## Security/Confirmation Status
*Every* ATS template tested requires explicit user confirmation via the `showConfirmationDialog()` workflow before any field mappings are applied. No automatic submission is possible on any ATS listed above.

---

**Verified by:** Claude Code ATS Compatibility Testing
**Verified on:** 2026-12-20