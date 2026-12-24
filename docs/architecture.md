# Shengying architecture

Start the Windows source checkout with `launch.cmd`. The launcher resolves the checkout from its own location and runs `python -m shengying` with `src` on the import path. The dispatcher imports only the selected command.

## Package boundaries

| Package under `src/shengying` | Owns |
| --- | --- |
| `domain` | Job inputs, event schema, timeline math, layout geometry and asset names. Uses the standard library. |
| `application` | Generation, export, transcription and translation workflows, retries, synthesis and remote completion. |
| `infrastructure` | Windows credential protection, provider requests, project files, media tools, model adapters, SSH and GitHub. |
| `presentation` | Qt windows and dialogs, playback controller, project and task view models, animations and the audio utility. |
| `workers` | The speech process, scheduling, CUDA predictor and Linux worker. The remote bundle runs independently of the desktop package. |
| `resources/locales` | Chinese and English labels for common desktop controls. Chinese is the default. Some notifications and the audio utility remain in Chinese. |

Application code can call concrete adapters or use the callable interfaces in `application/ports.py`. Infrastructure has no dependencies on application or presentation code. UI code observes the task process through Qt signals. `tests/unit/test_architecture.py` checks these import boundaries and the files shipped to Linux.

## Job lifecycle

1. The workbench constructs a `Selection` and either a `Generate` or an `Export` request. `TaskViewModel` starts a fresh Python process with `--job` and one JSON argument. Credentials stay out of the job arguments.
2. The child sends one JSON event per line on stdout. Progress, translation retries, remote state, temporary files, destinations, results and errors have separate topics. Diagnostics go to stderr. The desktop buffers incomplete lines and validates the final assets on exit.
3. Generation extracts PCM, reuses or creates a transcript and collects unique lines. The local or SSH adapter supplies speech clips. Alignment writes the voice track and subtitles. The optional FunHPC release requires explicit authorization for the current job and verified output.
4. Export reads prepared assets. MP4 encoding loads the video encoder on demand. Standalone WAV and SRT export only copies the selected files. Temporary files are staged beside their targets. Name collisions receive a shared numeric suffix.
5. The audio utility uses `--audio-ui` and `--audio`. Audio and video share transcript checkpoints, translation batching, progress events and alignment.

## Storage

```text
projects/
  video/<source-id>/
    cache/
      audio.pcm
      voice-<reference-id>/
        reference.wav
        job.json
    profile-<profile-id>/
      transcript.json
      dubbed.wav
      zh.srt
      bilingual.srt
      review.txt
  audio/<source-id>/
    cache/
    profile-<profile-id>/
      transcript.json
      draft-review.txt
      local/ or online/
exports/
.dub/logs/
```

Source identity includes the absolute path, size, modification time and selected interval. Translation identity uses the service endpoint, model, effort, API format and prompt. The API key and batch size do not change it. Editing `zh` in a transcript invalidates older outputs. Identical lines can reuse their audio clips. No loader or migration is provided for the pre-refactor project layout.

## Development

The Windows workflow runs Ruff, Pyright and tests that need no downloaded models. The full local suite also exercises video rendering and playback, Whisper, a loopback translation service and simulated speech output. Run the CUDA parity test separately in the speech environment. See [development commands](../README.en.md#development-and-tests).

Keep worker-only dependencies in `requirements-voice.txt` and desktop dependencies in `requirements.txt`. If a worker gains another local import, include the file in `infrastructure/compute/ssh.py` and test the resulting remote bundle. For a translation API, add a provider under `infrastructure/translation`, register the format and request adapter, then exercise its request and response handling in `tests/integration/test_translation.py`.
