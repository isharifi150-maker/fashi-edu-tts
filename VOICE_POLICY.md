# Educational voice policy

- Fasih (NightPrince/Fasih-TTS-V1) is restricted to fully diacritized Arabic narration, subject to model license verification.
- Owner-approved English voice: Kokoro am_michael (American English, male). Proposed initial speed: 0.9, subject to integration testing. License verification remains required. Never use Fasih for English pronunciation.
- Preserve original textbook English audio for pronunciation exercises where authorized.
- Insert repetition pauses as audio silence, not spoken instructions.
- Generate once per unique slide script and reuse cached audio; no per-student inference.
- Use only free resources within provider terms. Public repository is for development and bounded testing; no student data, private curriculum or secrets.
- Before bulk production, validate Arabic and English inference separately, pronunciation quality, model licenses, storage and resource limits.
- Do not change production until integration is tested.

## Pacing
- Preserve original Fasih demo settings for every grade; no Arabic speed, pitch or decoding overrides. Verify upstream demo configuration before production; model defaults alone do not establish demo parity.
- Michael speed by grade: 1–2: 0.85; 3: 0.90; 4: 0.95; 5–6: 1.0.
- Suggested repetition silence: grades 1–2: 4s; 3–4: 3s; 5–6: 2.5s. Extend for longer sentences as needed.
