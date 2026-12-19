/**
 * Form field detection, semantic mapping and safe assisted autofill.
 *
 * IMPORTANT: this module never submits a form. It only sets field values and
 * dispatches input/change events so the page's own validation can run.
 */

import { isSensitiveField } from "./field-classifier";

export interface FormField {
  id: string;
  name: string;
  type: string;
  label: string;
  placeholder: string;
  required: boolean;
  options: string[];
  tag: string;
}

export interface FieldMapping {
  fieldId: string;
  fieldName: string;
  value: any;
  filled?: boolean;
}

export const FIELD_ID_ATTR = "data-jobpilot-field-id";

const SEMANTIC_RULES: Array<{ key: string; words: string[] }> = [
  { key: "fullName", words: ["full name", "fullname", "name", "candidate name"] },
  { key: "firstName", words: ["first name", "firstname", "given name"] },
  { key: "lastName", words: ["last name", "lastname", "surname", "family name"] },
  { key: "email", words: ["email", "e-mail", "mail"] },
  { key: "phone", words: ["phone", "mobile", "contact number", "telephone"] },
  { key: "location", words: ["location", "city", "current location", "address"] },
  { key: "currentDesignation", words: ["current designation", "current title", "current position", "designation", "job title"] },
  { key: "company", words: ["current company", "employer", "current employer", "company name"] },
  { key: "totalExperience", words: ["total experience", "experience in years", "years of experience", "total years"] },
  { key: "relevantExperience", words: ["relevant experience", "relevant years"] },
  { key: "education", words: ["education", "qualification", "degree", "highest qualification"] },
  { key: "linkedInUrl", words: ["linkedin", "linked in"] },
  { key: "portfolio", words: ["portfolio", "website", "github"] },
  { key: "noticePeriod", words: ["notice period", "notice"] },
  { key: "expectedSalary", words: ["expected salary", "salary expectation", "ctc expectation", "desired compensation"] },
  { key: "workAuthorization", words: ["work authorization", "work permit", "authorized to work"] },
  { key: "coverLetter", words: ["cover letter", "additional message", "why are you interested"] },
];

/** Infer a semantic key from visible labels and attributes. */
export function inferFieldName(haystack: string): string {
  const h = (haystack || "").toLowerCase();
  for (const rule of SEMANTIC_RULES) {
    if (rule.words.some((w) => h.includes(w))) return rule.key;
  }
  return "other";
}

/** Collect a field's visible label text. */
function readLabel(el: Element): string {
  const id = el.getAttribute("id");
  if (id) {
    const label = document.querySelector(`label[for="${CSS.escape(id)}"]`);
    if (label?.textContent?.trim()) return label.textContent.trim();
  }
  const wrapping = el.closest("label");
  if (wrapping?.textContent?.trim()) return wrapping.textContent.trim();
  const aria = el.getAttribute("aria-label");
  if (aria?.trim()) return aria.trim();
  return "";
}

/** Detect all fillable fields in the document and tag them with stable ids. */
export function detectFormFields(root: ParentNode = document): FormField[] {
  const selector = "input:not([type=hidden]):not([type=submit]):not([type=button]), select, textarea";
  const elements = Array.from(root.querySelectorAll(selector)) as any[];
  const fields: FormField[] = [];

  elements.forEach((el, index) => {
    const id = el.getAttribute(FIELD_ID_ATTR) || `field-${index}`;
    el.setAttribute(FIELD_ID_ATTR, id);

    const label = readLabel(el);
    const type = (el.getAttribute("type") || el.tagName.toLowerCase()).toLowerCase();
    const hint = `${label} ${el.getAttribute("name") || ""} ${el.getAttribute("id") || ""} ${el.getAttribute("placeholder") || ""}`;

    let options: string[] = [];
    if (el.tagName.toLowerCase() === "select") {
      options = Array.from((el as HTMLSelectElement).options).map((o) => `${o.value}|${o.textContent?.trim() || ""}`);
    } else if (type === "radio" || type === "checkbox") {
      // Group options are resolved lazily by name.
      const groupName = el.getAttribute("name");
      if (groupName) {
        options = Array.from(root.querySelectorAll(`input[name="${CSS.escape(groupName)}"]`)).map(
          (g) => (g as HTMLInputElement).value || g.getAttribute("id") || ""
        );
      }
    }

    fields.push({
      id,
      name: inferFieldName(hint),
      type,
      label,
      placeholder: el.getAttribute("placeholder") || "",
      required: el.required === true,
      options,
      tag: el.tagName.toLowerCase(),
    });
  });

  return fields;
}

