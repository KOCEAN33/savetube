# Periodic checks 2026-12-14

Status: queued

Findings, import cycles, and Core joins at 5cec23e9b97b that the last run, at 08eff8785ba1, did not report, vulnerable symbols the code calls, and advisories on the locked crates. One line each: tool, rule, file:line, message.

- ruff, TRY003, `backend/savetube/containment.py:26`, Avoid specifying long messages outside the exception class
- ruff, TRY003, `backend/savetube/containment.py:28`, Avoid specifying long messages outside the exception class
- ruff, TRY003, `backend/savetube/containment.py:31`, Avoid specifying long messages outside the exception class
- ruff, TRY003, `backend/savetube/containment.py:42`, Avoid specifying long messages outside the exception class
- ruff, TRY003, `backend/savetube/containment.py:50`, Avoid specifying long messages outside the exception class
- jscpd, clone, `.github/workflows/lint.yml:22`, 9 lines duplicated at .github/workflows/test.yml:51
