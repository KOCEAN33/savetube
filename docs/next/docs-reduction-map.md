# Docs reduction map

Every bullet and table row of `docs/plan/*.md` at commit `8c236ff`, by line number, with the slot it moves to. Workstream and next steps: `docs/next/docs-reduction.md`. Standard: llm-wiki `practices/agent-coding/repository-docs.md` (owner 370aafc7 2026-12-13).

## Classes

| Class | Goes to |
| --- | --- |
| README | `README.md`: purpose, requirements, how to run |
| ARCH | `ARCHITECTURE.md`: codemap, boundaries, invariants including absences, cross-cutting concerns |
| ADR | `docs/adr/`, passing llm-wiki `practices/architecture-decision-records.md` |
| CONTRACT | `docs/contracts/media-encoder-jobs.md` |
| TRAP | `docs/traps.md`: an outside trap no single code site owns |
| COMMENT | a code comment at the site named |
| PLAN | `docs/plans/encode-frame-rate.md` |
| MEAS | llm-wiki `projects/savetube-encode-fps.md` |
| RULE | a behavior rule: the test that exercises it, or NONE. RULE (UI) is frontend behavior; `e2e/smoke.py` checks only that the page and named controls render |
| CODE | a constant, log event, endpoint row, column list, or migration: the code, the OpenAPI schema, or git holds it; the line is deleted |
| CANDIDATE | an open question: `docs/candidates.md`, after checking it is still open |
| VAULT | a homelab fact: llm-wiki `projects/savetube.md` or the homelab page it links |
| DROP | an index, intro, example, or built plan step: deleted |

CODE, CANDIDATE, VAULT, and DROP extend the workstream's class list with the standard's "Facts kept out of repository docs" and the repo's own slots.

A RULE's test was picked by matching its name and body against the rule, then read by name. A rule partly covered names the covering test and the gap in parentheses.

## Checks before deleting

- `encode-frame-rate.md` 56-98: 43 rows (14 talk, 7 singing, 14 game, 8 3D live), while the text there and llm-wiki `projects/savetube-encode-fps.md` both say 41 streams. The vault page holds per-kind ranges only, not the per-stream rows, nor the 30 fps comparison table (104-114).
- `encode.md` 50: the VMAF clip measurement behind the `tune` and `cq` defaults is not in the vault page.
- `encode-frame-rate.md` 35: the NVDEC fps figures (664, 381, about 1,320) are not in the vault page, which holds the qualitative findings.
- `access.md` 43: a global concurrency cap across `worker` and recorders; no such cap was found in this pass, so the line may be stale.
- `operations.md` 12: the daily canary Job; check whether it exists before choosing CANDIDATE or DROP.
- `frontend.md` 144: the 1,447-video 6 ms figure is a measurement; the rollup threshold is the ADR.

## README.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 3 | README | purpose; drop the "Built:" status list |
| 7-18 | DROP | file index of docs/plan |
| 22-27 | README | requirements |
| 29 | README | "original quality" definition |
| 33 | CANDIDATE | statfs through virtiofs: still open? |
| 34 | CANDIDATE | membership account choice |
| 35 | CANDIDATE | members-only in RSS/videos.list, UUMO |
| 36 | CANDIDATE | issue 15274 fix released? |
| 37 | CANDIDATE | read-only Samba mount for watching |
| 38 | CANDIDATE | live chat capture during a live |
| 39 | CANDIDATE | offsite backup |
| 43-47 | DROP | build order, all built |

## background.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 5-21 | ADR | one custom app over existing tools: survey table is the ADR context |
| 25 | TRAP | --live-from-start experimental, broke 4 times in 2026 |
| 26 | TRAP | DVR window 120 h; DVR-off records from join |
| 27 | ARCH | detection latency costs only DVR-off streams |
| 28 | COMMENT | Dockerfile Deno install: JS runtime needed since 2025.11.12 |
| 29 | COMMENT | chart sidecar: bgutil has no auth, binds 127.0.0.1 |
| 30 | COMMENT | recorder cookie choice: issue 15274 |
| 31 | COMMENT | layout type rule: live_status/availability are info fields |
| 32 | COMMENT | ytdl.build_params sleep preset and rate limits |
| 36-43 | ADR | one Python app embeds yt-dlp, one Postgres, one UI; rejected Pinchflat-NGX variants |

## runtime.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 5 | ARCH | one image, three roles, recorder Job per live |
| 9-12 | ARCH | role codemap |
| 14 | ADR | recorder runs as its own Job so a rollout never cuts a recording; RBAC per role |
| 15 | COMMENT | k8s.py Job creation: copy CronJob jobTemplate, ownerReference for Argo, no video id in name |
| 16 | ARCH | migrate runs in single-replica scheduler init container; procrastinate SQL needs alembic revision -> TRAP |
| 17 | TRAP | job-guard ValidatingAdmissionPolicy: ConfigMap must exist before binding |
| 18 | ARCH | recorder writes only progress; scheduler applies outcome |
| 19 | RULE | `test_chart.py::test_every_role_runs_the_one_image_and_yt_dlp_pods_carry_the_sidecar` |
| 20 | ARCH | backend stack, one package one CLI |
| 21 | ADR | queue on Postgres (procrastinate), no Redis |
| 22 | ARCH | one Postgres role per process |
| 23 | TRAP | PgBouncer transaction mode: prepare_threshold=None, listen_notify off |
| 24 | CODE | metrics port |
| 28 | ARCH | user action reaches scheduler over HTTP, never a DB flag |
| 29 | CODE | scheduler API port |
| 30 | ARCH | scheduler one replica Recreate, Service reaches one pod |
| 31 | RULE | `test_chart.py::test_only_the_web_reaches_the_scheduler_api` |
| 32 | RULE | NONE |
| 33 | RULE | `test_scheduler_wake.py::test_the_staging_loop_moves_at_once_on_a_request_and_again_for_one_made_during_a_move` |
| 34 | RULE | `test_db_format_watch.py::test_api_probe_answers_504_when_the_scheduler_times_out` |
| 38 | RULE | `test_db_format_watch.py::test_a_manual_probe_refuses_a_video_not_complete` |
| 39 | RULE | `test_db_channels.py::test_api_channel_scan_keeps_the_cookie_free_tabs_when_a_profile_listing_fails` |
| 40 | RULE | `test_db_scheduler_requests.py::test_a_requested_source_polls_first_even_when_not_due_and_once_per_round` |
| 41 | RULE | `test_db_scheduler_requests.py::test_scheduler_api_asks_for_a_move_when_staging_is_set` |
| 42 | RULE | `test_db_delete_video.py::test_delete_answers_404_for_an_unknown_video` |
| 43 | RULE | `test_db_encode.py::test_scheduler_cancel` |
| 47 | CODE | progress_hooks/extract_info |
| 48 | COMMENT | ytdl: one YoutubeDL per download |
| 49 | COMMENT | worker spawn: child process because a thread cannot be killed |
| 50 | CODE | pyproject pin |
| 51 | ARCH | plugin client vs sidecar server |
| 52 | DROP | renovate.json5 and CLAUDE.md hold it |
| 53 | COMMENT | Dockerfile base: glibc because Deno lacks musl |

