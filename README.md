# DevOps RAG PR reviewer

Review GitHub pull requests against a local checkout. Tree-sitter extracts Python, JavaScript, TypeScript and TSX symbols and call sites. BM25 and FAISS combine identifier matches and BGE semantic search to retrieve related code and tests. A model drafts a review for human approval.

## Results at a glance

| Evaluation | Dense Hit@5 / MRR@5 | Hybrid Hit@5 / MRR@5 |
| --- | --- | --- |
| Flask ? Python ? 10 hold-out questions | 80% / 0.583 | **100% / 0.783** |
| Redux ? TypeScript ? 10 questions | 80% / 0.500 | **100% / 0.767** |

- **Redux indexing** went from 34.31 s to 0.083 s on an unchanged checkout (130 files, 285 symbols, approximately 415? faster).
- **Flask PR #6176** took 325.91 s initially and 47.21 s on repeat with local Qwen3 8B (6.9? faster, 85.5% less time).
- **30 tests passed** on Windows and Docker, including role enforcement and HMAC-SHA256 webhook checks.

These small retrieval sets measure whether the right definition appears in the first five results. Review quality still requires human judgment.

## Run locally

Use Python 3.11, Git and a running Ollama server. From the project folder in PowerShell, skip the first command if a venv already exists.

    py -3.11 -m venv venv
    .\venv\Scripts\python.exe -m pip install -r requirements.txt
    ollama pull qwen3:8b
    .\venv\Scripts\python.exe -m src.main --repo pallets/flask --pr 6176 --ci
    .\venv\Scripts\python.exe -m pytest -q

The first run downloads BAAI/bge-base-en-v1.5 if needed. With weights cached, set HF_HUB_OFFLINE=1 to skip Hub checks. Use OLLAMA_HOST for a custom server and --model to override qwen3:8b.

- With --ci the reviewer writes data/reviews/pr_6176_draft.json and skips publication.
- Without --ci the CLI prompts for approval of each finding and previews the review. Use --publish to send it after a final confirmation.
- Put GITHUB_TOKEN in the environment or ignored config/config.env for authenticated API access. Private clones also require Git credentials.

## Compatible APIs and Actions

Set LLM_PROVIDER=openai_compat, LLM_BASE_URL (including /v1), LLM_MODEL and LLM_API_KEY. The endpoint must support chat completions with JSON object output. This sends the diff and retrieved code to that endpoint. Only select a provider authorized for the repository.

The draft workflow runs the base revision of the reviewer on same-repository pull requests. Set ENABLE_CLOUD_REVIEW=true to opt in. Configure Actions variables LLM_BASE_URL and LLM_MODEL and secret LLM_API_KEY. It skips forks and Dependabot, restores the index where available and uploads drafts and metrics.

## Cache and feedback

Run one review at a time per working directory. The shared data/index cache stores SHA-256 hashes, symbol metadata, a call graph, FAISS vectors and up to 256 recent query vectors. Changed files replace their old symbols and calls. Repeating the command with an unchanged checkout should report zero changed files. Move data/index aside after changing the parser or embedding model.

Each run writes a record to data/devops_rag.db. Latency includes interactive wait time. Drafts have null approval counts and rates. Skips alone cannot establish a false-positive rate.

The index represents the cloned default branch. Diffs supply PR changes. Caller matching uses names and can conflate unrelated functions. The reviewer limits serialized context to 12,000 characters. The local Ollama compatibility endpoint on port 11434 uses a shorter 6,500-character prompt and JSON schema output. Inspect the draft before publishing.

## Phase 5 retrieval benchmark

After indexing pallets/flask, run the following command from the project root.

    .\venv\Scripts\python.exe -m src.eval.evaluate_rag

The 15 queries in src/eval/evaluate_rag.py mix identifier lookups, configuration flags and natural-language questions. A result must match both the expected symbol and its file. This run used Flask commit 49943b5a94413a530761350f04e896f76e8d620e and 1,622 indexed symbols.

