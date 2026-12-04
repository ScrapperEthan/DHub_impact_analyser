# BOE and PROD business context

Use this background to interpret DecisionHub requirements and identify relevant sources.

## Business environment

- BOE is the business configuration workspace. Business users create, edit, and approve configurations there before promotion. The documented Campaign lifecycle starts with a Draft in BOE and handles approval submission, approval, or rejection there.
- PROD is the production environment. Campaign Promotion is documented as running from BOE to PROD. To determine when a BOE edit affects production, verify the applicable approval and promotion steps and the version effective in PROD.
- Treat environment and function as separate dimensions. Configuration, approval, promotion, and simulation are distinct activities. BOE Simulation describes a simulation function in BOE. Verify the data and configuration used by each environment, and verify any mapping to DEV, SIT, or UAT independently. Keep the expansion of the acronym BOE unknown until a source confirms it.

## Environment semantics and verification boundaries

- Treat BOE as an offline, production-like business configuration
  workspace. It is not synonymous with DEV, SIT, or UAT, and
  must not be assumed to be an exact replica of PROD. Its
  topology, data sources, service dependencies, and degree of
  production parity must be verified independently.

- A BOE configuration change does not automatically mean that
  PROD has been updated. Distinguish configuration editing,
  approval, promotion, production version activation, and
  runtime adoption. Verify the effective PROD version and
  supporting deployment or runtime evidence before concluding
  that a change is live.

- The documented Campaign lifecycle is evidence for Campaign
  management. Do not generalize its state machine, approval
  workflow, or promotion rules to every BOE-managed object
  without checking the corresponding source.

- For changes involving eligibility criteria, rules, scoring,
  or filtering logic, consider both BOE Simulation and PROD
  Online Decision. Do not assume they use identical inputs,
  configuration versions, calculation paths, or data snapshots.
  Investigate differences before classifying inconsistent
  results as defects.

- Cross-environment investigation should consider configuration
  versioning, status synchronization, data freshness, service
  dependencies, and runtime asset refresh where relevant.
  These are investigation areas, not confirmed implementation
  details unless supported by source evidence.

- Treat BOE and PROD as part of the wider Decision Hub ecosystem.
  Impact analysis must not be restricted to the Decisioning
  Process. Select relevant lifecycle, configuration,
  simulation, promotion, synchronization, export, audit, and
  runtime checks according to the change scope.

- Keep unverified architecture details, API dependencies,
  execution sequences, and environment mappings explicitly
  identified as unknown or requiring investigation.

## Investigation guidance

- For a configuration or decision change, consider the applicable BOE configuration and approval paths, promotion and version handling, and PROD decision or batch execution. Include simulation, insight, SQL export, synchronization, or audit when the requirement or findings point to those paths.
- For example, a new Campaign eligibility criterion may need BOE authoring and validation, applicable approval and promotion handling, and evaluation in PROD. Check the simulation and export paths if the same criterion is expected there. Compare the relevant versions, inputs, and data freshness before drawing conclusions about consistency.
- Use the existing investigation tools and budget for focused source checks. If the available code only covers Instant Decision, limit implementation conclusions to that service and identify which BOE or cross-environment paths still need verification.

## Source leads and evidence

The internal document summaries identify **Manage Campaign - Campaign Lifecycle**, **Rule grouping for reuse (Eligibility Criteria Setup)**, and **Campaign Portal - Promote to Production Processing State** as starting points. Confirm the applicable Confluence page version and section before citing business behavior. Check implementation against the pinned repository snapshot, and treat actual deployment status as unknown until supported by deployment or runtime evidence.
