<div align="center">
  <img src="assets/shengying.png" alt="Shengying" width="84">
  <h1>Shengying · English to Chinese Video Dubbing</h1>
  <p><b>Hear a Mandarin version of your video before you export it.</b></p>
  <p><a href="README.md">简体中文</a> · English</p>
</div>

Shengying is a Windows desktop app for dubbing English lectures, tutorials and talks into Mandarin. Try a 20-second selection, compare the two voices at the same point in the video, then process the full recording. The app uses a short reference from the speaker to guide the voice and fits the Mandarin lines to the original pauses.

![Import an English talk, select a clip, generate Mandarin speech and export the result with bilingual subtitles](docs/workflow.gif)

<sub>The silent walkthrough shows the desktop app with a locally generated lesson on waves. Processing progress is simulated and sped up.</sub>

## Quick start

You need **Windows 10 or 11, 64-bit Python 3.11 and an NVIDIA GPU with CUDA and BF16 support** for video dubbing. The installer uses the CUDA 12.8 build of PyTorch. Bring an OpenAI-compatible translation endpoint, API key and model ID.

Run these commands in PowerShell. The first install creates two Python environments and downloads several gigabytes of model files.

```powershell
git clone https://github.com/qzqzqzqzqzq/english-to-chinese-video-dubbing.git
cd english-to-chinese-video-dubbing
py -3.11 -X utf8 install.py
.\视频配音工作台.cmd
```

The desktop interface is in Chinese. These are the controls you need for your first clip.

1. **Settings → Translation (设置 → 翻译服务).** Enter the base URL and API key. Choose **获取模型** to fetch the model list or type a model ID. Select Responses or Chat Completions, set the reasoning effort your provider supports, then save.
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

Select Chinese or bilingual captions in the main window. Open **Export → Composed video → Caption layout (导出 → 合成视频 → 字幕布局)**. Scrub through the cues or click **预览长句** to check how a long line wraps.

- **Overlay (画面内)** lets you drag the captions and fine-tune their position with the arrow keys. **水平居中** centers them horizontally at the current height.
- **Bottom margin (底部留空)** shrinks the picture proportionally and keeps it centered at the top. Captions sit in a black band that takes up 8%–32% of the frame height. Black side margins preserve the full picture.

Apply the layout to the full video or selected clip. Every cue shares the same position. After a successful export, the app remembers the layout for that video, range and caption settings. You can change it without regenerating speech. Text already embedded in the source remains visible.

### Try the sample

Generate the lesson shown above using an installed Windows English (United States) speech voice. Creating the example requires no translation account.

```powershell
.\.dub\venv\Scripts\python.exe -X utf8 make_sample.py
.\视频配音工作台.cmd ".dub\demo\Wave interference.mp4"
```

## Working with long recordings

- **Resume a job.** The app saves recognition results, translations and synthesized lines under `视频输出/`. Keep the source file, path, selection and model settings unchanged to reuse them after stopping.
- **Adjust translation batches.** The default limit is 10,000 source characters per request. The app prefers sentence boundaries and displays a retry countdown during temporary outages.
- **Automatic speech batching.** The worker groups lines by estimated speaking time and adjusts concurrency using free GPU memory, temperature and observed speed. The progress area shows the batch size. The worker splits failed batches and pauses to cool down when needed. The final track follows the original timeline.
- **Fix a line.** Edit its `zh` field in the project's `OpenAI_*/讲稿.json`, save and generate again. Unchanged lines can reuse cached speech. Check `建议复核.txt` for lines that needed substantial changes in speed.

## Where your data goes

| Stage | Processing |
| --- | --- |
| Transcription | faster-whisper runs locally on the CPU and returns word timestamps |
| Translation | Your provider receives source text, segment IDs, durations and nearby text for context. The video and audio stay on the computer |
| Voice synthesis | Qwen3-TTS 0.6B Base runs on the local GPU using a short speaker reference |
| Timing and export | FFmpeg runs locally to change speech tempo, insert pauses, burn captions and encode video |

Each job uses a single reference voice, so single-speaker recordings work best. Use media and voices you have permission to use. Windows DPAPI encrypts the saved API key for the current Windows account. Your provider may charge for test translations and normal jobs.

## Installation options and audio tools

- `py -3.11 -X utf8 install.py --check` verifies the installed environments and model files offline.
- `--studio-only` skips the GPU environment and Qwen weights. Use it for the UI, transcription and draft workflows. Video voice synthesis requires a full install.
- `--kokoro` adds the offline Kokoro voices for the audio-only tools. Combine it with `--studio-only` for an audio-only installation.
- Drop audio files onto **拖入音频-只生成讲稿.cmd** for a draft, **拖入音频-本地配音.cmd** for local Kokoro speech or **拖入音频-在线男声.cmd** for an online voice. The online voice option sends Mandarin text to Microsoft's speech service.

## Development and tests

The speech worker uses CUDA Graphs for the 15 predictor steps in each audio frame. For each new batch shape it checks the generated codes against the original predictor using the same inputs and random state. Capture failures trigger direct decoding. A mismatch switches back to the original predictor. Waveform decoding uses smaller groups of complete sentences to bound memory use.

To troubleshoot, set `SHENGYING_VOICE_ENGINE` to `graph`, `direct` or `stock` and optionally set `SHENGYING_BATCH_SIZE` to a ceiling from 1 to 16 before launching the studio. Run `.\.dub\lab\env\Scripts\python.exe -X utf8 test_voice_cuda.py` to check generated codes, RNG state and fallback behavior locally.

The PySide6 studio and the speech synthesizer run in separate environments to isolate their dependencies. After installing the studio and a Windows English (United States) speech voice, run the checks below. They generate a local sample and use a mock translation server and synthetic test audio for export. No API key is needed.

```powershell
$python = ".\.dub\venv\Scripts\python.exe"
foreach ($test in Get-ChildItem -Filter "test_*.py") {
    & $python -X utf8 $test.FullName
    if ($LASTEXITCODE -ne 0) { throw $test.Name }
}
```
