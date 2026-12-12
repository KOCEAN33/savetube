# media-encoder job files

savetube re-encodes stored H.264 and VP9 videos to AV1 through media-encoder (`KOCEAN33/media-encoder`, `/Users/kocean/codes/kocean33/media-encoder`), a private program on the owner's Windows PC with an RTX 5080 that serves other sources too. This file is the contract between the two. savetube owns it: media-encoder builds against it, links it, and keeps no copy. A breaking change to a folder, a file name, or a field needs the owner's approval first. Adding an optional field needs none.

## Share

- The encoder reaches `tank/youtube` as one Samba share, `\\192.168.69.31\youtube`, with the login `encoder`. The share is read-only except `.encode/`, where files land owned by uid 1000 like the rest of the archive. proxmox-talos-lab ADR encoder-share sets this up.
- savetube sees the same folder as `/archive/.encode`. Every walk of the archive tree skips `.encode`, as it skips `.incoming` and `.originals`.
- Samba's trash for the share is `.encode/.recycle`, which holds files the encoder deleted for 30 days.

## Job files

Each job is a file that moves between folders under `.encode/`. A move is a rename on one share, so a job is in exactly one folder.

| Folder | Written by | Holds |
| --- | --- | --- |
| `queue/<job id>.json` | savetube | `{job_id, video_id, source, profile, options, created_at}`. `source` is the path of the stored file relative to the share root, which is the archive root, with `/` separators. `options` (Options) is resolved for this video, and `profile` is the name it derives. A job file without `options` carries a named profile |
| `claimed/<job id>.json` | encoder, by renaming the queue file | the job the encoder works on. A paused or restarted encoder resumes its claimed jobs first |
| `work/<job id>.mkv` | encoder | the finished output while it is copied in. The encoder encodes on its local disk and copies only the complete file here. savetube never reads `work/` |
| `done/<job id>.mkv` and `done/<job id>.json` | encoder | the result, moved from `work/` when complete, then the job file with `{profile, encoder, ffmpeg_version, sha256, size, duration, finished_at}` added. A job that measured motion also adds `motion`, the score, and `fps`, the output frame rate as ffprobe reports it, to 3 decimals. The `.json` is written last, so its presence means the `.mkv` is complete |
| `failed/<job id>.json` | encoder, or savetube for a result it rejects | the job file with `{reason, log_tail, failed_at}` added. The video is not queued again until a user requeues it |

- A writer creates a job file under a temporary name in the same folder, then renames it. Only a name ending in `.json` is a job file.
- savetube checks each result in `done/` against its job file and the stored source before it swaps the result in. A result that fails moves to `failed/` with the reason, the `.mkv` first.

## Output

Every encode gives AV1 10-bit (`av1_nvenc`, hierarchical B-frames) at the source's resolution, with every audio stream copied, in Matroska. The options set the rest.

## Options

The job file's `options` is `{tune, cq, fps_cap, motion_threshold}`. The encoder composes its ffmpeg arguments from them, so savetube's settings change an encode without an encoder release. An option outside its range fails the job.

| Option | Meaning |
| --- | --- |
| `tune` | `hq` or `uhq`, passed as `-tune` |
| `cq` | an integer from 1 to 63, passed as `-cq` |
| `fps_cap` | a number above 0: the output runs at the source's frame rate or this cap, whichever is lower. Null keeps the source's frame rate |
| `motion_threshold` | optional, a number above 0. With it, the encoder measures the motion score of a source above `fps_cap`: a score at or above the threshold keeps the source's frame rate, and a lower one applies `fps_cap`. Absent or null measures nothing and applies `fps_cap` |

An encoder that predates `motion_threshold` ignores it and applies the cap, so savetube rejects its result whenever the motion would have kept the source's rate. Release media-encoder before a savetube change that starts sending a new option.

## Motion score

- Three 60 s windows start at 25%, 50% and 75% of the source's duration. A window past the end is cut short by the file's end.
- A window's mean is the mean of every `lavfi.signalstats.YAVG` value that this command prints, with software decode: the mean absolute luma difference between consecutive frames.

```
ffmpeg -nostdin -v fatal -ss <start> -t 60 -i <src> -map 0:V:0 \
  -vf "scale=320:180,format=gray,tblend=all_mode=difference,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-" \
  -f null -
```

- The score is the median of the three window means, rounded to 3 decimals.
- savetube's `scripts/motion-mad.sh FILE...` computes the same score for any file.

## Profile names

- The job file's `profile` is the name the options derive: `av1-{tune}-cq{cq}-{fps}`, where `{fps}` is `srcfps` for a null cap, else the cap without a trailing `.0` followed by `fps`: `av1-hq-cq46-30fps`, `av1-uhq-cq40-srcfps`.
- With `motion_threshold`, the name gains `-motion{threshold}` after the fps part, the threshold formatted like the cap: `av1-hq-cq46-30fps-motion1`.
- savetube uses the name as the re-encoded stream's `format_id`, in its job list, and to check the done file's `profile`.

## Named profiles

A job file queued before `options` existed carries only a named profile. The encoder falls back to that profile's arguments, and savetube checks the result against its output. Nothing queues under these names any more.

| Profile | Output |
| --- | --- |
| `vtuber-av1-hq-cq46` | `tune` `hq`, `cq` 46, `fps_cap` 30 |
| `vtuber-av1-uhq-cq46` | `tune` `uhq`, `cq` 46, `fps_cap` 30 |
| `vtuber-av1-hq-cq46-srcfps` | `tune` `hq`, `cq` 46, the source's frame rate |
| `vtuber-av1-uhq-cq46-srcfps` | `tune` `uhq`, `cq` 46, the source's frame rate |
| `vtuber-av1-cq46` | the retired name of `vtuber-av1-uhq-cq46` |
