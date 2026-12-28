# Periodic checks 2026-12-28

Findings, import cycles, and Core joins at 248c7a553ea9 that the last run, at 3ad06d280737, did not report, vulnerable symbols the code calls, and advisories on the locked crates. One line each: tool, rule, file:line, message.

- oxlint, no-empty, `.claude/skills/verify-savetube/scripts/fixtures.js:69`, Unexpected empty block statements
- jscpd, clone, `.github/workflows/lint.yml:22`, 9 lines duplicated at .github/workflows/test.yml:51
- jscpd, clone, `frontend/src/components/channel-jobs.tsx:70`, 9 lines duplicated at frontend/src/pages/downloads.tsx:138
- jscpd, clone, `frontend/src/components/channel-jobs.tsx:85`, 8 lines duplicated at frontend/src/pages/downloads.tsx:154
- jscpd, clone, `frontend/src/components/jobs-table.tsx:400`, 13 lines duplicated at frontend/src/pages/encode.tsx:465
- jscpd, clone, `frontend/src/components/jobs-table.tsx:464`, 12 lines duplicated at frontend/src/pages/encode.tsx:522
- jscpd, clone, `frontend/src/index.css:69`, 7 lines duplicated at frontend/src/index.css:104