## access.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 5 | ARCH | backend is the OIDC client; browser holds only a signed session, no token reaches frontend |
| 6 | COMMENT | auth: internal Zitadel URL because the public one hairpins through Cloudflare (1-3.5 s) |
| 7 | RULE | `test_auth.py::test_confidential_client_sends_basic_auth` (secret set only) |
| 8 | VAULT | Zitadel project/app/role setup (homelab) |
| 9 | RULE | `test_auth.py::test_user_without_required_group_is_refused` |
| 10 | RULE | `test_config.py::test_web_refuses_to_start_without_a_required_group` |
| 11 | RULE | `test_auth.py::test_session_minted_without_the_group_is_refused_once_the_group_is_required` |
| 12 | RULE | NONE |
| 13 | RULE | `test_auth.py::test_login_sets_session_and_logout_ends_it` |
| 14 | RULE | NONE |
| 15 | RULE | `test_auth.py::test_unauthenticated_api_is_401` |
| 16 | RULE (UI) | NONE |
| 17 | RULE | `test_auth.py::test_callback_without_session_cookie_logs_no_cookie` |
| 21 | ARCH | boundary: only scheduler, worker, recorder mount cookies; the web pod never does |
| 22 | RULE | `test_db_cookies.py::test_api_cookie_profiles_the_general_profile_and_memberships` |
| 23 | RULE | `test_ytdl.py::test_cookie_copy_is_writable_and_passed` |
| 24 | RULE | `test_db_cookies.py::test_each_profile_account_is_read_once_per_file_content` |
| 25 | RULE | `test_db_cookies.py::test_each_profile_account_is_read_once_per_file_content` |
| 26 | RULE | `test_db_attention.py::test_a_cookie_profile_whose_account_read_failed_is_listed` (1 h retry: NONE) |
| 27 | RULE | `test_db_cookies.py::test_a_replaced_cookie_file_clears_every_video_level` |
| 28 | ARCH | boundary: the general profile and member profiles stay apart, so the real account sees few requests |
| 29 | RULE | `test_db_cookies.py::test_every_poll_takes_the_general_profile` |
| 30 | RULE | `test_db_cookies.py::test_a_members_only_download_takes_a_member_profile_and_no_other` |
| 31 | RULE | `test_db_channels.py::test_api_channel_scan_lists_members_only_tabs_with_the_member_profile` |
| 32 | RULE | `test_db_cookies.py::test_an_empty_tab_lists_again_with_the_member_profile` |
| 33 | RULE | ?BODY membership.check_failed |
| 34 | RULE | `test_db_cookies.py::test_a_level_refusal_of_a_download_fails_the_job_and_records_the_level` |
| 35 | RULE | ?BODY membership |
| 36 | RULE | `test_db_cookies.py::test_members_only_videos_wait_for_a_confirmed_member_profile` |
| 37 | RULE | `test_recording.py::test_a_members_only_refusal_retries_with_the_member_profile` |
| 38 | RULE | `test_db_cookies.py::test_a_members_only_refusal_retries_once_with_the_member_profile` |
| 39 | RULE | `test_db_cookies.py::test_a_sabr_refusal_retries_once_without_cookies` |
| 40 | RULE | `test_db_live_detection.py::test_a_members_only_live_is_probed_again_with_a_member_profile` |
| 41 | RULE | `test_db_cookies.py::test_api_cookie_profiles_the_general_profile_and_memberships` (API side; page NONE) |
| 42 | VAULT | cookie export procedure (operator step) |
| 43 | DROP | stale: no global concurrency cap across worker and recorders exists? verify |

## live.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 5 | RULE | `test_db_live_detection.py::test_watched_channels_watch_lives_and_have_an_enabled_tab` |
| 6 | RULE | NONE |
| 7 | COMMENT | live.py: RSS holds 15 newest |
| 8 | RULE | `test_db_live_detection.py::test_one_unreadable_feed_video_does_not_stop_detection` |
| 9 | RULE | `test_db_live_detection.py::test_premieres_get_no_record_job` |
| 10 | RULE | `test_db_live_detection.py::test_a_restarted_scheduler_probes_only_ids_no_earlier_check_probed` |
| 11 | RULE | `test_db_live_detection.py::test_a_check_cut_off_by_a_failing_probe_keeps_the_probes_before_it` |
| 12 | RULE | `test_db_live_detection.py::test_a_members_only_live_is_probed_again_with_a_member_profile` |
| 13 | RULE | `test_db_words.py::test_members_all_records_a_members_only_live_whatever_its_title` |
| 14 | RULE | `test_db_words.py::test_keep_all_records_a_live_whatever_its_title` |
| 15 | RULE | NONE |
| 16 | RULE | NONE |
| 17 | ARCH | absence: no Data API key |
| 18 | RULE | `test_db_live_detection.py::test_upcoming_stream_in_feed_gets_one_record_job_at_its_start` |
| 19 | DROP | timing observation |
| 20 | RULE | `test_db_live_detection.py::test_an_ended_live_whose_recording_still_runs_gets_no_vod_job` |
| 21 | ARCH | absence: no WebSub |
| 25 | RULE | `test_db_recorders.py::test_a_stream_starting_within_five_minutes_gets_its_recorder` |
| 26 | ARCH | a recording never waits on the database |
| 27 | RULE | `test_recording.py::test_a_recording_reads_back_from_its_job_arguments` |
| 28 | RULE | `test_recording.py::test_a_finished_recording_leaves_its_files_and_a_recorded_outcome` |
| 29 | RULE | `test_db_recorders.py::test_a_recording_made_while_the_database_is_down_is_stored` |
| 30 | RULE | `test_db_recorders.py::test_an_outcome_the_database_refused_is_applied_on_the_next_tick` |
| 31 | RULE | `test_db_recorders.py::test_a_running_job_whose_recorder_is_gone_ends_missed` |
| 32 | RULE | `test_recording.py::test_a_stream_still_upcoming_a_day_past_its_start_writes_not_started` |
| 33 | RULE | NONE |
| 34 | RULE | `test_ytdl.py::test_a_recording_skips_the_live_chat_an_archive_keeps` |
| 35 | RULE | NONE |
| 36 | RULE | `test_db_format_watch.py::test_a_finished_recording_is_verified_and_gets_its_audio_copy` |
| 37 | RULE | `test_recording.py::test_a_members_only_refusal_retries_with_the_member_profile` |
| 38 | ARCH | recording without VOD is the only copy and stays |
| 42 | COMMENT | watch.py: VOD serves H.264 first, VP9/AV1 later; live serves AAC 140 |
| 44 | RULE | `test_db_format_watch.py::test_a_backfilled_live_aired_long_ago_gets_no_watch` |
| 45 | RULE | `test_db_format_watch.py::test_a_live_with_only_an_upload_date_airs_at_its_midnight_utc` |
| 46 | RULE | `test_db_format_watch.py::test_only_due_watches_are_probed` |
| 47 | RULE | `test_db_format_watch.py::test_a_live_turned_members_only_is_probed_again_with_the_member_profile` |
| 48 | RULE | `test_formats.py::test_only_https_formats_without_drc_audio_count` |
| 49 | RULE | `test_formats.py::test_opus_ranks_over_aac_then_the_higher_abr` |
| 50 | RULE | `test_formats.py::test_a_stored_premium_format_is_never_replaced_by_a_better_codec` |
| 51 | RULE | `test_formats.py::test_the_stored_video_format_never_replaces_itself_whatever_its_listed_tbr` |
| 52 | RULE | `test_db_format_watch.py::test_a_replace_swaps_the_audio_and_keeps_the_recording_aside` |
| 53 | RULE | `test_db_format_watch.py::test_a_duration_difference_over_2_s_holds_the_replace` |
| 54 | RULE | `test_db_format_watch.py::test_a_replace_that_fails_its_checks_leaves_the_stored_file` |
| 55 | RULE | `test_db_format_watch.py::test_a_manual_swap_without_a_watch_keeps_the_original_7_days` |
| 56 | RULE | `test_db_format_watch.py::test_api_a_premium_hls_download_is_a_stored_row_not_recorded` |
| 57 | RULE | `test_db_format_watch.py::test_api_pick_of_video_and_audio_supersedes_a_queued_automatic_replace` |
| 58 | RULE | `test_db_format_watch.py::test_a_manual_probe_of_an_ended_watch_refreshes_the_formats_only` |
| 59 | RULE | `test_db_format_watch.py::test_a_watch_without_a_replace_ends_with_the_recording_in_place` |
| 60 | RULE | `test_db_format_watch.py::test_a_finished_recording_starts_a_watch` |
| 61 | RULE | `test_db_format_watch.py::test_a_watch_waits_for_its_running_replace_before_it_ends` |
| 62 | RULE | `test_db_video_quality.py::test_premium_reads_the_stored_video_stream` |
| 63 | RULE | `test_db_format_watch.py::test_a_queued_replace_gets_no_second` |
| 64 | RULE | `test_db_dispatch.py::test_a_replace_job_starts_when_no_archive_job_waits` |
| 65 | RULE | `test_db_format_watch.py::test_a_replace_swaps_the_audio_and_keeps_the_recording_aside` |
| 66 | CODE | log event list |

