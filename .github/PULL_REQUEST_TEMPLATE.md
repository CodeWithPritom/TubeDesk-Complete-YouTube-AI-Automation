## Summary
<!-- What does this PR change? -->

## Motivation
<!-- Why is this change needed? Link any related issue. -->

## Verification Checklist
- [ ] `.\venv\Scripts\python.exe -m unittest discover -s tests -q` passes
- [ ] `.\venv\Scripts\python.exe main.py --self-check` passes
- [ ] `.\venv\Scripts\python.exe build\scan_release.py --dist dist\TubeDesk --repo .` reports `LEAK GUARD OK` (if packaging changed)
- [ ] Tested in both **Dark** and **Light** themes (for UI changes)
- [ ] No secrets, `.env`, `client_secrets.json`, `*.dpapi`, or personal channel data included
- [ ] Qt `&` mnemonics escaped as `&&` in `ui/*.py` (for UI changes)
- [ ] Updated `README.md` / docs if behavior or API contracts changed

## Screenshots / Test Output
<!-- Optional: paste screenshots or command output -->
