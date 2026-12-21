# Shared execution for local video

The offline plugin supports fresh, task-local execution on Linux. It is opt-in. The live plugin and the default offline configuration retain their existing behavior. Start from the integration checkout or unpack the **root** package. Keep the sibling `research` directory together with `video_observer_offline060`.

## Install

Use Node.js 24, Git, Python 3.12, FFmpeg and FFprobe 7.1.6 on PATH. The tested decoder is PyAV 14.2.0. From the repository root, prepare a private working directory outside the checkout.

```bash
umask 077
P=/absolute/new/private/folder
mkdir "$P"
python3.12 -m venv "$P/venv"
"$P/venv/bin/python" -m pip install -r research/visureach-system-evolution/shared-04/requirements.txt
git clone https://github.com/AporiFell/EvidenWeft.git "$P/ew"
git -C "$P/ew" checkout --detach 323df669bb806984e18c25b3a75756504d646491
git clone https://github.com/AporiFell/PrediLoom.git "$P/pl"
git -C "$P/pl" checkout --detach 9e212088c930bce2e02d24ef74dbc337ab0a0726
archive=$(npm pack --ignore-scripts --silent --pack-destination "$P")
tar -xzf "$P/$archive" -C "$P"
```

Keep the two external worktrees clean. PrediLoom is optional. Omit its checkout and the `prediLoom` field below to disable capability retrieval. Use a dedicated private cache, a writable private temporary directory and an authorized directory of immutable local inputs. No video-specific calibration file or prior task output is needed.

## Host configuration

Write `$P/config.json` using actual absolute paths. The same settings can be passed to the exported `apply(ctx, config)` in a trusted DSH host. The host can also supply an `authorize(realPath, executionId)` function under `sharedExecution` that returns true for the current grant. Stdio restricts inputs to operator-specified real directories.

```json
{
  "pythonPath": "/absolute/new/private/folder/venv/bin/python",
  "cacheDir": "/absolute/new/private/folder/cache",
  "guide": false,
  "sharedExecution": {
    "profile": "B",
    "evidenWeft": "/absolute/new/private/folder/ew",
    "prediLoom": "/absolute/new/private/folder/pl"
  }
}
```

```bash
mkdir "$P/tmp"
TMPDIR="$P/tmp" node "$P/package/video_observer_offline060/mcp_stdio.js" "$P/config.json" /absolute/authorized/media
```

- **B** is the default within shared execution. Use it for local queries or an unknown observation plan. Bounded analysis access becomes available after a full DACF pass in the same task. Native PNG requests can seek as soon as the clock is ready.
- **F** prepares the exact timeline and DACF at open. Choose it when a whole-video scan is already required.
- **G** additionally retains up to 96 MiB of compatible grayscale scan data.
- **D1** uses sequential analysis access. F and G report the actual profile after fallback.

Keep integration, purpose checks and claim verification enabled. Optional `timeoutMs` bounds each Python worker call and defaults to 540000. Keep `diagnostics` off unless collecting private local traces. Configure host-level resource limits for concurrent users.

## Stream selection and initialization in Shared-05

Use the absolute input stream number returned by `video_open` and `frame_addresses`, including for an AKS-L request. A leading audio track can put the main video at index 1. The worker excludes cover art, timed thumbnails and flagged still images. It accepts a single moving track or one unambiguous default among several. Inputs with no usable video, competing defaults, unsupported rotation or an invalid timeline fail closed. Remux ambiguous sources with a single intended moving stream before opening them.

B and D1 validate the source and build the exact timeline on open. Original delivery and independent verification need no visual analysis session. The first analysis call loads and checks the external runtime, and the first relation request builds its comparison plan. An open alone therefore does not test the analysis installation. Test an actual `observe` as part of deployment. F and G still prepare the complete scan on open and report any fallback. Use the same evidence and purpose checks in all profiles.

## Exact native PNG access

Shared B, F and G can serve uncached originals using the task's stream, integer PTS, time base and keyframe index. No calibration or full visual scan is required. This covers single, batched and resampled originals. Set the top-level host option `seekSource` to `false` to keep sequential reads. D1, including a fallback to D1, stays sequential.

For supported AVC/HEVC in MP4 with even-sized 8-bit YUV420 frames, the worker first checks a bounded decode starting on an IDR picture. It verifies frame ordinals, PTS, key flags and source dimensions. A separate FFmpeg read selects exact ticks and branches the same frame into a native PNG and a raw SHA-256. Its source planes must match the bounded decoder. The tested PyAV version is 14.2.0. Native reads also accept 19.0.2. Analysis retains its existing version requirement.

The planner admits up to eight windows, 300 frames of preroll, a 384-frame span per window and 1,536 planned frames per batch. The encoder pass allows bounded decoder drain. The speculative deadline is eight seconds. Early requests ending before ordinal 300 use the ordinary decoder. Missing dependencies, unsupported layouts, over-budget plans or a failed pixel check discard the entire speculative batch and retry sequentially. Source changes, cancellation and withdrawn access invalidate the task. With host diagnostics enabled, the `native_seek` event separates decoder and encoder counts and records rejections.

`claim_verify` always decodes independently from the beginning by frame ordinal. Its time can still grow with the distance to the cited frame. It does not accept cached images or seek receipts as verification.

## Use

Send one JSON-RPC message per line. Substitute the authorized input path.

```jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"video_open","arguments":{"path":"/absolute/authorized/media/video.mp4"}}}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"observation_goal","arguments":{"goal":"Inspect the opening movement and verify the originals."}}}
{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"frame_addresses","arguments":{"ordinals":[0,1]}}}
```

For an input with at least two frames, read the two integer PTS values from the text result. Call `observe` with `operation` set to `R0` and those values as `lo` and `hi`. Use the exact `first` and `last` from open for `dacf`, `full` and `gap`. Other independent operations are `R1`, `R3`, `R4`, `E`, `spatial` and `amr`. Only AMR accepts a native ROI. Page using `next_offset` with the same request. The digest covers the worker's full native result before slicing or JSON number reformatting. A native full catalogue contains the authorized input path. Keep output private.

Call `delivery_request` with `pts` and a nonempty `reason` to inspect originals. Pass the returned `evidence_ids` to `claim_verify` for independent source decoding. Verification checks integrity. Semantic support still requires independent review. `retrieve` is advisory and `locate` has no admitted semantic scorer. Neither tool supplies evidence.

Finish with `video_close`. Opening another file or starting another goal creates a fresh task. A failed worker, a source change or cancellation requires reopening. Temporary decoder state is discarded. Protect and manage durable evidence journals and attachments according to host retention policy.