## archive.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 5 | RULE | `test_sources.py::test_bare_channel_yields_one_source_per_tab` |
| 6 | RULE | NONE |
| 7 | COMMENT | poll.py: tab entries lack channel_id |
| 8 | RULE | `test_db_playlists.py::test_poll_links_every_stored_video_and_cancels_queued_jobs_the_words_drop` |
| 9 | RULE | `test_db_dispatch.py::test_dispatch_queues_the_oldest_waiting_archive_jobs_up_to_the_free_slots` |
| 10 | RULE | `test_db_cookies.py::test_every_poll_takes_the_general_profile` |
| 11 | RULE | `test_db_cookies.py::test_an_empty_tab_lists_again_with_the_member_profile` |
| 12 | RULE | `test_db_cookies.py::test_members_only_videos_wait_for_a_confirmed_member_profile` |
| 13 | RULE | `test_db_cookies.py::test_members_all_exempts_members_only_videos_from_the_words` |
| 14 | RULE | NONE |
| 15 | RULE | `test_db_sources.py::test_poll_done_counts_each_skip_reason` |
| 16 | COMMENT | poll date cutoff reads approximate timestamp |
| 17 | RULE | `test_db_downloads.py::test_a_pinned_format_no_longer_offered_starts_over_and_a_real_failure_clears_the_parts` |
| 18 | RULE | `test_db_sources.py::test_api_refuses_a_write_without_the_csrf_header` |
| 22 | RULE | `test_db_channels.py::test_api_tracks_all_playlists_of_a_new_channel` |
| 23 | RULE | `test_db_words.py::test_playlists_source_makes_a_child_per_new_playlist_and_archives_nothing` |
| 24 | RULE | `test_db_playlists.py::test_patching_a_parent_copies_its_settings_but_not_its_words` |
| 25 | RULE | `test_db_playlists.py::test_a_child_is_disabled_not_deleted_and_never_recreated` |
| 26 | RULE | `test_db_playlists.py::test_a_playlist_gone_from_the_channel_disables_its_child` |
| 27 | ARCH | each playlist its own source; video_source keeps membership |
| 28 | RULE | `test_db_sources.py::test_playlist_sources_carry_their_title` |
| 29 | RULE | `test_db_words.py::test_playlist_source_skips_other_channels_unless_allowed` |
| 30 | RULE | `test_db_channels.py::test_api_creates_a_channel_with_its_settings_and_archiving_sources` |
| 31 | RULE | `test_db_channels.py::test_a_channel_page_sees_videos_its_tabs_list_from_another_uploader` |
| 35 | RULE | `test_db_words.py::test_poll_and_preview_merge_global_channel_and_source_words` |
| 36 | RULE | `test_db_playlists.py::test_a_child_merges_parent_words_and_each_uploaders_channel_words` |
| 37 | RULE | `test_words.py::test_matches_is_case_insensitive_and_exclude_wins` |
| 38 | DROP | example |
| 39 | RULE | `test_db_cookies.py::test_members_all_exempts_members_only_videos_from_the_words` |
| 40 | RULE | `test_db_words.py::test_playlists_pass_keeps_every_playlist_entry_the_exclude_words_allow` |
| 41 | RULE | `test_db_words.py::test_keep_all_skips_every_title_word_but_not_the_other_checks` |
| 42 | RULE | `test_db_playlists.py::test_the_streams_tab_decides_live_words_when_it_watches` |
| 43 | RULE | `test_db_words.py::test_a_global_exclude_word_stops_a_live_detection` |
| 44 | RULE | `test_db_playlists.py::test_poll_links_every_stored_video_and_cancels_queued_jobs_the_words_drop` |
| 45 | RULE | `test_db_playlists.py::test_a_queued_job_another_source_lists_is_cancelled_unless_an_archiving_source_wants_it` |
| 46 | RULE | `test_db_playlists.py::test_api_words_without_a_row_and_word_limits` |
| 47 | CODE | tables |
| 48 | RULE | `test_db_words.py::test_poll_keeps_the_full_listing_and_archives_titles_the_words_pass` |
| 49 | RULE | `test_words.py::test_extract_takes_only_the_outermost_bracket` |
| 50 | RULE | `test_words.py::test_rank_keeps_the_top_30` |
| 56-58 | CODE | endpoint table rows (OpenAPI) |
| 59 | RULE | `test_db_scheduler_requests.py::test_api_poll_now_asks_the_scheduler` |
| 60 | RULE | `test_db_words.py::test_api_channel_playlists_reports_a_yt_dlp_failure_as_502` |
| 61 | RULE | `test_db_words.py::test_api_global_and_channel_words` |
| 62 | RULE | `test_db_channels.py::test_api_title_preview_merges_stored_global_and_channel_words` |
| 63-66 | CODE | endpoint table rows (OpenAPI) |
| 68 | RULE | `test_words.py::test_normalize_words` |
| 72 | RULE | `test_db_sources.py::test_a_source_lists_without_downloading_until_archiving_is_on` |
| 73 | RULE | NONE |
| 74 | RULE | `test_db_scheduler_requests.py::test_api_archiving_on_asks_the_scheduler_to_poll` |
| 75 | CODE | migration 0003 |
| 76 | RULE | NONE |
| 77 | RULE | `test_db_blocks.py::test_api_pauses_and_resumes_archive_downloads` |
| 78 | RULE | `test_db_blocks.py::test_a_worker_hands_back_a_job_while_paused` |
| 79 | RULE | `test_db_blocks.py::test_a_pause_interrupts_a_running_archive_download_and_keeps_its_parts` |
| 80 | RULE | `test_log_secrets.py::test_a_failed_pause_check_logs_the_error_class_without_its_sql` |
| 81 | RULE | NONE |
| 82 | RULE | `test_db_blocks.py::test_api_pauses_and_resumes_archive_downloads` |
| 83 | RULE | NONE |
| 87 | RULE | `test_db_dispatch.py::test_api_download_settings_and_job_deferral` |
| 88 | RULE | `test_db_dispatch.py::test_dispatch_with_max_concurrent_1_and_one_running_queues_nothing` |
| 89 | RULE | `test_db_dispatch.py::test_an_admitted_archive_runs_with_the_rate_limit` |
| 90 | RULE | `test_limits.py::test_a_window_across_midnight` |
| 91 | RULE | `test_limits.py::test_a_disabled_window_is_ignored_and_keeps_its_times` |
| 92 | CODE | migration 0013 |
| 93 | RULE | NONE |
| 94 | RULE | `test_db_daily_limit.py::test_the_daily_count_resets_at_midnight_in_seoul` |
| 95 | RULE | NONE |
| 96 | RULE | `test_db_daily_limit.py::test_a_download_running_when_the_daily_limit_is_reached_runs_to_the_end` |
| 97 | RULE | `test_db_dispatch.py::test_dispatch_queues_the_oldest_waiting_archive_jobs_up_to_the_free_slots` |
| 98 | RULE | `test_db_daily_limit.py::test_dispatch_fills_only_the_slots_the_daily_limit_leaves` |
| 99 | RULE | `test_db_daily_limit.py::test_the_daily_limit_defers_to_the_later_of_midnight_and_the_window` |
| 100 | RULE | `test_db_cleanup.py::test_a_dispatched_job_whose_queue_job_was_deleted_goes_back_to_waiting` |
| 101 | RULE | `test_db_daily_limit.py::test_the_daily_limit_hands_back_a_4th_start_at_limit_3` |
| 102 | RULE | `test_db_reclaim.py::test_a_worker_still_ends_its_own_queue_job` |
| 103 | RULE | `test_db_dispatch.py::test_api_download_settings_and_job_deferral` |
| 104 | CODE | migration 0006 |
| 105 | ARCH | health on own loop vs job ownership in Postgres; metrics thread cannot show a hung loop |
| 106 | RULE | `test_jobs.py::test_a_youtube_block_is_the_bot_check_or_429` |
| 107 | RULE | `test_db_gone.py::test_a_lone_bare_unavailable_whose_check_fails_is_a_youtube_block` |
| 108 | RULE | `test_db_blocks.py::test_a_third_bare_unavailable_in_a_row_is_a_youtube_block` |
| 109 | RULE | `test_db_gone.py::test_a_streak_of_bare_unavailable_whose_check_plays_marks_the_video_gone` |
| 110 | RULE | `test_db_gone.py::test_a_lone_bare_unavailable_whose_check_plays_marks_the_video_gone` |
| 111 | RULE | `test_db_blocks.py::test_a_youtube_block_interrupts_the_archive_job_and_pauses_downloads` |
| 112 | RULE | `test_limits.py::test_the_block_backoff_doubles_from_30_minutes_up_to_12_hours` |
| 113 | RULE | `test_db_blocks.py::test_a_block_while_paused_interrupts_without_lengthening_the_pause` |
| 114 | RULE | `test_db_blocks.py::test_a_worker_hands_back_a_job_while_blocked` |
| 115 | RULE | `test_db_blocks.py::test_dispatch_sends_nothing_while_blocked_then_one_probe` |
| 116 | RULE | NONE |
| 117 | RULE | NONE |
| 118 | CODE | migration 0009 |
| 119 | RULE | `test_db_blocks.py::test_a_403_runs_again_with_the_mweb_client_before_any_profile_block` |
| 120 | RULE | `test_ytdl.py::test_an_archive_refuses_a_throttled_list_of_only_format_18` |
| 121 | RULE | `test_db_cookies.py::test_a_sabr_refusal_retries_once_without_cookies` |
| 122 | RULE | `test_db_blocks.py::test_a_403_after_the_client_fallback_too_pauses_the_profile` |
| 123 | RULE | `test_db_blocks.py::test_a_403_with_a_member_profile_pauses_that_profile_only` |
| 124 | RULE | `test_db_blocks.py::test_a_worker_hands_back_a_members_only_job_with_no_member` |
| 125 | RULE | `test_db_blocks.py::test_a_worker_hands_back_a_job_whose_profile_is_paused` |
| 126 | RULE | `test_db_blocks.py::test_a_success_with_the_profile_after_its_pause_resets_it` |
| 127 | CODE | migration 0030 |
| 128 | RULE | `test_db_reclaim.py::test_reclaim_takes_a_worker_as_stalled_after_300_s_without_a_heartbeat` |
| 129 | COMMENT | scheduler STALLED_HEARTBEAT_SECONDS: why 300 s |
| 130 | RULE | `test_db_format_watch.py::test_a_replace_whose_row_is_no_longer_queued_does_not_run` |
| 131 | RULE | `test_db_reclaim.py::test_a_disowned_run_that_fails_writes_nothing` |
| 135, 137-140 | CODE | endpoint table rows (OpenAPI) |
| 136 | RULE | `test_db_daily_limit.py::test_api_daily_limit_window_switch_and_todays_count` |
| 144 | RULE | `test_db_downloads.py::test_a_retry_resumes_the_parts_with_the_pinned_format_and_counts_no_attempt` |
| 145 | RULE | `test_db_network.py::test_a_network_error_interrupts_the_archive_job_and_keeps_the_parts` |
| 146 | RULE | `test_db_sources.py::test_a_video_out_of_attempts_gets_one_more_job_a_week_after_its_last_failure` |
| 147 | RULE | `test_db_job_retry.py::test_only_the_newest_failed_archive_job_is_retryable_and_a_retry_queues_a_new_job` |
| 148 | RULE | NONE |
| 149 | RULE | NONE |
| 150 | RULE | `test_db_network.py::test_a_network_error_interrupts_the_archive_job_and_keeps_the_parts` |
| 151 | COMMENT | ytdl.build_params: library yt-dlp retries nothing without these |
| 152 | RULE | `test_db_downloads.py::test_a_worker_shutdown_interrupts_the_download_and_keeps_its_parts` |
| 153 | RULE | `test_db_network.py::test_a_network_error_with_no_bytes_added_is_marked_as_a_stall` |
| 154 | RULE | `test_db_network.py::test_a_sixth_network_stall_in_a_row_fails_the_job` |
| 155 | RULE | `test_db_downloads.py::test_a_worker_shutdown_interrupts_the_download_and_keeps_its_parts` |
| 156 | CODE | chart terminationGracePeriodSeconds |
| 157 | RULE | `test_db_downloads.py::test_a_retry_resumes_the_parts_with_the_pinned_format_and_counts_no_attempt` |
| 158 | RULE | `test_db_downloads.py::test_a_retry_resumes_the_parts_with_the_pinned_format_and_counts_no_attempt` |
| 159 | RULE | `test_db_downloads.py::test_a_resumed_run_skips_a_finished_chat_replay` |
| 160 | RULE | `test_db_downloads.py::test_a_pinned_format_no_longer_offered_starts_over_and_a_real_failure_clears_the_parts` |
| 161 | COMMENT | ytdl.format_server_error: googlevideo HTTP 500 on some formats |
| 162 | COMMENT | ytdl.format_server_error: HLS copy fails as empty file |
| 163 | RULE | `test_db_network.py::test_a_format_googlevideo_refuses_is_excluded_within_the_attempt` |
| 164 | RULE | `test_ytdl.py::test_excluding_formats_drops_them_from_every_alternative` |
| 165 | RULE | `test_db_network.py::test_the_format_fallback_stops_after_3_exclusions` |
| 166 | RULE | `test_db_network.py::test_a_resumed_download_falls_back_and_keeps_the_other_parts` |
| 167 | RULE | NONE |
| 168 | RULE | `test_db_store.py::test_store_moves_download_and_records_video` |
| 169 | RULE | `test_db_cleanup.py::test_cleanup_deletes_partial_directories_no_job_wants_after_7_days` |
| 170 | RULE | `test_db_cleanup.py::test_cleanup_clears_progress_of_every_job_not_running` |
| 171 | RULE | `test_db_downloads.py::test_an_integrity_failure_downloads_again_from_zero_once` |
| 172 | RULE | `test_integrity.py::test_a_stream_shorter_than_its_exact_filesize_fails` |
| 173 | RULE | `test_integrity.py::test_the_merged_file_lasts_within_2_s_or_1_percent_of_the_info_duration` |
| 174 | RULE | `test_integrity.py::test_only_a_resumed_download_gets_the_packet_pass` |
| 175 | RULE | `test_integrity.py::test_without_ffprobe_and_ffmpeg_only_the_sizes_are_checked` |
| 176 | RULE | `test_db_downloads.py::test_an_integrity_failure_downloads_again_from_zero_once` |
| 177 | RULE | `test_db_downloads.py::test_a_fresh_download_is_verified_without_the_packet_pass` |
| 178 | RULE | `test_db_format_watch.py::test_a_recording_that_fails_its_checks_is_stored_unverified` |
| 179 | RULE (UI) | NONE |
| 183 | RULE | `test_db_audio.py::test_an_archived_video_gets_its_audio_copy_beside_it_in_the_tree` |
| 184 | RULE | `test_audio.py::test_the_audio_stream_is_copied_beside_the_video_by_codec` |
| 185 | RULE | `test_audio.py::test_the_audio_stream_is_copied_beside_the_video_by_codec` |
| 186 | RULE | `test_audio.py::test_a_failed_copy_leaves_no_file_behind` |
| 187 | RULE | `test_db_audio.py::test_an_archived_video_gets_its_audio_copy_beside_it_in_the_tree` |
| 188 | RULE | `test_audio.py::test_a_file_without_video_or_audio_is_skipped` |
| 189 | RULE | `test_db_audio.py::test_a_failed_audio_copy_logs_a_warning_and_the_video_stays_complete` |
| 190 | RULE | `test_db_format_watch.py::test_a_finished_recording_is_verified_and_gets_its_audio_copy` |
| 191 | RULE | `test_db_audio.py::test_the_audio_backfill_writes_missing_copies_once` |
| 192 | RULE | `test_db_audio.py::test_the_audio_backfill_writes_missing_copies_once` |
| 193 | RULE | NONE |
| 194 | RULE | `test_db_audio.py::test_the_extract_audio_command_dry_run` |
| 195 | RULE | `test_db_audio.py::test_the_recording_backfill_verifies_each_unverified_recording_once` |

