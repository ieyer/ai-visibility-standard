<!--
Thanks for helping improve this project.
Ground rules (see CONTRIBUTING.md):
- No invented numbers: empty samples must return `null`, ratios must carry `n` and CI.
- Tests must pass offline: `python -m unittest discover -s tests -v`
- Keep PRs small and focused; describe the methodology impact of any formula change.
- New engine samplers / data adapters: zero-dependency where possible.
- Translations: `README.<lang>.md` (README and STANDARD.md welcome).
Questions: open an issue, or contact@negency.com.
-->

## Summary

<!-- What does this PR change, in one or two sentences? Link the issue it addresses: Closes #___ -->

## Type of change

- [ ] Bug fix
- [ ] New engine sampler / data adapter
- [ ] Metric / formula change
- [ ] Translation (`README.<lang>.md` / STANDARD.md)
- [ ] Documentation
- [ ] Tests only
- [ ] Other:

## Methodology impact

<!-- Required for any formula or metric change; write "none" only if no
     published number or its interpretation changes.
     - Definition before / after:
     - Empty samples still return `null`: yes / no (explain)
     - Ratios still carry `n` and CI: yes / no (explain)
     - Effect on previously published numbers: -->

## Reproduction / evidence

<!-- For fixes and numbers disputes: the command, input shape, and full JSON
     output before and after. For sampled-data claims, include the disclosure
     block: prompt-set hash, engine/model versions, sample counts, denominators.
     Write UNKNOWN for anything you do not know; do not estimate. -->

```bash
# command

```

```json
// full JSON output (after)

```

## Dependencies

- [ ] No new dependencies
- [ ] New dependency added — name, license, and why it cannot be avoided:

## Checklist

- [ ] PR is small and focused on one change
- [ ] No invented numbers: empty samples return `null`; ratios carry `n` and CI
- [ ] Tests pass offline: `python -m unittest discover -s tests -v`
- [ ] New/changed behavior is covered by tests (including the empty-sample case)
- [ ] Docs updated if behavior, formulas, or outputs changed
- [ ] No secrets, API keys, or private customer data in code, tests, or fixtures
