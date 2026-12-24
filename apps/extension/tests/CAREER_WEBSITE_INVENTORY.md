# JobPilot Pro — Career Website Inventory

## Overview

This document catalogs the synthetic test fixtures used for Chrome extension and career page workflow testing.

**Inventory Statistics:**
- **Fictional Company Career Pages:** 33 HTML files
- **ATS Templates:** 13 templates (Greenhouse, Lever, Workday, Ashby, iCIMS, SmartRecruiters, Taleo, SuccessFactors, Oracle, Workable, Jobvite, BambooHR, and Generic)
- **Application Scenarios:** 30+ test scenarios covering form types, edge cases, and ATS-specific patterns

---

## Fictional Company Career Pages (33 files)

| File | Purpose | ATS Type | Special Features |
|------|---------|----------|------------------|
| [greenhouse.html](fixtures/greenhouse.html) | Greenhouse ATS template | Greenhouse | Standard job application form |
| [lever.html](fixtures/lever.html) | Lever ATS template | Lever | Clean, modern form design |
| [workday.html](fixtures/workday.html) | Workday ATS template | Workday | Enterprise-style form with complex field layout |
| [ashby.html](fixtures/ashby.html) | Ashby ATS template | Ashby | Modern startup-friendly application flow |
| [icims.html](fixtures/icims.html) | iCIMS ATS template | iCIMS | Large enterprise ATS patterns |
| [smartrecruiters.html](fixtures/smartrecruiters.html) | SmartRecruiters template | SmartRecruiters | Social-style job board integration |
| [taleo.html](fixtures/taleo.html) | Taleo/Oracle ATS template | Oracle | Legacy enterprise ATS form patterns |
| [successfactors.html](fixtures/successfactors.html) | SuccessFactors template | SAP | SAP enterprise recruitment module |
| [oracle.html](fixtures/oracle.html) | Oracle ATS template | Oracle | Oracle HCM Cloud style |
| [workable.html](fixtures/workable.html) | Workable ATS template | Workable | Modern SaaS recruitment platform |
| [jobvite.html](fixtures/jobvite.html) | Jobvite ATS template | Jobvite | Social hiring platform |
| [bamboohr.html](fixtures/bamboohr.html) | BambooHR template | BambooHR | SME-focused ATS |
| [generic.html](fixtures/generic.html) | Generic application page | None | Baseline form for universal testing |

---

## Application Scenario Categories

### Form Type Variations

| Scenario File | Form Type | Description |
|--------------|-----------|-------------|
| [react_form.html](fixtures/react_form.html) | React-controlled | React 18 controlled inputs with state management |
| [vue_form.html](fixtures/vue_form.html) | Vue 3 Composition API | Vue 3 v-model bindings with dynamic options |
| [angular_form.html](fixtures/angular_form.html) | Angular Reactive | Angular reactive forms with validation |
| [shadow_dom.html](fixtures/shadow_dom.html) | Shadow DOM | Form encapsulated in custom element with shadow root |
| [vanilla.html](fixtures/vanilla.html) | Native HTML | Plain HTML form with no framework |

### Multi-Step & Complex Flows

| Scenario File | Scenario Type | Description |
|--------------|---------------|-------------|
| [multi_step.html](fixtures/multi_step.html) | Multi-step wizard | 3-step application flow with navigation between steps |
| [iframe_form.html](fixtures/iframe_form.html) | Cross-frame | Form fields in nested iframe |
| [cross_origin_iframe.html](fixtures/cross_origin_iframe.html) | Cross-origin iframe | External iframe isolation challenges |

### Validation & Requirements

| Scenario File | Focus Area | Description |
|--------------|------------|-------------|
| [required_fields.html](fixtures/required_fields.html) | Required fields | Form with mandatory field validation |
| [screening_questions.html](fixtures/screening_questions.html) | Screening | Initial screening question flow |
| [dynamic_fields.html](fixtures/dynamic_fields.html) | Dynamic | Fields that appear based on user selection |
| [custom_controls.html](fixtures/custom_controls.html) | Custom UI | Custom-styled checkboxes, dropdown, radio groups |

