# 6. Release by a manual workflow that tags, builds, and deploys the chart and the image together

Status: superseded by ADR 9. Decided by the owner before this record; the pointer to that decision was not kept.

## Context

Development happens on main, and a push to main runs only lint and tests. A new chart on an old image can fail, as a livenessProbe on an image without a health endpoint did.

## Decision

A release is a manual run of the `image` workflow on main. It refuses any other ref, tests the commit, tags the next version, builds the image, and deploys it: one homelab-workloads commit sets both the image tag and the chart revision to that release. Nobody edits either value by hand, so the chart and the image always come from one release.