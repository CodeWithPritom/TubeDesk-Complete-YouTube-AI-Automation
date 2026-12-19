# 🎬 Channel Intro Directory

Place your channel intro video file here (e.g., `intro.mp4`).

### Recommended Intro Video Specs:
- **Format**: MP4 (H.264 / AAC)
- **Resolution**: 1920x1080 (1080p) or 1280x720 (720p)
- **Frame Rate**: 30 FPS or 60 FPS
- **Length**: 4 to 8 seconds

The YouTube Automation Studio will automatically detect `intro.mp4` in this folder.
When **🎬 Auto-Attach Intro** is checked, it will:
1. Scan the first 300 seconds of the transcription for trigger phrases:
   - `চলুন শুরু করা যাক`
   - `ভিডিও শুরু করা যাক`
   - `আজকের টপিক`
   - `শুরু করি`
2. If found, split the main video right after the phrase and insert this intro with NVIDIA RTX NVENC GPU hardware acceleration.
3. If not found, prepend this intro at the very beginning (00:00).