## storage.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 5-22 | CODE | table list (models) |
| 23 | RULE | `test_db_store.py::test_store_drops_fragment_lists_and_download_records_from_the_info` |
| 25 | RULE | `test_db_channels.py::test_a_tab_poll_gives_an_existing_channel_its_avatar` |
| 26 | CODE | state enum |
| 27 | COMMENT | generated quality columns: reason (TOASTed info 2 s vs 1 ms) at the model |
| 28 | RULE | NONE |
| 29-51 | CODE | per-migration history |
| 52 | RULE | `test_db_downloads.py::test_the_job_row_names_the_step_after_the_last_byte` |
| 53 | RULE | `test_db_cleanup.py::test_cleanup_clears_progress_of_every_job_not_running` |
| 54 | CODE | migration 0005 |
| 55 | ARCH | invariant: .info.json beside each video is the source of truth |
| 56 | ARCH | invariant: a playlist is a relation, a video sits once under its uploader |
| 60-73 | ARCH | tree layout incl. .incoming/.originals/.encode |
| 75 | ARCH | video directory contents |
| 76 | RULE | `test_layout.py::test_classify_first_match_wins` |
| 77 | ARCH | invariant: channel directory name fixed at first add |
| 78 | ARCH | invariant: downloads land in .incoming on the same dataset, final move is a rename |
| 79 | RULE | `test_layout.py::test_long_utf8_title_is_cut_on_a_character_boundary` |
| 80 | CODE | format selector |
| 81 | RULE | `test_ytdl.py::test_a_download_prefers_av1_over_premium_vp9_at_the_same_resolution` |
| 82 | RULE | `test_containment.py::test_video_dir_path_refuses_a_directory_that_is_not_this_videos` |
| 83 | ARCH | only directory names carry a title |
| 84 | RULE | NONE |
| 88 | ARCH | staging volume on quiet disks, batch moves |
| 95 | RULE | `test_db_store.py::test_store_replaces_a_ready_dir_a_dead_attempt_left_behind` |
| 96 | RULE | `test_db_staging_mover.py::test_poll_counts_a_staged_video_as_stored` |
| 97 | RULE | `test_scheduler_wake.py::test_the_staging_loop_moves_at_once_on_a_request_and_again_for_one_made_during_a_move` |
| 98 | RULE | `test_staging.py::test_a_full_batch_moves_while_a_download_runs` |
| 99 | RULE | `test_staging.py::test_low_free_space_moves_whatever_waits` |
| 100 | RULE | `test_staging.py::test_an_idle_hour_without_downloads_moves_a_small_batch` |
| 101 | RULE | `test_scheduler_wake.py::test_the_staging_loop_moves_at_once_on_a_request_and_again_for_one_made_during_a_move` |
| 102 | RULE | `test_db_staging_mover.py::test_the_mover_moves_staged_videos_into_the_tree_after_an_idle_hour` |
| 103 | RULE | `test_db_staging_mover.py::test_the_mover_finishes_a_move_cut_off_after_the_rename` |
| 104 | RULE | `test_db_staging_mover.py::test_the_mover_requeues_a_staged_video_whose_files_are_gone` |
| 105 | RULE | NONE |
| 106 | RULE | `test_db_staging_mover.py::test_the_mover_touches_nothing_while_staging_is_unmounted` |
| 107 | RULE | NONE |
| 108 | RULE | NONE |
| 109 | TRAP | staging PVC root owned by root: chown init container, not fsGroup |
| 110 | RULE | NONE |
| 114 | DROP | motivation line |
| 116 | ARCH | scheduler deletes, web mounts archive read-only |
| 117 | RULE | `test_db_delete_video.py::test_delete_refuses_a_dir_path_that_is_not_the_videos_directory` |
| 118 | RULE | `test_db_delete_video.py::test_delete_removes_the_files_and_keeps_a_deleted_row` |
| 119 | RULE | `test_db_delete_video.py::test_poll_queues_no_archive_job_for_a_deleted_video` |
| 120 | RULE | `test_db_delete_video.py::test_delete_refuses_a_video_a_job_holds` |
| 121 | RULE | NONE |
| 122 | RULE | `test_db_delete_video.py::test_delete_removes_the_files_and_keeps_a_deleted_row` |

