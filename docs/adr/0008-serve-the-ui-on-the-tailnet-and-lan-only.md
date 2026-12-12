# 8. Serve the UI on the tailnet and LAN only, never through Cloudflare Tunnel

Status: accepted. Decided by the owner before this record; the pointer to that decision was not kept.

The UI is reached through the cluster Gateway from the tailnet and the LAN only. Cloudflare Tunnel is excluded because its terms forbid proxying video, and the UI plays stored videos (proxmox-talos-lab `docs/specs/50-applications.md`).

## Consequences

- No public HTTPS callback exists, so live detection cannot use WebSub push.

Revisit when: the UI stops serving video, or Cloudflare's terms change.
