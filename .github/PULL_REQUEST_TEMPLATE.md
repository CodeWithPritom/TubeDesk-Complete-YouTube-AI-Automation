## Summary

Briefly explain **what** this PR changes and **why** it helps TubeDesk creators.

- **Linked Issue / Discussion:** Closes #

## Type of Change

- [ ] Bug fix (`fix/...`)
- [ ] New feature (`feat/...`)
- [ ] Documentation / Community (`docs/...`)
- [ ] Refactor / Performance / Tests

## Screenshots or Short Clip (Required for UI Changes)

<!-- Attach Dark & Light mode screenshots for any Desktop (PyQt6) or Growth Studio (127.0.0.1:8000) UI change. -->

## Verification Checklist

- [ ] Ran the full test suite locally: `.\venv\Scripts\python.exe -m unittest discover -s tests -q` (all passing)
- [ ] Ran Leak Guard check (`.\venv\Scripts\python.exe build\scan_release.py --dist dist\TubeDesk --repo .` or staged app dir) — `LEAK GUARD OK`
- [ ] Zero secrets, `.env`, `client_secrets.json`, `*.dpapi`, tokens, browser profiles, or personal channel data included
- [ ] **Zero-Bloat / CPU-Friendly:** No PyTorch, Vision LLM, or heavy ML dependencies added
- [ ] **Zero Silent Upload:** Uploads remain explicit and default to `private`
- [ ] Windows subprocesses use `windows_no_window_kwargs()` (zero `shell=True`)
- [ ] UI text escapes literal ampersands as `&&` in `ui/*.py` and matches Spectrum Dark / Creator Light tokens
- [ ] I reviewed and understand every line in this diff (no unverified AI-generated code)
