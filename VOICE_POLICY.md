# Educational voice policy

- Fasih (NightPrince/Fasih-TTS-V1) is restricted to fully diacritized Arabic narration, subject to model license verification.
- Owner-approved English voice: Kokoro am_michael (American English, male). Proposed initial speed: 0.9, subject to integration testing. License verification remains required. Never use Fasih for English pronunciation.
- Preserve original textbook English audio for pronunciation exercises where authorized.
- Insert repetition pauses as audio silence, not spoken instructions.
- Generate once per unique slide script and reuse cached audio; no per-student inference.
- Use only free resources within provider terms. Public repository is for development and bounded testing; no student data, private curriculum or secrets.
- Before bulk production, validate Arabic and English inference separately, pronunciation quality, model licenses, storage and resource limits.
- Do not change production until integration is tested.