/** Pure mapping function (no DOM) — used by the service worker and testable in Node. */
export function mapProfileToFields(profile: any, fields: FormField[]): FieldMapping[] {
  if (!profile) return [];
  const mappings: FieldMapping[] = [];
  const used = new Set<string>();

  for (const field of fields) {
    if (!field || field.type === "file" || field.name === "other") continue;
    let value: any;

    if (field.name === "fullName") value = profile.fullName || profile.name;
    else if (field.name === "firstName") value = profile.firstName || (profile.fullName || "").split(" ")[0];
    else if (field.name === "lastName") value = profile.lastName || (profile.fullName || "").split(" ").slice(1).join(" ");
    else if (field.name === "company") value = profile.currentCompany || profile.company;
    else if (field.name === "currentDesignation") value = profile.currentDesignation || profile.headline;
    else value = profile[field.name];

    if (value === undefined || value === null || value === "") continue;
    if (typeof value === "object") value = JSON.stringify(value);

    mappings.push({ fieldId: field.id, fieldName: field.name, value, filled: false });
    used.add(field.id);
  }

  return mappings;
}

function dispatch(el: Element, type: string) {
  el.dispatchEvent(new Event(type, { bubbles: true }));
}

/**
 * Apply mappings to the DOM. Never clicks submit or changes form `action`.
 */
export function applyFieldMappings(mappings: FieldMapping[], root: ParentNode = document): {
  success: boolean;
  filledFields: number;
  totalFields: number;
  skipped: string[];
} {
  const skipped: string[] = [];
  let filled = 0;
  const total = mappings.length;

  for (const mapping of mappings || []) {
    const el = root.querySelector(`[${FIELD_ID_ATTR}="${CSS.escape(mapping.fieldId)}"]`) as HTMLInputElement | null;
    if (!el) {
      skipped.push(`${mapping.fieldId}:not-found`);
      continue;
    }
    const value = String(mapping.value ?? "");
    const type = (el.getAttribute("type") || el.tagName.toLowerCase()).toLowerCase();
    const labelText = el.id
      ? el.ownerDocument?.querySelector(`label[for="${CSS.escape(el.id)}"]`)?.textContent || ""
      : el.closest("label")?.textContent || "";
    const sensitive =
      type === "password" ||
      isSensitiveField({
        type,
        name: el.getAttribute("name") || "",
        id: el.getAttribute("id") || "",
        label: labelText,
        ariaLabel: el.getAttribute("aria-label") || "",
        placeholder: el.getAttribute("placeholder") || "",
        nearbyText: el.closest("div,fieldset,li")?.textContent?.slice(0, 200) || "",
      });
    if (sensitive && (mapping as any).approved !== true) {
      skipped.push(`${mapping.fieldId}:sensitive-requires-authorization`);
      continue;
    }

    try {
      if (el.tagName.toLowerCase() === "textarea" || ["text", "email", "tel", "number", "search", "url", "date", "month"].includes(type)) {
        el.value = value;
        dispatch(el, "input");
        dispatch(el, "change");
        filled++;
      } else if (el.tagName.toLowerCase() === "select") {
        const select = el as unknown as HTMLSelectElement;
        const option = Array.from(select.options).find(
          (o) => o.value === value || o.textContent?.trim().toLowerCase() === value.toLowerCase()
        );
        if (option) {
          select.value = option.value;
          dispatch(select, "change");
          filled++;
        } else {
          skipped.push(`${mapping.fieldId}:no-matching-option`);
        }
      } else if (type === "radio") {
        const name = el.getAttribute("name");
        const radios = name
          ? Array.from(root.querySelectorAll(`input[type="radio"][name="${CSS.escape(name)}"]`)) as HTMLInputElement[]
          : [el];
        const target = radios.find((r) => r.value === value || r.getAttribute("id") === value);
        if (target) {
          target.checked = true;
          dispatch(target, "change");
          filled++;
        } else {
          skipped.push(`${mapping.fieldId}:no-matching-radio`);
        }
      } else if (type === "checkbox") {
        const checked = ["true", "1", "yes", "on"].includes(value.toLowerCase());
        el.checked = checked;
        dispatch(el, "change");
        filled++;
      } else {
        skipped.push(`${mapping.fieldId}:unsupported-${type}`);
      }
    } catch (error) {
      skipped.push(`${mapping.fieldId}:error`);
    }
  }

  return { success: skipped.length === 0, filledFields: filled, totalFields: total, skipped };
}
