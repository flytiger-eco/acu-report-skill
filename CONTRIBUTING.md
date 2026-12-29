# Contributing

Thanks for your interest in contributing to `acu-report-skill`.

## Reporting Issues

Open an issue with the hardware model (e.g. ZW-M890), the version of `acu`, the output of `acu_report.version()`, and the error message or the part of the report that looks wrong. Do not attach a `.acurep` file collected from your own code: it can carry your source code, file paths, and kernel names. Paste the text output instead, after removing source code, local paths, and kernel names. If a report is needed, profile a minimal synthetic kernel and collect it without `--import-source`.

## Local Setup

The helper scripts and the tests use only the Python standard library, and the tests run without a PPU or `acu_report`. You need Python 3.10 or newer:

```bash
python -m unittest discover -s tests -v
```

## Submitting Pull Requests

1. Keep the change scoped to one topic.
2. Add or update tests in `tests/` for changes to `helpers/`. The tests run the helpers against a fake `acu_report` module in `tests/fake_acu_report.py`.
3. Update `SKILL.md`, `README.md` and `reference/` when the change affects how the agent uses the skill.
4. Use concise commit messages in English with a conventional prefix (`feat:`, `fix:`, `docs:`, `test:`, `chore:`).
5. Describe the change and how you verified it. Profiling on a real PPU is not covered by the tests, so say whether you ran the change on a PPU.

## Code Style

- `helpers/*.py` use only the Python standard library and `acu_report`; do not add third-party dependencies.
- `helpers/safetensors_loader.h` is header-only with no external dependencies and must compile with `-std=c++17 -Wall -Wextra -Werror -pedantic`.
- Document only metric names and behaviour that were verified on real hardware.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](./LICENSE).
