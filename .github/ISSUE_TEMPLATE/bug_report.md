---
name: Bug report
about: Report a wrong result, crash, or contradiction with our numbers
title: "[bug] "
labels: bug
assignees: ""
---

<!--
Thanks for helping improve this project.
Before filing: if your numbers contradict ours, that is welcome here —
but please include the full disclosure block below so we can reproduce
and disagree on evidence, not on impressions.
Questions that are not bugs: open a plain issue, or contact@negency.com.
-->

## Summary

<!-- One or two sentences: what is wrong, and where (metric / sampler / adapter / docs / translation). -->

## Type

- [ ] Crash / exception
- [ ] Wrong number (result contradicts expected or published value)
- [ ] Empty-sample handling (expected `null`, got something else)
- [ ] Ratio missing `n` or CI
- [ ] Documentation / translation error
- [ ] Other:

## Command

<!-- Exact command you ran, copy-pasted. -->

```bash

```

## Input shape

<!-- Shape of the input, not necessarily the full data: file format, columns/fields,
     row/record count, value ranges, and any nulls/empties. Attach a minimal
     reproducing input if you can share it. -->

```text

```

## Full JSON output

<!-- Paste the complete, unedited JSON output. Do not trim fields. -->

```json

```

## Expected behavior

<!-- What you expected, and why (cite the STANDARD.md section or formula if relevant).
     Reminder of project ground rules: no invented numbers — empty samples must
     return `null`, and ratios must carry `n` and CI. -->

## Disclosure block (required for any numbers dispute)

<!-- Required if this report claims a number is wrong or contradicts ours.
     Write UNKNOWN for anything you do not know; do not estimate. -->

- Prompt-set hash:
- Engine / model versions:
- Sample counts:
- Denominators:
- Date(s) sampled:
- Code version / commit:

## Environment

- OS:
- Python version:
- Repo / commit:

## Additional context

<!-- Anything else: logs, screenshots, links. Please do not paste secrets,
     API keys, or private customer data. -->
