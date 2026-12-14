# MIRROR Evaluation Methodology

- **Controlled Fixture Suite**: 8 deterministic Playwright regression checks run against buggy vs. corrected local fixtures (`backend/tests/test_demo_scan.py`). All 8 reproduce defects on the buggy fixture and pass on the corrected fixture (~13s).
- **Frontend & Security Suites**:
  - Frontend: `vitest` (15 files, 149 tests) + `tsc --noEmit` + Vite production build.
  - Phase 10A–10D Backend: `test_phase10a_registration.py`, `test_phase10b_security.py`, `test_phase10cd_intelligence.py`.
- **Scope Honesty**: Fixture results measure deterministic local behaviour, not universal real-world site compatibility.