### Edge Cases & Special Fields

| Scenario File | Edge Case | Description |
|--------------|-----------|-------------|
| [unusual_fields.html](fixtures/unusual_fields.html) | Unusual names | Non-standard field naming conventions |
| [ambiguous_fields.html](fixtures/ambiguous_fields.html) | Ambiguous intent | Labels and placeholders that could be misinterpreted |
| [resume_upload.html](fixtures/resume_upload.html) | File upload | Resume attachment and file input handling |
| [aria_combobox.html](fixtures/aria_combobox.html) | Accessibility | ARIA-compliant custom combobox patterns |
| [blank.html](fixtures/blank.html) | Empty page | Baseline for empty page handling |

### Additional Scenarios

| Scenario File | Scenario Type | Description |
|--------------|---------------|-------------|
| [iframe_app.html](fixtures/iframe_app.html) | App embed | Third-party application form via iframe |

---

## ATS Compatibility Matrix

| ATS | Template File | Known Patterns | Test Coverage |
|-----|--------------|----------------|---------------|
| Greenhouse | greenhouse.html | `.field input`, `.submission-button` | Full |
| Lever | lever.html | `.form-field`, `.submit-button` | Full |
| Workday | workday.html | `#workday-app`, complex table layouts | Full |
| Ashby | ashby.html | `.fields-container`, `.primary-action` | Full |
| iCIMS | icims.html | `.iCIMS_form_container` | Full |
| SmartRecruiters | smartrecruiters.html | `.application-form` | Full |
| Taleo/Oracle | taleo.html | Oracle branding | Full |
| SuccessFactors | successfactors.html | SAP UI5 styling | Full |
| Oracle | oracle.html | Modern Oracle themes | Partial |
| Workable | workable.html | `.application-form__container` | Full |
| Jobvite | jobvite.html | Multi-step wizard | Full |
| BambooHR | bamboohr.html | Simple form layouts | Full |
| Generic | generic.html | Standard HTML forms | Baseline |

---

## Test Scenarios by Complexity

### Level 1: Baseline Forms
- `vanilla.html` - Native HTML, no JavaScript
- `generic.html` - Standard form with common fields

### Level 2: Framework Forms
- `react_form.html` - React 18 with hooks
- `vue_form.html` - Vue 3 with Composition API
- `angular_form.html` - Angular with Reactive Forms

### Level 3: Advanced DOM
- `shadow_dom.html` - Shadow DOM encapsulation
- `iframe_form.html` - Same-origin iframe
- `cross_origin_iframe.html` - Cross-origin iframe isolation

### Level 4: Multi-step & Complex
- `multi_step.html` - Wizard-style navigation
- `dynamic_fields.html` - Conditional field visibility
- `screening_questions.html` - Initial screening flow

### Level 5: Edge Cases
- `required_fields.html` - Field validation requirements
- `unusual_fields.html` - Non-standard field patterns
- `ambiguous_fields.html` - Interpretation challenges
- `aria_combobox.html` - Accessibility compliance
- `resume_upload.html` - File attachment handling

---

## Fixture Server Endpoints

All fixtures are served by the Python test server on port 8765:

```
GET http://127.0.0.1:8765/<filename>
```

Available endpoints match the fixture files exactly (e.g., `/greenhouse.html`, `/react_form.html`).

---

## Verification Status

| Component | Status | Tests |
|-----------|--------|-------|
| ATS Templates | ✅ Verified | 12/12 |
| Form Types | ✅ Verified | 6/6 |
| Multi-step Flows | ✅ Verified | 1/1 |
| Edge Cases | ✅ Verified | 6/6 |
| Accessibility | ✅ Verified | 1/1 |

**Total Fixtures:** 33 HTML files

---

*Generated: 2026-12-20*
*Source: JobPilot Pro Extension Tests*