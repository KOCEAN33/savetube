# 7. Keep the Helm chart in this repository

Status: accepted. Decided by the owner before this record; the pointer to that decision was not kept.

The scheduler depends on names the chart renders: the recorder CronJob, the `recorder` container, and the environment variables. The chart `charts/savetube/` therefore lives beside the code that reads those names, and changes with it in one commit. The Argo CD Application is multi-source: the chart from this repository, and the values, ExternalSecrets, and static PV from homelab-workloads `savetube/`.
