# Media Credits and Asset Provenance

## Rights & Licensing
All media assets included in Hush v2 are optimized for web delivery, stripped of audio, transcoded to high-efficiency formats (H.264 MP4, VP9 WebM, WebP posters), and hosted locally within the repository (each asset under 3 MB).

The browser is offered the WebM first and falls back to the MP4 only if it cannot play WebM (see `src/v2/ui/VideoBg.tsx`).

## Sources

### Hero Video
- **Source URL**: `https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260405_170732_8a9ccda6-5cff-4628-b164-059c500a2b41.mp4`
- **Output MP4**: `public/v2/media/hero.mp4` (1080p, 24fps, H.264 High, ~2.4 MB). Re-encoded on 2026-12-11 from the 16 MB full-quality version that was in the repository (`ffmpeg -c:v libx264 -preset slow -crf 24 -maxrate 3M -bufsize 6M -an -movflags +faststart`, scaled to 1920x1080). A side-by-side crop of one frame showed no visible difference. The 16 MB file is still in the git history.
- **Output WebM**: `public/v2/media/hero.webm` (1080p, 24fps, VP9, ~1.2 MB). This is the file most browsers play, because it is listed first. It was re-encoded on 2026-12-14 from the 16 MB original (`ffmpeg -c:v libvpx-vp9 -b:v 0 -crf 30 -row-mt 1 -deadline good -cpu-used 2 -an`) after an independent check found the previous 0.9 MB file visibly blotchy in the dark sky. On the same 2 s frame the new file is 40.4 dB PSNR against the original, the old one 32.4 dB. Judge it by eye on your own screen as well.
- **Poster Frame**: `public/v2/media/hero-poster.webp`
- **Audio**: None (silent background loop)

### Bento Video
- **Source URL**: `https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260406_133058_0504132a-0cf3-4450-a370-8ea3b05c95d4.mp4`
- **Output MP4**: `public/v2/media/bento.mp4` (720p, 24fps, H.264, ~0.51 MB)
- **Output WebM**: `public/v2/media/bento.webm` (720p, 24fps, VP9, ~0.58 MB)
- **Poster Frame**: `public/v2/media/bento-poster.webp`
- **Audio**: None (silent background loop)
