# 9. Release by moving main to a tested develop commit

Status: accepted. The owner set how versions rise and left the rest of the flow to the agent (`owner 50224837 2027-01-02 07:43`). It supersedes ADR 6.

## Context

Under ADR 6 main held both work in progress and releases, so only a tag showed what production runs. The tag came before the image build, so a failed build left a version with no image. `feat` raised the minor version, which made the minor number count features instead of marking a breaking change.

## Decision

- Work and Renovate updates land on develop, where a push runs the checks and deploys nothing. main moves only by a fast-forward to a develop commit whose checks passed.
- That push is the release, and a manual run on main repeats one that did not finish. The run computes the version, builds the image, scans it, pushes it under that version only, tags the commit, and deploys. The tag comes after the image, so every tag has a scanned image.
- Every commit type raises patch, and a breaking change raises minor. The major version rises only through the run's `major` input, on the owner's order.
- One homelab-workloads commit sets both the image tag and the chart revision to the release, and nobody edits either by hand. A new chart on an old image can fail, as a livenessProbe on an image without a health endpoint did.
- The release run commits to neither branch, so develop stays a fast-forward of main.
