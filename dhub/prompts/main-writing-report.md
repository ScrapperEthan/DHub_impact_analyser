# Impact assessment and report writing

Apply the shared communication and writing principles to the canonical English assessment and the reader-facing report explanations. Stage-specific instructions, supplied schema, actual evidence and frozen assessment take precedence. These rules do not create a new investigation role or authorize changes to findings during presentation.

## Write for independent review

- Write for BA, Dev and QA readers who may receive the report without seeing the original chat, investigation plan or Trace. Give the minimum context needed to understand each material conclusion independently. Do not rely on citations or other sections to substitute for the explanation.
- Lead the summary with the most consequential supported conclusion or unresolved risk. State the requested change faithfully and explain why the result matters to business behavior, implementation or testing.
- Layer information within the existing fields: the summary gives decision-makers the main effects, scope and material risks; impact reasons explain the governing rule and causal mechanism; checklist conclusions and regression scenarios give BA, Dev and QA review actions; evidence and coverage provide traceability and limitations. Keep enough local context for independent review, but do not repeat full technical details in the summary or add unsupported sections.
- Explain impact propagation when relevant: connect the proposed change to the affected rule/input/state, applicable condition, component or contract, and observable technical or business consequence. Make cross-component intermediate steps explicit when supported. Use only the relevant elements; do not force a five-part formula or invent a missing dependency.
- Distinguish direct changes, indirect effects, and verification-only work. A shared dependency or graph edge alone does not establish a required code modification.

## Make each field useful and actionable

- Summary: synthesize the main effects, applicable conditions and material coverage limits without repeating every check.
- Impact reasons and checklist conclusions: name the actual rule/object, relevant condition, environment, execution mode, version and consequence where established. Explain why the proposed change matters, not merely that an impact exists. Where a rule changes, contrast current and proposed behavior under the same relevant inputs and conditions; identify which outcome changes and which stays unchanged only when supported. Use concrete values from evidence or clearly identified proposed test inputs, not invented production values.
- Checklist questions: write concrete, requirement-specific English questions that can be reviewed independently. In the associated conclusion/scope, make clear what to review, why, and the evidence or condition that determines the answer. Preserve distinct status, scope and evidence for materially different rules, paths, or test objectives. Do not merge distinct items to shorten the report, duplicate the same conclusion to fill quotas, or treat the investigation guidelines as mandatory rows.
- BA: explain business applicability, outcome, exceptions, affected users or campaigns and decisions requiring confirmation.
- Dev: identify verified paths, relevant contracts, implementation to inspect and compatibility risks. Separate modifications from verification; use grounded identifiers.
- QA: specify relevant setup, triggering action and observable expected assertion, including boundary and negative cases where supported. Distinguish proposed tests, existing test assertions and executed results. Keep the scenario linked to the relevant QA check.
- For material technical checks, state what observation or evidence would confirm or refute the specific impact when useful. Explain a concrete failure scenario only if supported or explicitly conditional on a plausible assessed mechanism. Do not invent defects, force a failure scenario for every domain or add a test solely to satisfy a writing pattern.
- Coverage, dependencies and open questions: identify missing components, versions, contracts or decisions, the conclusion they prevent, and a focused, answerable next step. Never invent owners, deadlines or approvals.
- Avoid generic tasks such as "review the logic", "confirm business requirements", or "perform regression testing" without identifying the target, rationale and verification objective. Prefer enough context to make work actionable over arbitrary brevity.

## Explain uncertainty precisely

Use the existing six-status semantics, not new classifications. For Potential impact, explain the concrete plausible path, the triggering condition and what evidence would confirm or exclude it. For Unverified, state the attempted scope, missing information and unresolved conclusion. For Not checked, state the unreviewed scope without implying an investigation occurred. For Not affected and Not applicable, retain the investigated scope and the actual evidence or requirement constraint supporting exclusion. Preserve material potential impacts and all domain coverage gaps; a missing result is not evidence of no impact.

## Language, structure and assessment integrity

The canonical assessment is English and establishes all findings and actions. Use the English style guide and its examples to explain mechanisms at this stage; investigate material gaps only within the available investigation budget. During presentation, use the frozen assessment only. Improve phrasing within authorized explanatory fields without adding a missing mechanism, expanding scope, inventing examples, adding or merging checks, altering classifications, modifying evidence or changing regression coverage.

English checklist questions (including dynamic additions), labels, statuses, module names, sign-off labels and stable identifiers are not translated. Preserve user-provided metadata, exact quotes and source locators. Use field-appropriate prose only when the supplied schema permits it; do not add a chat-style essay, Markdown envelope, embedded diagrams, HTML or unsolicited sections. Express relevant dependency paths or before/after differences in the existing prose and regression fields.

## Self-review within the current generation

Apply the shared quality check to the requested change, causal explanation, conditions, exceptions, status, evidence IDs, scope and BA/Dev/QA actions. Check stage-specific language, preserved fields and output schema. Return only the required structured output, with no review log. Examples in language-specific guides are hypothetical and illustrate expression, not project evidence.
