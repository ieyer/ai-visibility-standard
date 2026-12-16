---
name: Feature request
about: Propose a new engine sampler, data adapter, metric, or translation
title: "[feature] "
labels: enhancement
assignees: ""
---

<!--
Thanks for helping improve this project.
Ways to contribute we actively welcome: new engine samplers / data adapters
(zero-dependency where possible), README and STANDARD.md translations
(`README.<lang>.md`), and reproduce-and-disagree reports on your own data.
Questions: open a plain issue, or contact@negency.com.
-->

## Proposal

<!-- One or two sentences: what should exist that does not exist today? -->

## Type

- [ ] New engine sampler
- [ ] New data adapter
- [ ] New / changed metric or formula
- [ ] Translation (`README.<lang>.md` / STANDARD.md)
- [ ] Documentation
- [ ] Other:

## Problem / motivation

<!-- What can you not measure or do today? Who hits this, and how often?
     If you have sampled data showing the gap, summarize it here. -->

## Proposed design

<!-- Interface sketch: inputs (shape, format), outputs (fields), and how it
     plugs into the existing metrics. Keep it small and focused. -->

## Methodology impact (required for metric / formula changes)

<!-- How would this change any published number or its interpretation?
     - Definition before / after:
     - Effect on empty samples (must still return `null`):
     - Effect on ratios (must still carry `n` and CI):
     - Backward compatibility / versioning:
     Write "none" only if truly no number changes. -->

## Disclosure block (required if based on sampled data)

<!-- Required if this proposal rests on measurements. Write UNKNOWN for
     anything you do not know; do not estimate. -->

- Prompt-set hash:
- Engine / model versions:
- Sample counts:
- Denominators:
- Date(s) sampled:

## Dependencies

- [ ] Zero new dependencies
- [ ] New dependency proposed — name, license, and why it cannot be avoided:

## Alternatives considered

<!-- Other approaches, including doing nothing, and why they fall short. -->

## Are you willing to implement it?

- [ ] Yes, I can open a small, focused PR
- [ ] Yes, with guidance
- [ ] No, proposing only

## Additional context

<!-- Links, references, prior art. Please do not paste secrets, API keys,
     or private customer data. -->
