# Contributing

Thanks for helping improve this project.

## Ways to contribute
- **Reproduce and disagree**: run the metrics on your own sampled data; if your numbers contradict ours, open an issue with your disclosure block (prompt-set hash, engine/model versions, sample counts, denominators).
- **New engine samplers / data adapters**: keep them zero-dependency where possible.
- **Translations**: README and STANDARD.md translations welcome (`README.<lang>.md`).
- **Bug reports**: include the command, input shape, and full JSON output.

## Ground rules
- No invented numbers: empty samples must return `null`, ratios must carry `n` and CI.
- Tests must pass offline: `python -m unittest discover -s tests -v`
- Keep PRs small and focused; describe the methodology impact of any formula change.

## Questions
Open an issue, or contact@negency.com.
