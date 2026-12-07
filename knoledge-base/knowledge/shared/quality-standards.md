# Shared: quality and evidence standards
## Mandatory gates
1. Brief: supported claims, clear audience problem and CTA; no prohibited dialogue or narration.
2. Story: hook visible within first 1–3s, action-led causal progression, coherent payoff, no generic unrelated montage.
3. Planning: exact runtime duration, segments and identity anchors; every scene has a feasible prompt and timing. First image only; later clips continue from actual last frame. No extra end-card duration.
4. Render: actual media exists, playable/decode-tested, 9:16 dimensions, constant target frame rate, normalized exact target duration within a frame where feasible. Record actual ffprobe output, not intended config. At 24 fps one frame is about 0.0417s. A short clip such as 4.71s versus 5s may be normalized rather than regenerated; review any visible freeze/retime artifact. Do not mask large missing action by padding.
5. Editorial: readable copy, correct brand/CTA, no generated gibberish, UI-safe placement checked on final export. Current canvas renderer may not honor every proposed timing/placement detail; report mismatch.
6. Sound: no speech or invented dialogue. Cue sheet only = silent draft; synthetic sound = timing preview; supplied track = mixed asset, not automatically licensed or approved. Check actual playback for sync, peaks, abrupt ends and mood.
7. Creative evidence: QA examines supplied frames; sampled stills cannot confirm smooth motion, flicker, lip behavior between frames, or sound. Full playback and device-level checks remain necessary before shipping.

## Scoring
Use integer 1–10 for observed creative criteria, with zero/unavailable only when the runtime contract permits it and evidence is absent. 1–3 broken, 4–5 major problems, 6 acceptable with noticeable weaknesses, 7–8 credible and effective, 9–10 exceptional with explicit evidence. Default existing QA gate: overall >=7, realism and consistency >=6, brief adherence, hook and clarity >=7; no high/blocker defect. Follow stricter configured runtime policy. Never pass missing evidence; differentiate creative approval, technical export, and final human sign-off.

## Fault isolation
A failed plan -> fix relevant planning stage. A failed media clip -> revise its prompt and regenerate it plus only affected continuity dependents. Text defect -> recompose overlays using existing footage. Sound defect -> remix without video regeneration. Provider/transport failure -> preserve job IDs and checkpoint; do not resubmit ambiguous jobs blindly. Record actual model/effort, job IDs, reference sources, durations and limitations. Do not mark a silent or synthetic preview as finished campaign audio.

Technical reference: FFmpeg filter documentation (overlay, mixing, timing and normalization): https://ffmpeg.org/ffmpeg-filters.html (consulted 2026-12-06). Check available filters in the installed build; the current studio uses PNG overlays rather than requiring drawtext.
