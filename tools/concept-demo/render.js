// Renders scene.html to MP4 frame by frame (deterministic timing).
// Usage: node render.js out.mp4 [fps]   |   node render.js --stills dir t1 t2 ...
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');

(async () => {
  const args = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  page.on('console', m => console.log('[page]', m.text()));
  page.on('pageerror', e => console.error('[pageerror]', e.message));
  await page.goto('file://' + path.join(__dirname, 'scene.html'));
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(() => Promise.all([
    document.fonts.load('bold 16px "JetBrains Mono"'), document.fonts.load('16px "JetBrains Mono"'),
    document.fonts.load('16px Inter'), document.fonts.load('600 16px Inter'), document.fonts.load('bold 16px Inter')]));
  const grab = async T => {
    const url = await page.evaluate(T => { window.renderFrame(T); return document.getElementById('c').toDataURL('image/png'); }, T);
    return Buffer.from(url.split(',')[1], 'base64');
  };
  if (args[0] === '--stills') {
    const dir = args[1]; fs.mkdirSync(dir, { recursive: true });
    for (const t of args.slice(2)) fs.writeFileSync(path.join(dir, `t${t}.png`), await grab(parseFloat(t)));
  } else {
    const out = args[0], fps = parseInt(args[1] || '30');
    const dur = await page.evaluate(() => window.DURATION);
    const ff = spawn('ffmpeg', ['-y', '-f', 'image2pipe', '-framerate', String(fps), '-i', '-',
      '-c:v', 'libx264', '-preset', 'slow', '-crf', '20', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out],
      { stdio: ['pipe', 'inherit', 'inherit'] });
    const n = Math.round(dur * fps);
    for (let i = 0; i < n; i++) {
      const buf = await grab(i / fps);
      if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
      if (i % 150 === 0) console.log(`frame ${i}/${n}`);
    }
    ff.stdin.end();
    await new Promise(r => ff.on('close', r));
  }
  await browser.close();
})();