## frontend.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 5 | ARCH | React + shadcn/ui from dashboard-01 |
| 6 | ARCH | Vite static bundle served by FastAPI |
| 7 | ADR | library layout: sidebar lists channels, no global search (owner choice) |
| 8 | RULE (UI) | NONE |
| 9 | RULE (UI) | `e2e/smoke.py::check_videos` (presence only) |
| 10 | RULE | `test_db_channels.py::test_api_filters_videos_by_the_uploader_name_across_channels` |
| 11 | RULE (UI) | `e2e/smoke.py::check_videos` (presence only) |
| 12 | RULE | `test_db_video_quality.py::test_filters_by_resolution_bucket_on_the_short_side` |
| 13 | RULE (UI) | `e2e/smoke.py::check_live` (presence only) |
| 14 | RULE (UI) | NONE |
| 15 | RULE (UI) | NONE |
| 16 | RULE (UI) | `e2e/smoke.py::check_live` (presence only) |
| 17 | RULE (UI) | NONE |
| 18 | RULE (UI) | NONE |
| 19 | RULE (UI) | `e2e/smoke.py::check_settings` (presence only) |
| 20 | RULE (UI) | NONE |
| 21 | RULE (UI) | `e2e/smoke.py::check_settings` (presence only) |
| 22 | RULE (UI) | NONE |
| 23 | RULE (UI) | NONE |
| 24 | RULE (UI) | NONE |
| 25 | RULE (UI) | NONE |
| 26 | RULE (UI) | NONE |
| 27 | RULE (UI) | NONE |
| 28 | RULE (UI) | NONE |
| 32 | RULE (UI) | NONE |
| 33 | RULE | `test_db_attention.py::test_items_list_newest_first` |
| 34 | RULE | `test_db_attention.py::test_an_unresolved_archive_failure_is_listed_and_a_fixed_one_is_not` |
| 35 | RULE | `test_db_attention.py::test_a_missed_recording_is_listed_until_its_vod_is_stored` |
| 36 | RULE | `test_db_attention.py::test_a_replace_that_failed_after_an_interrupted_run_is_listed` |
| 37 | RULE | `test_db_attention.py::test_only_a_video_whose_latest_encode_failed_is_listed` |
| 38 | RULE | `test_db_format_watch.py::test_api_lists_no_held_replace_once_dismissed` |
| 39 | RULE | `test_db_attention.py::test_a_failing_source_with_a_channel_is_listed` |
| 40 | RULE | `test_db_attention.py::test_a_cookie_profile_whose_account_read_failed_is_listed` |
| 41 | RULE (UI) | NONE |
| 42 | RULE | `test_db_attention.py::test_a_dismissed_archive_failure_leaves_the_unresolved_job_list` |
| 43 | RULE (UI) | NONE |
| 44 | RULE (UI) | NONE |
| 45 | RULE (UI) | `e2e/smoke.py::check_home` (presence only) |
| 46 | RULE | `test_db_staging_mover.py::test_api_counts_the_videos_waiting_on_staging` |
| 47 | RULE (UI) | NONE |
| 48 | RULE (UI) | NONE |
| 49 | RULE (UI) | `e2e/smoke.py::check_home` (presence only) |
| 50 | RULE | `test_db_channels.py::test_api_channel_statistics_follow_the_channel_list_rule` |
| 51 | RULE (UI) | NONE |
| 55 | RULE (UI) | `e2e/smoke.py::check_downloads` (presence only) |
| 56 | RULE | `test_db_dispatch.py::test_api_lists_active_jobs_in_the_order_the_worker_takes_them` |
| 57 | RULE (UI) | NONE |
| 58 | RULE (UI) | NONE |
| 59 | RULE (UI) | `e2e/smoke.py::check_downloads` (presence only) |
| 60 | RULE | `test_db_attention.py::test_a_dismissed_archive_failure_leaves_the_unresolved_job_list` |
| 61 | RULE (UI) | `e2e/smoke.py::check_downloads` (presence only) |
| 62 | RULE | `test_db_gone.py::test_api_jobs_carry_the_video_state_and_a_gone_video_is_not_retryable` |
| 63 | RULE (UI) | NONE |
| 67 | RULE | `test_db_encode.py::test_api_pages_the_waiting_and_finished_jobs` |
| 68 | RULE | `test_db_encode.py::test_api_settings_start_off_and_save` |
| 69 | RULE | `test_db_encode.py::test_api_summary_counts_savings_of_succeeded_results_only` |
| 70 | RULE | `test_db_encode.py::test_api_pages_the_waiting_and_finished_jobs` |
| 71 | RULE (UI) | NONE |
| 72 | RULE | `test_db_encode.py::test_api_pages_the_waiting_and_finished_jobs` |
| 76 | DROP | intro |
| 78 | RULE | `test_db_channels.py::test_api_channel_scan_lists_the_first_page_of_each_tab_and_the_playlists` |
| 79 | RULE (UI) | NONE |
| 80 | RULE (UI) | NONE |
| 81 | RULE | `test_db_channels.py::test_api_creates_a_channel_with_its_settings_and_archiving_sources` |
| 83 | DROP | intro |
| 87 | RULE | `test_db_channels.py::test_api_marks_a_channel_tracked_only_when_a_source_names_it` |
| 88 | RULE (UI) | NONE |
| 89 | RULE (UI) | `e2e/smoke.py::check_channel` (presence only) |
| 90 | RULE (UI) | NONE |
| 91 | RULE | `test_db_channels.py::test_api_lists_a_source_s_videos_a_playlists_parent_s_and_oldest_first` |
| 92 | RULE (UI) | NONE |
| 93 | RULE (UI) | NONE |
| 94 | RULE (UI) | NONE |
| 95 | RULE (UI) | NONE |
| 96 | RULE (UI) | NONE |
| 97 | RULE (UI) | NONE |
| 98 | RULE (UI) | NONE |
| 99 | RULE (UI) | NONE |
| 100 | RULE (UI) | NONE |
| 101 | RULE (UI) | NONE |
| 102 | RULE (UI) | NONE |
| 103 | RULE (UI) | NONE |
| 104 | RULE | `test_db_downloads.py::test_the_job_row_names_the_step_after_the_last_byte` |
| 105 | RULE | `test_db_channels.py::test_a_channel_page_sees_videos_its_tabs_list_from_another_uploader` |
| 106 | RULE | `test_db_channels.py::test_api_channel_counts_use_the_channel_page_rule` |
| 107 | ARCH | absence: no endpoint serves stored thumbnails; i.ytimg.com loads them |
| 111-130 | CODE | endpoint table rows (OpenAPI); status and filter rules are B rows below |
| 111 | RULE | `test_db_channels.py::test_api_channel_scan_lists_the_first_page_of_each_tab_and_the_playlists` |
| 112 | RULE | `test_db_channels.py::test_api_title_preview_merges_stored_global_and_channel_words` |
| 113 | RULE | `test_db_channels.py::test_api_creates_a_channel_with_its_settings_and_archiving_sources` |
| 114 | RULE | `test_db_job_retry.py::test_api_unresolved_drops_an_interrupted_row_a_later_failure_followed` |
| 115 | RULE | `test_db_job_retry.py::test_only_the_newest_failed_archive_job_is_retryable_and_a_retry_queues_a_new_job` |
| 116 | RULE | `test_db_channels.py::test_api_counts_jobs_by_state` |
| 117 | RULE | `test_k8s.py::test_a_recorder_shows_its_newest_pod_and_its_failed_retries` |
| 118 | RULE | `test_db_staging_mover.py::test_api_counts_the_videos_waiting_on_staging` |
| 119 | RULE | `test_db_scheduler_requests.py::test_api_move_now_asks_the_scheduler` |
| 120 | RULE | `test_db_video_quality.py::test_rows_carry_the_stored_stream_quality` |
| 121 | RULE | `test_db_api_media.py::test_media_is_404_until_the_video_is_complete` |
| 122 | RULE | `test_db_api_media.py::test_audio_serves_the_opus_copy_as_ogg` |
| 123 | RULE | `test_db_api_media.py::test_subtitles_lists_stored_vtt_languages_with_labels` |
| 124 | RULE | `test_db_api_media.py::test_subtitles_serves_the_vtt_file` |
| 125 | RULE | `test_db_attention.py::test_items_list_newest_first` |
| 126 | RULE | `test_db_attention.py::test_a_job_names_the_kind_its_dismissal_takes` |
| 127 | RULE | `test_db_format_watch.py::test_api_stored_rows_show_the_size_the_info_dict_holds` |
| 128 | RULE | `test_db_format_watch.py::test_api_probe_answers_504_when_the_scheduler_times_out` |
| 129 | RULE | `test_db_format_watch.py::test_api_pick_of_video_and_audio_supersedes_a_queued_automatic_replace` |
| 130 | RULE | `test_db_delete_video.py::test_delete_removes_the_files_and_keeps_a_deleted_row` |
| 134 | RULE (UI) | `e2e/smoke.py::check_video` (presence only) |
| 135 | RULE (UI) | NONE |
| 136 | RULE (UI) | `e2e/smoke.py::check_formats` (presence only) |
| 137 | RULE (UI) | `e2e/smoke.py::check_formats` (presence only) |
| 138 | RULE (UI) | NONE |
| 139 | RULE (UI) | NONE |
| 140 | RULE (UI) | NONE |
| 144 | ADR | statistics read base tables, no rollup until a query passes 100 ms (1,447 videos at 6 ms -> MEAS) |
| 148-154 | CODE | widget source table |
| 156 | RULE | `test_jobs.py::test_a_job_reason_is_one_plain_line_of_its_log_tail` |
| 157 | RULE | NONE |
| 158 | RULE | `test_db_recorders.py::test_a_stream_that_never_started_ends_missed` |