| Retrieval method | Targets in top 5 | Hit@5 | MRR@5 |
| --- | ---: | ---: | ---: |
| Dense FAISS | 13/15 | 0.867 | 0.717 |
| BM25 + FAISS with reciprocal rank fusion and identifier ranking | 14/15 | 0.933 | 0.800 |

Hit@5 counts the fraction of queries with a correct result in the first five. MRR@5 averages the reciprocal rank of the first correct result, scoring misses as zero. Both methods missed full_dispatch_request for the request dispatch question.

The first fusion run scored 0.800 Hit@5 and 0.644 MRR@5. We kept the questions fixed while tuning on these results. The final retriever combines up to 20 candidates per method with an RRF constant of 60, gives extra BM25 weight to words in symbol names, and prioritizes exact definitions for identifier queries. These are development-set retrieval results. Generalization to unseen repositories and the accuracy of generated review comments remain unmeasured.

## Impact and approval

For each PR, the reviewer adds two points per distinct dependent file, half a point per call site up to 50 sites, and five points per distinct critical path. Path hints include authentication, security, database, payment, configuration, API and app.py. The graph matches calls by name, so treat this score as a review priority estimate.

| Score | Risk | Approval |
| --- | --- | --- |
| Below 6 | LOW | Standard |
| 6 to below 15 | MEDIUM | Standard |
| 15 to below 25 | HIGH | Senior sign-off required |
| 25 or more | CRITICAL | Senior sign-off required |

The model receives the computed impact before the diff. CI writes the impact into the draft without approving it. Interactive review requires a valid reviewer token. A blank token defers approval. The server verifies the senior role for HIGH and CRITICAL risk.

## Phase 6 approval dashboard

Install requirements.txt in a clean Python 3.11 environment for both the web server and webhook analysis. From the project root run

    .\venv\Scripts\python.exe -m uvicorn src.api.app:app --host 127.0.0.1 --port 8001 --reload --reload-dir src

