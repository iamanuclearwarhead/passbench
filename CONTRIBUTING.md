# Contributing

Issues and small, focused pull requests are welcome. Keep Passbench local-first, dependency-light, and careful with input data. Never include real password material, local configuration, statistics, or verifier files in fixtures, screenshots, logs, or commits. Use synthetic practice phrases only.

Before proposing a change, run:

```sh
python -m pytest
python -m compileall -q src
```

For terminal changes, include a reproducible pseudo-terminal scenario and describe tested terminal/OS combinations. Keep timing and privacy claims conservative. New runtime dependencies need a clear benefit and review of their data behavior.
