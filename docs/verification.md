# Verification notes

| Phase | Evidence | Boundaries |
| --- | --- | --- |
| 9 · Architecture | Fixtures verify import rules, cycles and changed public APIs. The dashboard traces imports in both directions. | Static imports and signature heuristics can miss dynamic dependencies. |
| 10 · Execution | Python and Node fixture projects ran inside Docker. Unit, integration and API examples, tool diagnostics, 100% fixture coverage and deliberate failures were checked. | Projects need compatible commands and dependencies in the image. |
| 11 · Dependency review | Live OSV query on updated Python requirements returned no matches for 12 exact pins. Six entries remained unresolved. | Lockfiles determine transitive coverage. |
| 12 · Specialist review | A local Qwen run on PR 1 produced five reports and 15 test ideas. The historical head 344f9e6af4 had 87% Python line coverage and failed lint and typing. | Suggestions require human verification. Old PR results describe that revision. |
| 13 · Editing | A standard token was rejected and a senior reviewer applied a patch to a disposable checkout. Tested the VS Code host with a simulated response and the completion client separately against Ollama. | Completion is explicitly invoked. Patch support covers selected Ruff fixes. |
| 14 · Dashboard | Edge at 375 and 1440 pixels displayed checks, architecture and specialist tabs without horizontal page overflow. | The evidence screenshot uses the historical PR. |
| 15 · Release | 38 local tests passed. Isolated Ruff and mypy checks passed on current source and tests. The Actions workflow rebuilds both images on main. | Consult the linked Actions run for the status of each revision. |

See [operation and limitations](advanced.md) for setup and [GitHub Actions](https://github.com/MasterManoj9/Devops-rag-system/actions) for build logs.

### Live verification

Railway served the private queue over HTTPS. Anonymous reads returned 401. For a synthetic high-risk example, both import and approval returned 403 for a standard token and 200 for a senior token. Reloading the browser required signing in again. The Railway GitHub integration lacked repository access, so this instance starts from the Python slim image and verifies a pinned source archive by SHA-256 before running the dashboard. Later pushes require a new pinned revision and checksum or a direct repository connection.

The local tool wrapper allows only Git fetch/archive/apply, Docker run/removal and Python Ruff commands. Bandit exceptions cover its reviewed subprocess import and argv call, and the container ingress bind address. Keep the worker PATH trusted.
