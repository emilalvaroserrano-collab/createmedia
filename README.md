# NomadGen Studio V4 — Completed Projects + Live Providers

## Launch
Python 3.10+ is required. FFmpeg/FFprobe are needed only for live post-production. The archive inspection works without external keys. Extract the entire folder, then:

```bash
cd nomadgen-studio-v4
python3 server.py
```
Open http://127.0.0.1:8080. If the port is occupied: `NOMADGEN_PORT=8081 python3 server.py`.

To reuse your previously configured hosted service credentials without embedding them in this package, explicitly provide the original HTML path on your own Mac:

```bash
NOMADGEN_HOSTED_CONFIG="/absolute/path/to/nomadgen-seven-agents.html" python3 server.py
```
The server parses only the original configuration literals, not executable code. Alternatively use Settings > Optional hosted credentials, or set `OPENCODE_SERVER_USERNAME`, `OPENCODE_SERVER_PASSWORD`, `MEDIA_API_TOKEN`, `OPENCODE_BASE_URL`, and `MEDIA_API_BASE_URL` as needed. The existing hosted endpoint defaults remain mapped to the white-label names. No credentials are included in the new package.

## Workspace
The original seven-agent layout is retained. The bottom Completed Projects gallery contains both original commercial MP4s. Click Open completed pipeline to populate the seven reconstructed creative records, full prompts, reference frames, four smart-cut clips and unchanged original MP4 immediately. No fake streaming or new inference is performed. The provenance labels distinguish original media, reconstructed records and example model configuration. Click New project / clear to return to the live pipeline.

## Settings
Default white-label providers: HostedModel-AI (text), HostedImagen (image), HostedVidgen (video). Settings optionally accepts OpenAI, Claude and Gemini API keys. Keys are kept in server memory only; never bundled or persisted to browser storage. Validate & load models calls the provider model-list endpoint, with model selection constrained to returned catalogs and supported adapters. Model preferences (not keys) persist in browser local storage. Set each of the seven text agents independently plus image and video models, then Save model assignments. Reset restores hosted defaults. Missing/unsupported models remain disabled. Catalog access does not guarantee inference entitlement or billing capacity. API-key validation and paid generation require the user's actual keys.

## Live adapters and limits
- Existing hosted OpenCode/session pipeline and local media pipeline remain the default. Hosted models retain original constraints: five distinct free core text models, fixed segments, silent media with post-production audio modes.
- Direct OpenAI Responses, Anthropic Messages and Gemini GenerateContent text adapters; response text is displayed when returned (not fake token streaming).
- Gemini Nano Banana image and Omni video Interactions adapters for supported returned model IDs. The native Omni path plans 3–4 dialogue-aware chunks, independent reference prompts, and native audio; FFmpeg assembles generated clips without blindly cutting them to target duration. Actual duration mismatch and dialogue synchronization require review. A model's output duration and quality are not guaranteed. Veo and other catalog models without an installed compatible adapter are visible but disabled. No Vertex AI adapter in this release.
- Hosted and cloud network generation have not been tested with valid credentials; cloud provider response handling is implemented but subject to actual account capabilities, quotas, endpoint response shapes and service errors. Cloud in-flight jobs reside in server memory and are lost on server restart. Do not use as a production service without further live end-to-end tests and durable job storage. No public deployment or external API keys included.

## Validation
Isolated Chromium DOM integration tests (mocked fetch and clipboard due to environment browser network policy), both completed-project mappings and settings fields; HTTP byte-range media delivery; mocked provider model catalog tests; local native-audio assembly smoke test with four source clips at 288×512; JavaScript/Python syntax; original media SHA-256 comparison. No new paid generation calls. Full browser network playback, actual OS clipboard, actual live provider inference and generation not verified.

## Vercel deployment: bring your own key (BYOK)

Run `npm install --ignore-scripts --no-audit --no-fund` and `npm run build` from the repository root, or use the checked-in Vercel configuration. The build serves `dist/` and the stateless `/api/provider` function. Routes /, /gallery, /studio/demo?project=future (or nomad), and /settings are retained. Both original ads and their reconstructed production records are accessible without API keys.

### Live generation on the deployed app

1. Open Settings. Enter and validate your own OpenAI, Anthropic (Claude) and/or Gemini developer API keys. One supported text provider is sufficient; Gemini is required for the currently implemented image/video adapters.
2. The gateway queries the actual provider model catalog. Only returned models with supported adapters are usable; provider listing is not a guarantee of inference entitlement. Select text models for each of seven agents (a cloud model can be reused), a supported Nano Banana image model and a supported Gemini Omni video model. Save assignments. The optional button assigns the first connected text model to all seven agents.
3. Clear the archived example, enter your brief, and generate. The seven agents call the selected text provider; Gemini generates scene images and background video interactions. The browser polls provider interaction IDs and downloads media in bounded chunks. FFmpeg WebAssembly on the browser performs MP4 assembly and sampled-frame QA preparation without uploading the full commercial through a Vercel function.
4. Download the result. Firebase Storage writes are best-effort through anonymous Firebase authentication into `users/<uid>/runs/<runId>/`, only if the existing project permits that authentication and user-owned storage path. IndexedDB remains the local checkpoint.

Keys stay in the current tab's memory and are sent over HTTPS in a per-request header to the serverless gateway; they are not committed, persisted to localStorage or IndexedDB, returned to the UI, or shared in a module-level key store. Re-enter keys after reload. Model preferences persist, not credentials. The gateway does not use the developer's credentials. The local Python bridge and its HostedModel-AI, HostedImagen, HostedVidgen defaults remain unchanged. Those aliases require the private worker and are not callable on the public Vercel build unless it is separately connected.

Supported online paths: OpenAI/Claude/Gemini text, Nano Banana image, Gemini Omni video with native audio. Veo and other registered providers without a compatible adapter remain unavailable. A valid key does not guarantee supported models, adequate quotas, billing, availability or identical creative results. Browser memory, codec support and WASM performance limit assembly. Provider jobs can outlive a stopped browser request; no automatic duplicate paid job submission is intended. The public gateway has no durable hosted queue, account-level rate limiting or enterprise credential vault. Standalone TTS remains pending. 

Validation: CI uses mocked upstream responses for provider requests and validates source syntax and build assets. Live paid provider inference, Vercel preview runtime, full browser rendering and Firebase persistence must still be tested with authorized credentials before production promotion. Prior TypeScript validation from main is not inherited by this JavaScript/Python implementation. No production deployment or merge is performed by the candidate build.
