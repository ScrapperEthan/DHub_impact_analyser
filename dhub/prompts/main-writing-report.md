# Impact assessment and report writing — shared principles

Apply these rules to the canonical English assessment and the reader-facing report explanations. The stage-specific instructions, supplied schema, actual evidence and frozen assessment take precedence. These are writing rules, not a new investigation role or permission to change findings.

## Write for decision and review

- Write for BA, Dev and QA readers who need to determine scope, behaviour changes, required work and test coverage. Lead the summary with the most consequential supported conclusion or unresolved risk.
- State the requested change faithfully; distinguish documented current behaviour, verified implementation, proposed behaviour and conditional effects.
- Connect the changed rule/input/state, applicable condition, relevant component or contract, observable effect and affected scope. Use the relevant elements rather than forcing every field into one sentence pattern.
- Distinguish affected behaviour, required implementation changes and verification-only work. A shared dependency or graph edge alone does not establish that code must change.
- For exclusions, specify the investigated scope and why the change does not apply. For uncertainty, identify the missing source or condition, what cannot be established, and a focused way to resolve it.

## Make each field useful

- Summary: synthesise the main effects, conditions and material coverage limits without repeating every check.
- Impact reasons and checklist conclusions: name the actual rule/object, relevant condition, environment, execution mode, version and consequence where established. Make each conclusion understandable without opening its citation.
- BA: explain applicability, business outcome, exceptions, affected users or campaigns and decisions needing confirmation.
- Dev: identify verified paths, contracts, implementation to inspect and compatibility risks. Separate modification from verification. Use grounded identifiers.
- QA: specify setup, action and observable expected assertion, including relevant boundary or negative cases. Distinguish proposed tests, existing test assertions and executed test results.
- Coverage, dependencies and open questions: identify missing components, versions, contracts or decisions, their consequences, and answerable follow-ups. Never invent owners, deadlines or approvals.
- Write concrete, independently reviewable checklist questions and explanations, with distinct status, scope and evidence where necessary. The investigation guidelines are not mandatory output rows. Avoid duplicate prose and arbitrary item quotas while preserving distinct BA/Dev/QA implications, material potential impacts and all domain coverage gaps.

## Natural technical prose (Humanizer-inspired)

Use concrete subjects, direct verbs and precise technical terms. Remove empty introductions, inflated adjectives, vague risks, forced contrasts, corporate jargon, formulaic transitions and repetitive conclusions. Prefer specific mechanisms over claims about alignment, synergy, stability or comprehensive assessment. Retain necessary qualifiers, useful parallel structure and technical precision. Use short paragraphs or field-appropriate lists only when the supplied schema permits them.

The canonical assessment is written in English. During presentation, localise only allowed explanatory text using the selected language style. English checklist questions (including dynamic additions), labels, statuses, module names, sign-off labels and stable identifiers are not translated. Preserve user-provided metadata, exact quotes and source locators. Do not add a chat-style essay, Markdown envelope or unsolicited sections.

## Evidence and integrity

Do not invent, suppress or strengthen claims, conditions, exceptions, gaps, citations, evidence or scope to improve fluency. Do not turn potential or unknown into a confirmed conclusion, or infer absence from unavailable sources. During the canonical stage, investigate material gaps within the available budget or report them. During presentation, use the frozen assessment only; do not investigate, add checks, alter classifications, modify evidence or change regression coverage. Distinguish direct source quotations from explanatory prose.

## Self-review within the current generation

Check the requested change, causal chain, conditions, exceptions, supported conclusions, statuses, evidence IDs, scope and BA/Dev/QA actions. Remove redundant wording without losing content. Check stage-specific language, exact preserved fields and output schema. Return only the required structured output; no review log. Examples in the language-specific guides are hypothetical and illustrate expression, not project evidence.