## encode.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 3 | ARCH | external encoder; savetube stays the only writer of the archive tree |
| 5 | CONTRACT | ownership and change rule of the contract |
| 9 | RULE | `test_db_encode.py::test_a_complete_h264_video_gets_one_queue_file` |
| 10 | RULE | `test_db_encode.py::test_api_settings_start_off_and_save` |
| 11 | RULE | `test_db_format_watch.py::test_a_replace_of_the_video_stream_supersedes_its_encode` |
| 12 | RULE | NONE |
| 13 | RULE | `test_db_encode.py::test_a_source_under_10_mib_is_not_queued` |
| 14 | RULE | `test_db_encode.py::test_the_queue_holds_the_3_largest_videos` |
| 18-27 | CONTRACT | options and motion score |
| 31 | CODE | defaults |
| 32 | RULE | `test_db_encode.py::test_a_job_takes_the_options_its_title_resolves` |
| 33 | RULE | `test_db_encode.py::test_a_job_takes_the_options_its_title_resolves` |
| 34 | RULE | `test_db_encode.py::test_a_job_takes_the_options_its_title_resolves` |
| 35 | RULE | NONE |
| 36 | RULE | `test_words.py::test_matches_is_case_insensitive_and_exclude_wins` |
| 38 | CONTRACT | derived profile name |
| 40-48 | CONTRACT | legacy named profiles |
| 50 | MEAS | VMAF measurement behind tune/cq defaults (not in the vault page yet) |
| 54 | CONTRACT | share and login |
| 56 | CONTRACT | .encode path; B: walks skip .encode |
| 60 | CONTRACT | job moves by rename |
| 62-68 | CONTRACT | folder table |
| 70 | RULE | `test_db_encode.py::test_the_queue_holds_the_3_largest_videos` |
| 71 | CONTRACT | temp name then rename; only .json is a job |
| 72 | RULE | `test_db_encode.py::test_a_job_file_gone_10_minutes_after_queueing_is_lost` |
| 73 | RULE | `test_db_encode.py::test_a_requeued_failure_drops_its_files_and_queues_the_video_again` |
| 74 | RULE | `test_db_encode.py::test_scheduler_cancel` |
| 78 | RULE | `test_db_encode.py::test_a_result_failing_a_check_moves_to_failed` |
| 79 | RULE | `test_db_encode.py::test_a_measured_result_runs_at_the_rate_its_motion_picks` |
| 80 | RULE | `test_db_encode.py::test_a_stored_file_changed_since_queueing_fails_the_result` |
| 81 | RULE | `test_db_encode.py::test_a_result_failing_a_check_moves_to_failed` |
| 82 | RULE | `test_db_encode.py::test_a_result_waits_while_a_replace_is_queued` |
| 83 | RULE | `test_db_encode.py::test_a_valid_result_replaces_the_stored_file` |
| 84 | RULE | NONE |
| 85 | RULE | `test_db_encode.py::test_nothing_is_queued_while_disabled` |

