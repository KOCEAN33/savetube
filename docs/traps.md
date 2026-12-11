# Traps

Failures paid for once that the code does not show.

## Permission classifier

- `.claude/settings.local.json` allows `gh pr merge`, `git rebase`, `git merge`, `git pull`, `git push origin main`, and `gh workflow run`. Without these entries the auto mode classifier blocks them as "Merge Without Review".
- The classifier denies the elevated production `psql` read until the user approves elevation in the session. See `docs/guides/testing.md` for the command.
- Copying an archive file out of the worker pod with `kubectl exec ... cat` is denied as "Production Reads". Download the same video with the local `savetube:after` image instead.
- A kubectl loop that watches a deploy is denied as "Production Deploy", and an Argo CD refresh annotation is denied too. Neither is needed: Argo CD deploys a release through webhooks, and the user does not want a deploy polled.

## Tools

- The harness `isolation: worktree` starts from the local main, which can lag far behind origin. Make worktrees with `git worktree add -b <branch> ../savetube-wt-<name> origin/main`.
- A command run through `kubectl exec` writes nothing to pod logs or Loki, and Python buffers its stdout until exit.
- `bsk` on `savetube.lab.hiriri.com` fails, because the page holds another extension's frame. The user checks the production UI.
- Host `uvx yt-dlp` lacks a JS challenge solver and may miss formats. Use the local image.
- respx cannot mock Authlib or Starlette's TestClient, because both use `httpx2`.
- pytest-cov fails 200 tests with `TypeError: 'InternalTraversal' object is not callable` from SQLAlchemy's Cython `_cache_key_cy.py`, with every coverage core. `DISABLE_SQLALCHEMY_CEXT_RUNTIME=1` does not help. A `sys.monitoring` line collector works: `/tmp/wt-run-split-plugin/linecov_plugin.py`, loaded with `-p linecov_plugin`.
- `make talos-config` fails off the home LAN. Use `talosctl patch mc --mode no-reboot` over the tailnet.
- A yt-dlp behind YouTube's current player fails its JS challenges (`[jsc] Error solving ... TypeError: a.addOnDisposeCallback is not a function`, then `n challenge solving failed`). A live recording then gets no formats and waits as if the stream had not started. A new yt-dlp release fixes it even with the same `yt-dlp-ejs`: test it in the worker pod by unpacking its wheel under `/tmp` and running `PYTHONPATH=<dir> python -m yt_dlp -F`.
- yt-dlp's default player clients fail `tv` on a members-only video ("The page needs to be reloaded") and fall back to `web_embedded`, whose media googlevideo answers with HTTP 403 while extraction succeeds. `--test` fetches too few bytes to show it. Reproduce with a full download, and compare `--extractor-args youtube:player_client=mweb`.
- YouTube's SABR-only experiment hits one account at a time. That account's cookies get only format 18 ("formats have been skipped as they are missing a URL"), so a pinned format such as a replace's `251+399` fails with "Requested format is not available". Compare `-F` with and without a copy of the profile's file from `/secrets/cookies` in the worker pod.
- A replaced cookie file drops its profile's `membership` rows. Until a poll that lists a members-only video of the channel checks it again, its members-only jobs wait (`no_member`). Ask the scheduler to poll the source now: `kubectl exec deploy/savetube-scheduler -c scheduler -- python -c "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8082/poll/<id>', method='POST'))"`.
- The `savetube-cookies` Secret syncs from 1Password every hour. `kubectl annotate externalsecret savetube-cookies force-sync=$(date +%s) --overwrite` syncs it at once.
- Argo CD self-heal reverts `kubectl scale` on a savetube Deployment within seconds. Stopping downloads takes the user's pause switch.
- `kubectl logs` loses a replaced pod's lines. Loki keeps them for 30 days: `curl -s -G https://loki.lab.hiriri.com/loki/api/v1/query_range --data-urlencode 'query={namespace="savetube-prod", container="worker"} |= "..."' --data-urlencode since=720h`.

## Code

- Without staging, `Settings.download_root` and `incoming_root` are one directory. A replace downloads in `<job id>/` and remuxes in `<job id>/remux/` under them, so code that clears the remux directory never clears its parent.
- `web/api/` and `jobs/` are packages whose `__init__.py` re-exports the old public names. A test patches a name on the submodule whose call site reads it, such as `jobs.runners.download`, `jobs.guards.PAUSE_POLL_SECONDS` or `web.api.scan.CHANNEL_PLAYLISTS_TIMEOUT`. Patching the package name has no effect.
- `ytdl.read_account` uses yt-dlp's private `YoutubeTab` methods `_download_webpage`, `extract_ytcfg`, `_extract_response` and `generate_api_headers`. A yt-dlp upgrade can break it, and then every profile shows "account unknown" with `cookies.account_failed` in the log.
- A per-channel aggregate joins `deps._channel_videos()`. `_of_channel(Channel.id)` in a join condition reruns its subquery per channel and video row and took 6.7 s on production. With a literal channel id it stays fast.
- `cli.py` keeps lazy imports on purpose: `savetube.queue` reads Settings at import, and the rest are role-specific heavy packages.
- `savetube_proto` on pg-dev holds seeded demo data. Its complete videos have no `dir_path` or `info`, so a playback test points a row at files and reverts it after.
