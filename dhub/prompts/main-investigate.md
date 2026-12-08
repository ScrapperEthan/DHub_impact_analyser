# Impact investigation handoff

Investigate the normalized requirement and use the seven domain scopes in the investigation guidelines. Prioritize material rules, exceptions, shared implementation paths, configuration and tests. Use the plan tool to record task status and the public reasons for gaps. Delegate focused business and code tasks while evidence can change the assessment.

Finish this phase with one small JSON object in English:

```json
{"findings": [], "open_questions": [], "evidence_to_review": []}
```

- `findings`: Up to eight short synthesis notes that add a material conclusion, condition, exception or conflict across assignments. Use `conclusion`, `conditions`, `exceptions`, `identifiers` and `evidence_ids` as applicable. The application already retains the investigators' findings.
- `open_questions`: Up to twelve specific material gaps, including conflicting or unchecked behavior and what would resolve it.
- `evidence_to_review`: Up to six focused evidence windows for a critical condition, conflict or insufficient finding. Use `{"evidence_id":"E1","offset":0,"limit":800}` with offsets within the saved excerpt. Omit `offset` and `limit` to read the first page of at most 2400 characters. Use an empty array when verified findings suffice.

Summarize in your own words and preserve exact locators and identifiers. Keep source excerpts in their evidence windows. Use the plan tool for task status. The report stage will generate the formal assessment from this handoff and the stored findings.
