# Concept demo renderer

Renders `media/aurelia-concept-demo.mp4`, a **concept mockup** of planned Aurelia HUD behaviour. It is a scripted canvas animation, not a recording of working software.

- `scene.html` draws each frame with `window.renderFrame(t)` (deterministic, time in seconds).
- `render.js` steps through the timeline in headless Chromium (Playwright) and pipes frames to ffmpeg.

```bash
npm i playwright            # plus a Chromium build: npx playwright install chromium
node render.js ../../media/aurelia-concept-demo.mp4 30
# README preview GIF
ffmpeg -i ../../media/aurelia-concept-demo.mp4 -vf "fps=10,scale=720:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" ../../media/aurelia-concept-demo.gif
# Stills for checking: node render.js --stills /tmp/stills 3 10 30
```

Fonts: JetBrains Mono and Inter (falls back to DejaVu).