## encode-frame-rate.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 3 | DROP | plan goal, built (steps 1-5) |
| 9-13 | DROP | built: encode.md Profiles and code hold it; 13 3D/3dio note -> MEAS (in vault) |
| 17-20 | DROP | built: duplicated in encode.md 27 (CONTRACT) |
| 24-28 | DROP | built: in encode.md (CONTRACT) |
| 32-34 | DROP | built in media-encoder; vault holds the NVDEC facts |
| 35 | MEAS | NVDEC fps measurement (vault holds part: check 664/381/1320 fps figures) |
| 36 | DROP | pointer, in vault Sources |
| 40-42 | DROP | built (migration 0037, API, job_options) |
| 46-48 | PLAN | step 6: re-download frame-lost videos -> docs/plans/encode-frame-rate.md |
| 52 | MEAS | measurement header |
| 56-98 | MEAS | per-stream motion table, 43 rows (text says 41); vault holds only per-kind ranges |
| 104-114 | MEAS | 30 fps encode comparison table; not in the vault |
| 118-122 | DROP | steps 1-5 built |
| 123 | PLAN | step 6 |

## operations.md

| Lines | Class | Destination or test |
| --- | --- | --- |
| 5 | ARCH | Discord only for what loses content; rest in Needs attention |
| 6 | RULE | `test_db_notify.py::test_a_dismissed_recording_failure_posts_nothing` |
| 7 | RULE | `test_db_notify.py::test_a_cookie_profile_posts_again_after_it_reads_and_signs_out_again` |
| 8 | RULE | `test_db_notify.py::test_no_webhook_posts_nothing` |
| 9 | RULE | `test_db_notify.py::test_a_failed_post_is_sent_again_next_tick` |
| 10 | VAULT | 1Password item for the webhook (homelab) |
| 11 | RULE | NONE |
| 12 | CANDIDATE | daily canary Job: verify built? else unbuilt -> docs/plans or candidates |
| 16 | ARCH | log reader is the operator; Loki 30 days |
| 17 | ARCH | logs = now; metrics/UI = history |
| 18 | RULE | `test_logs.py::test_an_event_line_is_logfmt_in_seoul_time` |
| 19 | ARCH | why logfmt |
| 20 | RULE | `test_logs.py::test_an_event_line_is_logfmt_in_seoul_time` |
| 21 | RULE | `test_logs.py::test_a_library_line_carries_logger_and_msg` |
| 22 | RULE | NONE |
| 23 | ARCH | log level policy (INFO/WARNING/ERROR) as a cross-cutting concern, lines 23-26 |
| 24 | ARCH | see 23 |
| 25 | ARCH | see 23 |
| 26 | RULE | `test_log_secrets.py::test_an_exception_logs_its_classes_and_stack_without_its_text` |
| 27 | RULE | `test_log_secrets.py::test_an_exception_logs_its_classes_and_stack_without_its_text` |
| 28 | RULE | `test_log_secrets.py::test_redact_drops_webhook_tokens_url_passwords_emails_and_secrets` |
| 29 | CODE | DEBUG contents |
| 30 | RULE | `test_config.py::test_log_level_defaults_to_info_and_reads_any_case` |
| 31 | RULE | `test_logs.py::test_configure_keeps_libraries_at_warning_and_alembic_at_info` |
| 32 | COMMENT | web server: access log off because the query holds the OAuth code |
| 33 | RULE | `test_auth.py::test_unhandled_exception_logs_the_request_without_its_query` |
| 34 | RULE | `test_log_secrets.py::test_a_failed_channel_scan_answers_a_fixed_message` |
| 35 | RULE | `test_logs.py::test_yt_dlp_warnings_stay_warnings_and_its_errors_drop_to_debug` |
| 36 | COMMENT | download child: own logging because spawn pickles args |
| 37 | RULE | `test_logs.py::test_the_progress_line_shows_at_most_once_a_minute` |
| 38 | TRAP | operator hint: no progress line and no download.merge for minutes = stalled |
| 39 | RULE | `test_logs.py::test_progress_reads_the_total_then_the_estimate_then_the_fragments` |
| 40 | RULE | `test_db_blocks.py::test_dispatch_waiting_names_the_paused_profile_holding_every_job` |
| 41 | CODE | log events (B rows in archive.md 112, 116, 123, 126) |
| 42 | CODE | log events (archive.md 80, 82) |
| 43 | CODE | log events (archive.md 131) |
| 44 | CODE | log events: the code |
| 45 | CODE | log event (archive.md 170) |
| 46 | CODE | log events: the code |
| 47 | CODE | log event (archive.md 11) |
| 48 | RULE | `test_db_sources.py::test_poll_done_counts_each_skip_reason` |
| 49 | RULE | `test_db_channels.py::test_api_channel_scan_keeps_the_cookie_free_tabs_when_a_profile_listing_fails` |
| 50 | CODE | log events: the code |
| 51 | RULE | `test_db_cookies.py::test_each_profile_account_is_read_once_per_file_content` |
| 52 | CODE | log events: the code |
| 53 | CODE | log events: the code |
| 57 | VAULT | section moves to homelab-workloads |
| 59 | VAULT | build: GHCR via Harbor pull-through |
| 60 | ADR | release: manual image workflow tags, builds and deploys chart+image as one release; semantic-release from tags |
| 61 | ADR | Helm chart lives in this repo; multi-source Application |
| 62 | RULE | `test_chart.py::test_only_the_yt_dlp_pods_mount_the_cookie_profiles` |
| 63 | RULE | `test_chart.py::test_only_the_web_reaches_the_scheduler_api` |
| 64 | RULE | `test_chart.py::test_web_mounts_the_archive_read_only_at_its_archive_root` |
| 65 | TRAP | savetube-db URL template: urlquery-escape base64 password (homelab-workloads) |
| 66 | DROP | docs/guides/testing.md holds test DB facts; prod DB setup -> VAULT |
| 67 | ADR | UI tailnet/LAN only, never Cloudflare Tunnel |
| 68 | VAULT | tank/youtube dataset settings |
| 69 | VAULT | why not tank/video |
| 70 | VAULT | tight snapshots |
| 71 | VAULT | virtiofs needs VM restart |
| 72 | VAULT | size per hour |

## Behavior rules with no test

Each needs a test named for the rule, or a deletion when the code no longer follows it (Next steps 1 in `docs/next/docs-reduction.md`).

