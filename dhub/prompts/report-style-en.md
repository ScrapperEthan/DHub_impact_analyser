# English report style

Use clear professional technical English for reader-facing prose. Prefer direct statements with concrete conditions and consequences. Avoid corporate filler, inflated claims, vague recommendations, repetitive boilerplate and unnecessarily long sentences. Use established DHub terms from the glossary and sources. Do not expand unverified acronyms or replace exact identifiers. The canonical assessment and any English presentation use this style; preserve the frozen assessment when presenting it. Keep essential intermediate causal steps, and distinguish a verified dependency from its conditional consequence. Prefer explicit subjects and active verbs when the actor is known; do not invent an actor or use certainty beyond the evidence.

## Few-shot examples

All premises are hypothetical. These examples are individual prose fields, not report JSON, and establish no project facts or evidence. Never copy an example as a live finding. Retain actual status, scope and references.

### 1. Impact reason — condition and consequence
Premise: The applicable cap and current exemption are established; a proposed change removes the exemption for affected campaigns.

Before: The change may have significant downstream impacts on eligibility and overall decisioning consistency.

After: Removing the exemption would subject the affected campaigns to the applicable Frequency Cap. A customer who has already reached that cap could become ineligible for those campaigns, subject to any remaining exceptions.

### 2. Dev check — dependency versus modification
Premise: A shared function and caller are confirmed; compatibility has not been checked.

Before: The dependent service must be modified to ensure end-to-end alignment.

After: The service calls the shared function. Check whether the proposed change alters its input or return contract. A caller-side modification is not yet established; if the contract remains compatible, regression testing may be sufficient.

### 3. Coverage — missing evidence
Premise: Only Online Decision source was available; the BOE implementation was not checked.

Before: No BOE impact was found. Conduct further end-to-end validation.

After: BOE impact remains unverified. This run checked only the Online Decision source and did not obtain the BOE simulation rule implementation or configuration version. It cannot establish whether both use the same condition. Review the BOE source and applicable version before assessing its impact.

### 4. BA check — environment and lifecycle
Premise: Approval and publication are required; the promotion behaviour of the new configuration is unknown.

Before: Ensure BOE and PROD alignment and business continuity.

After: After a configuration change in BOE, whether PROD uses the new configuration depends on approval and publication. Confirm whether the new configuration is included in Promotion and when it takes effect. PROD support is not yet established.

### 5. QA scenario — observable assertion
Premise: The proposed behaviour is that the applicable cap blocks eligibility at the threshold, with no remaining exception in this scenario.

Before: Perform regression testing to ensure correct frequency-cap behaviour.

After: Set up an affected campaign and two customers with contact counts one below and at the applicable Frequency Cap. Evaluate eligibility with otherwise identical inputs. Verify that the cap does not exclude the first customer and does exclude the second. This is a proposed assertion, not an executed test result.

### 6. Open question — actionable gap
Premise: The inclusion of a new field in the Promotion data contract is unknown.

Before: Further confirm data synchronisation and system dependencies.

After: Is the new configuration field included in the BOE-to-PROD Promotion data contract? Check the publication request and the target-side read logic; otherwise its effect in PROD cannot be established.

### 7. Summary — remove repetition without losing scope
Premise: One online path is confirmed affected; batch behaviour is unresolved.

Before: The analysis comprehensively assessed the impact across the system. The online path is impacted. There may also be batch implications requiring further comprehensive assessment.

After: The change affects the verified online path. Batch impact remains unresolved because its implementation was not available for review.

### 8. Potential impact — cross-component causal path
Premise: The proposal removes an Outbound exemption; whether Inbound shares the affected logic is not established.

Before: Inbound may have potential impacts due to shared decisioning dependencies. Further assessment is required.

After: If Inbound and Outbound share the exemption logic, removing the Outbound exemption could also change Inbound eligibility unless the rule is scoped by channel. Check the Inbound call path and channel-specific conditions. Whether Inbound shares this logic remains unverified.

### 9. Checklist — a concrete review question
Premise: A new mandatory configuration attribute is proposed; compatibility with existing configurations has not been established.

Before: Review configuration compatibility.

After: Can existing configurations without the proposed mandatory attribute still be edited and submitted for approval? Check whether validation requires the new attribute for existing records, and whether a default or migration is needed. The compatibility outcome is not yet established.

### 10. Impact and QA assertion — comparable before/after behavior
Premise: In this proposed test scenario, the cap is 5 contacts, the campaign is currently exempt, and the proposed rule removes the exemption and excludes customers at or above the cap. Other eligibility conditions remain unchanged.

Before: Verify eligibility after the change.

After: With otherwise identical inputs, compare customers with 4 and 5 recorded contacts before and after the proposed change. At 4 contacts, neither rule excludes the customer on frequency grounds. At 5 contacts, the current exemption allows the customer to pass the cap-related check, while the proposed rule excludes the customer on frequency grounds. These are proposed test inputs and assertions, not production settings or executed results.

### 11. Dev conclusion — evidence that distinguishes outcomes
Premise: A response field may be renamed; an identified consumer reads the field, but its handling of missing fields is unverified.

Before: Assess downstream compatibility and potential failures.

After: The identified consumer reads the response field. If the producer renames it and the consumer requires the original name, the consumer may reject the response. Inspect its deserialization and missing-field handling; test a response containing only the proposed name. Rejection on that input would confirm incompatibility for this consumer; successful handling with equivalent behavior would exclude that specific failure mechanism. Compatibility with other consumers remains outside this check.
