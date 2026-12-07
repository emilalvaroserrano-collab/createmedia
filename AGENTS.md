# AGENTS.md — NomadGen Studio

Single-page seven-agent ad studio served by a local Python bridge. Python stdlib only; there is no
npm/build step, test suite, linter, or CI config in the repo.

## Run and verify

- `python3 server.py` → `http://127.0.0.1:8080`. Open it directly: the server rejects any `Host`
  other than `127.0.0.1:$PORT` or `localhost:$PORT`, so don't expose it through a proxy or bind
  `0.0.0.0`.
- `NOMADGEN_PORT=8081 python3 server.py` changes the port.
- Hosted text discovery needs credentials. `python3 server.py` alone leaves the hosted username and
  password empty, so `/oc/api/model?types=chat` returns 401 and only cloud/example content appears.
  Start with `NOMADGEN_HOSTED_CONFIG=/path/to/legacy.html` (must contain the base64 `CONF` block) or
  enter hosted credentials under Settings at runtime. Do not commit either.
- Local knowledge needs a positional path: `python3 server.py nomadgen-knowledge-vercel/index.html`
  (any file whose parent directory contains `knowledge/`). Without it, the default
  `/knowledge/ads-creatives.md` makes `/local/knowledge` raise `IndexError`; the alternative is a
  public HTTPS master URL.
- `server.py` reads `index.html` into memory at import time. Restart the server after editing
  `index.html` or you will keep serving the old page; `studio.js` and example media are read from
  disk per request, so those edits need no restart.
- Media stages need `ffmpeg`/`ffprobe` with libx264, overlay, and PNG support. Check with
  `GET /local/preflight` (sends `X-NomadGen: 1`).
- Syntax checks used here: `python3 -m py_compile server.py provider_gateway.py` and
  `node --check studio.js`. The README "Validation" section describes checks from the original
  package, not files in this repo.
- Every non-public request must carry `X-NomadGen: 1` plus same-origin headers; `curl` without it
  gets a 403.

## Architecture

- `server.py` is static host, local media bridge, and allowlisted proxy (`/oc/*` hosted OpenCode,
  `/media/*` local media, `/providers/*` cloud). Only `/`, `/studio.js`,
  `/examples/demo-manifest.json`, and `/examples/{future,nomad}/original.mp4|clip-1..4.mp4|ref-1..4.jpg`
  are public. A new static file or demo asset needs a whitelist edit in `route()` or it will 404.
- `index.html` contains the whole seven-agent UI and orchestration in inline JS. `studio.js` loads
  between two inline scripts and monkey-patches globals (`req`, `imageBody`, `videoBody`,
  `safeResolution`, `watchEvents`, `sessionText`, `newRun`, …). Keep those as function
  declarations; redeclaring them with `const`/`let` breaks the assignments in `studio.js`. Add
  gallery/cloud behavior in `studio.js`, not by rewriting the inline pipeline.
- `provider_gateway.py` holds the OpenAI/Claude/Gemini adapters. UI-entered keys and cloud jobs are
  process-memory only, so a restart loses them (env keys are re-read). Catalog models outside the
  `NANO`/`OMNI` adapter allowlists are listed but unusable.
- Knowledge loading: master + four shared files + the role file, capped at 48 KB per file and
  28 KB total. HTTPS only, redirects rejected, private IPs rejected via pinned DNS. A Vercel site
  with Deployment Protection enabled will fail.
- `nomadgen-knowledge-vercel/` is a separate Vercel static deployment (no build, root output).
  `.md` files are the canonical agent inputs; `.html` pages are mirrors and should be updated with
  them. Keep the `knowledge/shared/` and `knowledge/agents/` paths and the `vercel.json`
  `text/plain` headers.
- `examples/demo-manifest.json` drives the gallery; media lives in `examples/{future,nomad}/`.
  A new example needs a manifest entry, the four clips + refs + original MP4, and the server
  whitelist change.
- Run state is checkpointed to IndexedDB `nomadgen-studio-v4` (`runs/latest`); localStorage holds
  only model assignments (`nomadgen-v4-model-assignments`). Never put provider keys in the browser.
- Generated media persists to Firebase Storage (project `beatrice-os`, bucket
  `beatrice-os.firebasestorage.app`, prefix `studio/runs/<runId>/`). `server.py` mints a GCS OAuth
  token via `gcloud auth print-access-token` (cached ~50 min; override with
  `NOMADGEN_FIREBASE_ACCESS_TOKEN`), uploads bytes through the Storage JSON API, PATCHes a
  `firebaseStorageDownloadTokens` UUID, and returns a `?alt=media&token=` download URL. The browser
  never sees an OAuth token; anonymous Firebase auth cannot write (403). `POST /firebase/upload?name=`
  (header `X-Nomad-Meta` JSON, body = media, cap 200 MB) and `GET /firebase/status` require
  `X-NomadGen: 1`. `studio.js` `firebaseSync` diff-uploads refs/clips/draft/final after each stage and
  stores URLs on `run.storage`; `firebaseLink` renders links. Gallery samples in
  `examples/demo-manifest.json` carry a `firebase.original` URL (`videos/gallerry/nomad-1|2.mp4`) with
  local `/examples/<id>/original.mp4` fallback. Env: `NOMADGEN_FIREBASE_BUCKET`,
  `NOMADGEN_FIREBASE_PREFIX`, `NOMADGEN_FIREBASE_ACCESS_TOKEN`; requires the gcloud CLI + `gcloud auth login`.
- `studio.js` `renderAgentModels` auto-assigns free hosted text models to all seven roles when no
  saved override exists; the five core roles must use distinct models. A saved assignment whose
  model is absent from the live catalog is kept in localStorage but skipped for routing, so the
  role gets an automatic fallback and Generate stays available; reconnecting the provider restores
  the override on the next rebuild.
- Pending stage state lives on the role call (`call.pending`, `call.sessionModel`). Re-running a
  stage with the same model and effort resumes that session. Changing the model or effort abandons
  the pending session and starts a fresh one instead of blocking on it. A terminal hosted failure
  (model error, rate limit, token/context exhaustion, missing assistant text) clears pending and
  retries once on another free hosted model, updating the role assignment, prefs, and run config.
  Fallback never switches to a paid cloud provider.
- Env: `NOMADGEN_PORT`, `OPENCODE_BASE_URL`, `OPENCODE_SERVER_USERNAME`, `OPENCODE_SERVER_PASSWORD`,
  `MEDIA_API_BASE_URL`, `MEDIA_API_TOKEN`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
  `GEMINI_API_KEY`, `NOMADGEN_HOSTED_CONFIG`. The last parses a base64 `CONF` literal from a legacy
  HTML file with `ast`; it does not execute code.

## Current git trap

- `main`, `origin/main`, and `origin/nomad-static` all point at `1f90dca`, whose tree is the old
  TanStack/Node app. The current Python package is untracked and the old files show as deleted in
  `git status`.
- Do not run `git restore`, `git checkout -- .`, `git reset --hard`, or `git clean -fd`; that would
  delete the current app. Inspect `git status` before any branch operation.
- There is no `.gitignore` on disk, so `__pycache__/` and `.DS_Store` appear untracked.
