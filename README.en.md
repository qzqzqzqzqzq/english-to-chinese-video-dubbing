<div align="center">
  <img src="assets/shengying.png" alt="Shengying" width="84">
  <h1>Shengying · English to Chinese Video Dubbing</h1>
  <p><b>Hear a Mandarin version of your video before you export it.</b></p>
  <p><a href="README.md">简体中文</a> · English</p>
</div>

Shengying is a Windows desktop app for dubbing English lectures, tutorials and talks into Mandarin. Try a 20-second selection, compare the two voices at the same point in the video, then process the full recording. The app uses a short reference from the speaker to guide the voice and fits the Mandarin lines to the original pauses.

![Import an English talk, select a clip, generate Mandarin speech and export the result with bilingual subtitles](docs/workflow.gif)

<sub>The silent walkthrough shows the desktop app with a locally generated lesson on waves. Processing progress is simulated and sped up.</sub>

This version reads projects from `projects/` and defaults to `exports/`. It does not import older projects or caches. Keep your previous media and exports.

## Quick start

You need **Windows 10 or 11 and 64-bit Python 3.11**. Speech synthesis can use a local or remote NVIDIA GPU with BF16 support. The installer uses the CUDA 12.8 build of PyTorch. Both compute modes use your configured OpenAI, Anthropic or Google Gemini endpoint for translation.

Run these commands in PowerShell. The first install creates two Python environments and downloads several gigabytes of model files.

```powershell
git clone https://github.com/qzqzqzqzqzq/english-to-chinese-video-dubbing.git
cd english-to-chinese-video-dubbing
py -3.11 -X utf8 scripts/install.py
.\launch.cmd
```

The desktop interface is in Chinese. These are the controls you need for your first clip.

1. **Settings → Translation (设置 → 翻译服务).** Select OpenAI (Responses or Chat Completions), Anthropic (Messages) or Google Gemini (generateContent). Enter the base URL and API key. Choose **获取模型** to fetch the model list or type a model ID. Set the reasoning effort, test and save. Each provider has its own saved configuration.
2. **Import (导入视频).** Choose **所选片段** for a selection or **完整视频** for the whole video. Drag the handles on the waveform to adjust the initial 20-second range. Choose Chinese, bilingual or no on-screen captions and place them at the top or bottom.
3. **Generate (生成配音).** Press `Ctrl+Tab` to compare the source and dub at the same timecode. The app saves the audio and subtitles before export. You can close the app and reopen the same project later.
4. **Export (导出).** Select any combination of files. The MP4 uses the caption settings from the main window. The separate SRT has its own language selector.

| File | What you get |
| --- | --- |
| MP4 | Original picture, Mandarin audio and optional burned-in captions. The dub replaces the entire original audio track, including music |
| WAV | A standalone 24 kHz Mandarin voice track for editing or mixing |
| SRT | Chinese or bilingual Chinese–English subtitles timed to the generated speech |

Clear **合成视频** to skip video encoding when exporting only audio or subtitles. Standalone SRT files contain only text and timing.

### When captions cover the picture

Open **Export → Composed video → Edit layout (导出 → 合成视频 → 编辑布局)**. Click or drag the green timeline to preview a time in the source. Click **预览长句** to check how a long line wraps, then **返回原位** to return.

- **Overlay (画面内)** lets you drag the captions and fine-tune their position with the arrow keys. **水平居中** centers them horizontally at the current height.
- **Custom (自定义)** lets you select and move the video and captions independently. Drag a corner or use the purple slider to resize. The canvas crops overflow and fills empty areas with black. Press Ctrl+Z to undo. You can also frame the video with captions off.

Apply the layout to the full video or selected clip. Every cue shares the same position. After a successful export, the app remembers the layout for that video, range and caption settings. You can change it without regenerating speech. Text already embedded in the source remains visible.

### Try the sample

Generate the lesson shown above using an installed Windows English (United States) speech voice. Creating the example requires no translation account.

```powershell
.\scripts\sample.cmd
.\launch.cmd ".dub\demo\Wave interference.mp4"
```

## Using FunHPC or an SSH server

1. For remote synthesis only, run `py -3.11 -X utf8 scripts/install.py --studio-only` on Windows. Existing installs can use the same command to add the SSH dependency.
2. Choose a Linux GPU instance with SSH command access, SFTP, Python 3 and an NVIDIA driver. Python 3.11 or 3.12 with venv is preferred. On FunHPC images with `/data/miniconda/envs/torch`, the installer reuses compatible CUDA builds of PyTorch and torchaudio and installs the other dependencies in a separate environment. It tries the Tsinghua PyPI mirror and ModelScope first and verifies each model file against a pinned SHA-256 digest. Generic deployments use PyPI, PyTorch downloads and Hugging Face, with uv as a fallback for missing Python environments.
   On first deployment, if the home volume has less than 16 GB free, the installer looks for a writable data volume with more space and links the installation directory at `~/.shengying/storage`. If the selected volume still has less than 16 GB free, select **继续部署** to proceed anyway.
