# Security rollout

Status: doing

## Goal

Confirm that the `job-guard` admission policy on `savetube-prod` admits real recorder Jobs. Done when the step below passes on a live recording.

## Next steps

1. No real recorder Job has been created under `job-guard` yet (unverified). When the next live recording starts, check that its `savetube-recorder-<id>` Job exists and the scheduler log shows no `ValidatingAdmissionPolicy 'job-guard'` refusal. A refusal stops every recording: compare the Job with the live `job-guard` ConfigMap.