- runtime.md:32: On SIGTERM uvicorn closes the server, waiting up to 5 s for a running request, then raises the signal again, s...
- access.md:12: A session ends `SAVETUBE_SESSION_MAX_AGE` seconds (7 days) after its login: only a login writes the session, s...
- access.md:14: Redirect URIs and the cookie's Secure flag come from `SAVETUBE_PUBLIC_URL`. Uvicorn runs with proxy headers of...
- access.md:16: Without a session the frontend shows a login wall in place of the app. Any 401 refetches `/api/me`, and its 40...
- live.md:6: Every minute, per watched channel, the scheduler reads three places: the RSS feed, the first page of the Live ...
- live.md:15: The `/live` page probe takes the general profile only.
- live.md:16: The `/live` page finds a stream with no waiting room. "The channel is not currently live" is the normal answer...
- live.md:33: The loop runs only inside a cluster, where `KUBERNETES_SERVICE_HOST` is set. The compose scheduler makes no re...
- live.md:35: A recording writes its progress to `job.progress` every 5 s, as an archive download does, through the same pum...
- archive.md:6: The scheduler lists a due source with yt-dlp's flat extraction: ids and titles, no request per video. Listing ...
- archive.md:14: After a poll that lists members-only entries, the membership checks of their channels run (access.md, Cookies ...
- archive.md:73: The words preview at onboarding reads the first scan, so a channel added through `POST /api/channels` starts w...
- archive.md:76: Live detection ignores `archiving`.
- archive.md:81: Resuming clears the flag. The next dispatch, within 10 s, queues waiting jobs, and an interrupted job resumes ...
- archive.md:83: A live recording ignores the pause and is never stopped by it.
- archive.md:93: A download already running when the window closes runs to the end.
- archive.md:95: The count holds successes, not starts, so an interrupted or resumed run takes nothing from the cap. A failed r...
- archive.md:116: A succeeded archive or replace job after the pause resets `block_count` to 0 and `blocked_until` to null, and ...
- archive.md:117: A live recording ignores blocks. A blocked recording fails like any other failure.
- archive.md:148: An interruption keeps the job's id, so the job keeps its place in the queue. The run that started becomes its ...
- archive.md:149: An interruption keeps `.incoming/<video id>/`. The video goes back to `pending`.
- archive.md:167: A pin without its directory is cleared, and the download starts with the channel's selector.
- archive.md:179: The channel's Downloads list shows `interrupted` rows among the finished jobs.
- archive.md:193: The command prints one line per video and a summary line, and continues past a failed video. It updates `video...
- storage.md:28: `video.duration` is the info dict's duration, else the stored file's as ffprobe measures it. A recording measu...
- storage.md:84: yt-dlp's `.tmp` fragments directory is deleted before the rename. The cookie copy lives in a private temporary...
- storage.md:105: A move applies the same check to `dir_path` (Stored paths) and to the video id below `ready/`. A staged video ...
- storage.md:107: Recordings do not use staging.
- storage.md:108: A replace job (live.md, Format watch) downloads its stream into `<staging>/incoming/<job id>/` and writes the ...
- storage.md:110: Switching staging on leaves the parts already in the archive's `.incoming/`. Their videos download again from ...
- storage.md:121: Files go first, then the row changes in one transaction under a row lock. A failed removal leaves the row stor...
- frontend.md:8 (UI): Sidebar: Home, Live, Videos, Downloads, Encode, Settings, then "Channels (N)". N counts the tracked channels. ...
- frontend.md:14 (UI): Live starts with "Recording now": each running record job with its channel, the title linked to the video page...
- frontend.md:15 (UI): "Scheduled" follows: the queued record jobs by `scheduled_at`, a stream found live first as "live now". Each s...
- frontend.md:17 (UI): Every time the UI shows is local, without seconds: `HH:mm` today, `MM/DD HH:mm` this year, `YYYY/MM/DD HH:mm` ...
- frontend.md:18 (UI): A job table's state cell adds `×N` when a job took more than one attempt.
- frontend.md:20 (UI): Every place that shows a profile, the profile select, the Memberships columns and the channel page membership ...
- frontend.md:22 (UI): Settings holds a "Re-encoding" line after the download limits, linking to the Encode page.
- frontend.md:23 (UI): Settings ends with "Memberships", every membership result across channels from `GET /api/channels`. A row is a...
- frontend.md:24 (UI): The site header holds the pause switch for every archive download (archive.md, Pausing downloads), on every pa...
- frontend.md:25 (UI): Beside the switch, a red badge shows each pause YouTube's refusals hold: "YouTube block until <time>" for ever...
- frontend.md:26 (UI): The sidebar user button opens a menu with only "Log out". The app has one account, so the menu repeats no name...
- frontend.md:27 (UI): Every create and edit form opens in a large modal in the middle of the screen, never a side sheet.
- frontend.md:28 (UI): Every video or live the UI shows carries a link to its YouTube watch page, and a channel shown with a job or a...
- frontend.md:32 (UI): A "Sources waiting" card sits at the top while at least one source has no channel. A source gets its channel o...
- frontend.md:41 (UI): Each line shows a kind badge, the title linked to its page, the channel, the detail, and the time. The title o...
- frontend.md:43 (UI): The card shows the first 10 items and "Show N more" for the rest. It refetches every 15 s and hides while noth...
- frontend.md:44 (UI): A recording line sits below it while a record job runs: the live count, the titles and an "Open Live" link to ...
- frontend.md:47 (UI): A "View all" button in the card header opens the Downloads page.
- frontend.md:48 (UI): The card refetches every 3 s while a download runs, and every 15 s otherwise.
- frontend.md:51 (UI): A row of the per-channel table opens the channel page. A row of the per-type table opens the Videos page filte...
- frontend.md:57 (UI): The queued and finished lists each show one page of 10 jobs, with the count of every matching job in the queue...
- frontend.md:58 (UI): Outside the title, every column of a job table has a fixed width, so the queued and finished tables line up. A...
- frontend.md:63 (UI): The page refetches every 3 s while a download runs, and every 15 s otherwise.
- frontend.md:71 (UI): A row shows the video linked to its page, the state, the source size and the result size, and the queued and f...
- frontend.md:79 (UI): The user picks what to archive: each tab, all or some playlists, and whether to record lives. With playlists c...
- frontend.md:80 (UI): The user adds include and exclude title words. The scanned titles show which ones the words keep and which the...
- frontend.md:88 (UI): A header row spans the page: avatar, name, handle linked to the channel on YouTube, the stats inline (stored, ...
- frontend.md:90 (UI): Videos, Live and Members show rows: thumbnail, title linked to the video page, upload date, duration, size. Sh...
- frontend.md:92 (UI): Downloads holds "What to archive", "Title words", "Download settings" with the membership list, and the job li...
- frontend.md:93 (UI): The sidebar, the channel page header and the scan step of the add-channel modal show the channel's avatar. The...
- frontend.md:94 (UI): "Title words" has a "Download every members-only video" checkbox for `members_all`, an "Ignore include words i...
- frontend.md:95 (UI): "Download settings" saves the date cutoff and quality with its Save button.
- frontend.md:96 (UI): "Download settings" shows each cookie profile's membership result for the channel and its check time, read-onl...
- frontend.md:97 (UI): In Downloads, "What to archive", "Title words" and "Download settings" fold under their title. Each starts fol...
- frontend.md:98 (UI): The Playlists area of "What to archive" always shows the `other_channels` checkbox. While the channel has a pl...
- frontend.md:99 (UI): While the channel has no playlist source, the checkbox holds the value for the first one and starts checked. "...
- frontend.md:100 (UI): Under both checkboxes, a line states that a video downloads once, sits under its uploader's channel folder, an...
- frontend.md:101 (UI): "Downloads" shows the running archive and replace jobs first: its title and the current stream's percent, down...
- frontend.md:102 (UI): The downloads refetch every 3 s while a download runs, and every 15 s otherwise. The worker writes progress ev...
- frontend.md:103 (UI): A download shows no progress while yt-dlp fetches the metadata, subtitles and chat replay, because the progres...
- frontend.md:135 (UI): The player gets one `<track kind="subtitles">` per stored subtitle language, so Chrome's captions menu lists e...
- frontend.md:138 (UI): A video that is not `complete` shows a note in the player's place that names why it does not play. A `failed` ...
- frontend.md:139 (UI): A `complete` or `staged` video's card has a Delete button. Its confirm dialog names the title and the size, an...
- frontend.md:140 (UI): Chrome plays the mkv as stored: H.264, VP9 and AV1 video with Opus audio, seeking included. Safari is not supp...
- frontend.md:157: `video.size_bytes` sums every file in the video's directory, so subtitles, thumbnails and the audio copy count...
- encode.md:12: The last format probe is the format watch's stored list, else the format list of the download's info dict. A v...
- encode.md:35: `still_exclude_words`, default `3D`. A title with one of them never counts as still: a 3D live often names `歌枠...
- encode.md:84: The video records that it was re-encoded, with the profile, so a later format probe or queueing never treats i...
- operations.md:11: `/metrics` exposes job counts by state and the last successful cookie check. Alert rules cover failed recorder...
- operations.md:22: A line about a job carries `job` and `video`. A line that starts or ends a job, or reports a live, also carrie...