3. Go to **Settings → Compute (设置 → 算力)**. Select **趣算云** or **通用 SSH**. Paste a command such as `ssh -p 2222 root@gpu.example.com` and enter the SSH password or choose a private key. Click **连接并部署**, check the host fingerprint and save after the test audio downloads successfully.
4. Select **远程配音**. The server caches Mandarin lines, timing, a short voice reference, generated clips and logs in `~/.shengying`. Choose a trusted instance. Windows encrypts the connection profile for the current user.
5. Once **管理远程任务** appears, you can disconnect and leave synthesis running via tmux or a detached process. Keep the instance running. The app reconnects after network outages. After exiting, reopen the same video and range with the same translation settings and select **继续远程配音**. Stopping the worker keeps completed clips and leaves the instance running.

**FunHPC automatic shutdown** is off by default and applies to one run. Enter the instance UUID and FunHPC account or token. Keep the app open until it checks the local results, instance identity, job and snapshot before requesting release of the whole instance. Other programs on that instance will stop. Snapshot storage can incur fees. Check billing in the console if you exit, cancel or see an authorization error. Generic SSH never powers off the machine.

## Working with long recordings

- **Resume a job.** The app saves recognition results, translations and synthesized lines under `projects/video/`. Keep the source file, path, selection and model settings unchanged to reuse them after stopping.
- **Adjust translation batches.** The default limit is 10,000 source characters per request. The app prefers sentence boundaries and displays a retry countdown during temporary outages.
- **Automatic speech batching.** The worker groups lines by estimated speaking time and adjusts concurrency using free GPU memory, temperature and observed speed. The progress area shows the batch size. The worker splits failed batches and pauses to cool down when needed. The final track follows the original timeline.
- **Fix a line.** Edit its `zh` field in the project's `profile-*/transcript.json`, save and generate again. Unchanged lines can reuse cached speech. Check `review.txt` for lines that needed substantial changes in speed.

## Where your data goes

| Stage | Processing |
| --- | --- |
| Transcription | faster-whisper runs locally on the CPU and returns word timestamps |
| Translation | Your provider receives source text, segment IDs, durations and nearby text for context. The video and audio stay on the computer |
| Voice synthesis | Qwen3-TTS 0.6B Base runs locally or on the selected remote GPU. Remote jobs send a short speaker reference, pending Mandarin lines and durations. The original video and translation key stay on the PC |
| Timing and export | FFmpeg runs locally to change speech tempo, insert pauses, burn captions and encode video |

Each job uses a single reference voice, so single-speaker recordings work best. Use media and voices you have permission to use. Windows DPAPI encrypts the saved API key for the current Windows account. Your provider may charge for test translations and normal jobs.

## Installation options and audio tools

- `py -3.11 -X utf8 scripts/install.py --check` verifies the installed environments and model files offline.
- `--studio-only` skips the local GPU environment and Qwen weights. Use it for remote synthesis, transcription and draft workflows.
- `--kokoro` adds the offline Kokoro voices for the audio-only tools. Combine it with `--studio-only` for an audio-only installation.
- Drop audio files onto **scripts/audio-draft.cmd** for a draft, **scripts/audio-local.cmd** for local Kokoro speech or **scripts/audio-online.cmd** for an online voice. The online voice option sends Mandarin text to Microsoft's speech service.

## Updates and project support

Go to **Settings → About (设置 → 关于)** to see the installed version, check for updates or disable automatic checks. The app checks public GitHub Releases at most once a day automatically, without signing in. A new version appears in the header when the studio is idle. Review the notes, skip that release or confirm the update.

Official Git clones on a clean `main` branch can fast-forward to the release tag and restart. Use the release page for ZIP installations, conflicting files, local edits, divergent branches or dependency changes.

After three successful MP4 exports, the studio may invite you to star the project once. It skips the invitation if GitHub CLI confirms you already starred it. Only the explicit Star button submits a star through the signed-in GitHub CLI account. You can also open the project page from About.

## Development and tests

To publish, commit a three-part number in `VERSION`, then create a matching stable GitHub Release on that commit and mark it latest. For example, use tag `v0.1.1` for version `0.1.1`. Branch pushes, tags alone and prereleases do not trigger update notices.

The speech worker uses CUDA Graphs for the 15 predictor steps in each audio frame. For each new batch shape it checks the generated codes against the original predictor using the same inputs and random state. Capture failures trigger direct decoding. A mismatch switches back to the original predictor. Waveform decoding uses smaller groups of complete sentences to bound memory use.

To troubleshoot, set `SHENGYING_VOICE_ENGINE` to `graph`, `direct` or `stock` and optionally set `SHENGYING_BATCH_SIZE` to a ceiling from 1 to 16 before launching the studio.

The PySide6 studio and the speech synthesizer run in separate environments to isolate their dependencies. After installing the studio and a Windows English (United States) speech voice, run the checks below. They generate a local sample and use a mock translation server and synthetic test audio for export. No API key is needed.

```powershell
$python = ".\.dub\venv\Scripts\python.exe"
py -3.11 -m pip --python $python install -r requirements-dev.txt
& $python -m ruff check src tests scripts
& $python -m ruff format --check src tests scripts
& $python -m pyright --pythonpath $python
& $python -X utf8 -m pytest -q
```

Use the speech environment to check CUDA predictor parity and fallback behavior.

```powershell
$env:PYTHONPATH = "$PWD\src"
.\.dub\lab\env\Scripts\python.exe -X utf8 tests/integration/test_voice_cuda.py
```

See the [architecture guide](docs/architecture.md) for package boundaries, job events and project storage.