Open [the local approval queue](http://127.0.0.1:8001). Create drafts with the CLI's --ci option. Use Refresh after generating a new draft. Select the findings to retain, inspect the suggested tests and sign with a reviewer token. HIGH and CRITICAL drafts require an explicit senior confirmation. The browser always saves locally. Each approval appends a separate audit record. The draft digest distinguishes the current sign-off from a previous version.

The table displays the latest 25 valid pipeline records from SQLite. A dash means no approval count was recorded during that run. Dashboard sign-offs are recorded in the approvals table and do not rewrite historical pipeline metrics.

| Method and route | Result |
| --- | --- |
| GET /api/reviews | Queue with risk levels and approval status |
| GET /api/reviews/6176 | Draft including its digest |
| POST /api/reviews/6176/approve | Save selected zero-based approved_indices and draft_id using Bearer authorization |
| GET /api/metrics | Latest 25 runs, oldest first |

Use /docs for the interactive schema. Only run the service on a trusted local network interface. Read endpoints are unauthenticated. Use an authenticated reverse proxy for shared deployment. Keep one server worker and one repository per data directory because filenames are keyed by PR number. REVIEW_DATA_DIR overrides the dashboard data root.

Publishing is disabled by default. An API client must explicitly set publish to true, provide the matching repo from a newly generated draft and send the configured DASHBOARD_PUBLISH_TOKEN in X-Publish-Token alongside the reviewer Bearer token. Set that token and GITHUB_TOKEN only on the server. Older drafts without repo metadata support local approval only. Check GitHub before retrying a failed publish.

### Docker

The default image serves the dashboard. The cli build target includes Git and CPU inference dependencies. Use a shared named volume for the two containers. On Docker Desktop a local Ollama server must be accessible at host.docker.internal. The following commands use a new volume. To see existing local drafts, use the local server above or mount your existing data folder with write permission for the reviewer user.

    docker build -t devops-rag:phase7 .
    docker build --target cli -t devops-rag-cli:phase7 .
    docker volume create review-data
    docker run --rm -p 127.0.0.1:8010:8000 -v review-data:/app/data devops-rag:phase7

In another terminal, populate the volume with a draft.

    docker run --rm -v review-data:/app/data -e OLLAMA_HOST=http://host.docker.internal:11434 devops-rag-cli:phase7 --repo pallets/flask --pr 6176 --ci

Configuration examples are in .env.example. Pass a private file using --env-file when needed. No local databases, credentials or model files are copied into either image.

### Retrieval evaluation

Run the same evaluation command from Phase 5. Ten new questions with distinct target symbols were fixed before scoring. No ranking weights changed in Phase 6.

| Flask set | Dense Hit@5 | Hybrid Hit@5 | Dense MRR@5 | Hybrid MRR@5 |
| --- | ---: | ---: | ---: | ---: |
| Development (15) | 0.867 | 0.933 | 0.717 | 0.800 |
| Hold-out (10) | 0.800 | 1.000 | 0.583 | 0.783 |

Hybrid retrieved 10 of 10 hold-out targets within five results. Dense retrieved 8. This small test measures retrieval on the same Flask checkout. It does not establish review accuracy or performance across other repositories.

## Phase 7 credentials, webhooks and persistence

Set REVIEWER_SIGNING_KEY and GITHUB_WEBHOOK_SECRET to independent, random secrets in the server environment or ignored config/phase7.env. Generate each with Python secrets.token_hex(32). Restart the server after changing keys. Keep signing-key access limited to administrators. To issue an eight-hour token, run the following locally as an administrator and share the output only with the named reviewer.

    .\venv\Scripts\python.exe -m src.api.auth "Reviewer Name" senior

Use reviewer for standard access. Enter the token in the dashboard or CLI, or set REVIEWER_TOKEN for CLI use. Alternatively REVIEWER_TOKENS accepts a JSON object mapping opaque random tokens to objects with name and role fields. Opaque tokens remain valid until removed. Identity verification means possession of the assigned credential. Never expose the signing key to clients.

Send pull_request events as application/json to POST /api/webhooks/github with the matching GitHub webhook secret. Expose only this route via HTTPS for GitHub deliveries. The handler checks X-Hub-Signature-256 against the exact request bytes, ignores unsupported events, and queues opened, reopened and synchronize actions. Jobs always generate drafts. HTTP 200 queued means accepted. Check deliveries and runs for completion. Identical pending or completed bodies are deduplicated. Failed deliveries may be retried. Work runs in the server process, so use one worker and check for interrupted queued entries after a crash. Keep one repository per data directory for deployments where PR numbers could overlap.

SQLite uses WAL and per-operation transactions. The first initialization imports previous JSONL runs and approval files once. Legacy approvals stay unverified. Drafts remain JSON. Set EXPORT_JSON=1 to also emit backward-compatible metrics and approvals. Back up the database with SQLite backup tooling. Keep API credentials, the database and review data out of source control.

### Redux TypeScript benchmark

The ten new queries target TypeScript definitions at reduxjs/redux commit 82edd722b27385c2a42713d4ce4b30c8cf512b5b. Each hit requires both symbol and file within five results. The ranking settings are unchanged from Flask.

| Retriever | Hit@5 | MRR@5 |
| --- | ---: | ---: |
| Dense | 0.800 | 0.500 |
| Hybrid | 1.000 | 0.767 |

On this Windows machine the initial sync took 34.31034 seconds for 130 files and 285 symbols. The unchanged repeat took 0.08275 seconds and reindexed zero files, about 415 times faster for indexing alone. This includes initial embedding model startup. These ten queries on one more repository are a small sample.

    git clone https://github.com/reduxjs/redux.git data/repos/reduxjs__redux
    .\venv\Scripts\python.exe -m src.eval.evaluate_redux

Use a fresh data/index-redux directory for a cold run. Existing caches make the first timing warm.
