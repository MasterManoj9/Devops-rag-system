# Extended reviews

Start with the [local setup](../README.md#run-locally). The fast default still generates a single review. Use the following options on a trusted project when you want deeper analysis. The command reads the pull request from GitHub, uses local Ollama by default, and creates a draft without posting anything.

    docker build -t devops-rag-checks:1 checks
    .\venv\Scripts\python.exe -m src.main --repo MasterManoj9/Devops-rag-system --pr 1 --ci --architecture --checks --audit --agents

## What each option does

| CLI switch | Environment switch for webhook jobs | What to inspect |
| --- | --- | --- |
| --architecture | REVIEW_ARCHITECTURE=1 | Local import graph, policy, signature changes, Python observations and patch previews |
| --checks | REVIEW_CHECKS=1 | Architecture plus containerized tools and test output |
| --audit | REVIEW_AUDIT=1 | Architecture plus pinned dependency advisories from OSV |
| --agents | REVIEW_AGENTS=1 | Architecture plus five role-specific model calls |

Each extended run fetches the PR head and base SHA and exports regular files into temporary folders. These checks compare the two snapshots. Retrieval uses the default branch index. The GitHub diff and upstream base can change between requests. Repeat after a force push. Review the recorded head SHA before acting.

### Security and dependency updates

Only enable --audit if package names and exact versions may be sent to api.osv.dev. The scanner reads requirements*.txt pins, package-lock.json packages, uv.lock, poetry.lock and Pipfile.lock. Use a lockfile containing transitive dependencies. It cannot resolve unpinned ranges or packages absent from the lock. An advisory is a possible dependency issue and may have multiple aliases. An empty response cannot establish that the project is safe. Check individual links before upgrading. The existing secret scanner checks additions only and cannot guarantee redaction of all content sent to a configured LLM.

### Test execution and coverage

Build the checks image on the same Docker host as the CLI. Only run code you are authorized to execute in a disposable environment. Each tool gets a fresh snapshot, no host mount, no network, a read-only root, temporary storage, a non-root account, a 90-second timeout, memory and process limits. Docker alone is insufficient isolation for hostile code. Never mount the Docker socket into the public dashboard.

- Python uses Bandit, Ruff, mypy, Radon maintainability grades and scores, and pytest with line coverage. Put focused tests in tests/unit, tests/integration and tests/api. The combined suite runs them again for coverage. Test coverage includes collected test modules.
- JS and TypeScript use Biome lint, tsc when a root tsconfig.json exists, and Node's native test runner with experimental coverage. Custom Jest, Vitest and npm scripts do not run automatically.
- The image has a fixed dependency set. Add trusted dependencies to checks/Dockerfile for your project. Tests needing a live database, network or missing packages can fail. Python and Node check results are independent of whether model inference succeeds. A model failure stops draft generation.
- Run the container fixture from the root with PYTHONPATH set to the project directory, then run python tests/check_runner_smoke.py. It checks three test categories, static tools, coverage and a deliberate test failure.

### Read the dashboard

Open a draft. **Checks** shows pass counts and expandable tool output. **Architecture** shows imports in both directions. Select a module or click a neighbor to follow the graph. **Specialists** groups reviews by role. **Fix preview** appears when Ruff has a safe edit. Older drafts have a hint explaining which flags to use.

The configuration in config/architecture.json is trusted local policy. Each rule contains a source glob named from and a deny glob for the imported module or resolved path. Set ARCHITECTURE_RULES to use another file. Restricted imports block publishing. Cycles and potential public API changes require senior sign-off. Python checks cover top-level functions, classes, methods and signatures. JS and TS use named exports and source signatures. Dynamic imports, aliases, overloads, semantic versioning and runtime compatibility need manual review. The graph reports representative cycles. Nested-loop and blocking-call warnings are heuristics, not timings.

### Specialist workflow

Correctness, quality, defensive security, performance and test design each receive a separate prompt, the PR context and selected evidence. The test specialist also receives prior findings. Identical file and issue pairs are merged. The model proposes tests. Docker runs existing tests only. Agents do not execute model-generated shell commands or push edits.

### Apply a fix

Review the patch in the browser, then download it. From the installation directory, point the command at a clean checkout matching the PR head. Use the generated file under data/reviews only for the current draft.

    .\venv\Scripts\python.exe -m src.checks.fixes D:\work\matching-checkout data\reviews\pr_1.patch
    .\venv\Scripts\python.exe -m src.checks.fixes D:\work\matching-checkout data\reviews\pr_1.patch --apply

Type APPLY and supply the senior token. The CLI runs git apply --check before writing. Only use patches you trust and have inspected. It does not commit or push. Inspect git diff and rerun tests. Fixes are limited to a selected set of Ruff safe transformations on changed Python files.

### VS Code

Install [the extension](../editor/README.md) from a local VSIX. In editor run npx --yes @vscode/vsce package --skip-license, then use **Extensions → Install from VSIX**. Launch Ollama and run **DevOps RAG: Suggest Inline Completion** in a supported file. Press Tab to accept or Escape to dismiss. Text around the cursor goes to localhost on explicit request only.

### Deployment

For a local private deployment, create an ignored .env containing the signing key and webhook secret, set the model connection, and run docker compose up -d --build. Access port 8010. Use the same signing key to issue reviewer tokens. The private dashboard requires a token to read reviews. CLI configuration files in config/ are separate from the Compose .env.

Railway uses Dockerfile.cloud for a private, single-replica approval desk. Mount a volume at /app/data. Set PRIVATE_DASHBOARD=1, WEB_ONLY=1, PORT=8000 and a fresh random REVIEWER_SIGNING_KEY of at least 32 characters in the hosting provider. Keep the same key in ignored config/railway.env locally. Run python -m src.api.auth Manoj senior --cloud and paste the short-lived token into the dashboard. Use reviewer for standard access. Reload to sign out.

Run models, GitHub webhooks and Docker checks on the worker. To transfer a reviewed draft to the desk, inspect it for sensitive information first, then run python -m src.api.sync https://YOUR-DESK-HOST 123 and confirm SEND. Alternatively POST the draft JSON to /api/import/123 over HTTPS with a senior bearer token. This replaces a draft for the same repository and number. The hosted service stores reviews and approvals on the volume and disables GitHub publishing and analysis jobs. Keep one repository per volume, back it up, and verify /healthz and the anonymous 401 response from /api/reviews.

### Hosted history

New CLI drafts include run timing and counts. The existing sync command transfers them with the draft. Repeating the same transfer does not duplicate the run. Older drafts lack these measurements. Regenerate and sync them to show a measured run.

Recent pipeline runs shows the last 25 entries. Approval history records decisions separately. After unlocking the private desk, both refresh every 30 seconds. Run demo pipeline validates the saved sample PR #900001 and its sign-off requirements. Its measured replay time excludes model inference. It leaves the sample and existing approvals unchanged.
