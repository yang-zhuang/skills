/* 微信公众号文章内嵌视频抓取：捕获 mpvideo 签名直链、下载、替换 HTML 里的 iframe。
 *
 * 用法:
 *     node video_grab.js <文章文件夹>
 *
 * 示例:
 *     node video_grab.js "D:\Code\wechat-article-crawler\output\港科大团队开源「第四大学」"
 *
 * 前置:
 *     1) 先跑过 wechat_fetch.py（文件夹里有 source_url.txt 和 HTML）
 *     2) 项目目录下 npm install playwright-core（详见 README.md）
 *     3) 本机装有 Chrome
 *
 * 原理（踩坑结论，勿删）:
 *     - 文章页里没有视频直链，纯 requests 调 get_video_info 接口会 "no session"。
 *     - 必须用真浏览器打开文章页，播放器 JS 自己向 mpvideo.qpic.cn 请求签名直链，
 *       从 network response 里截获；签名 URL 有时效，捕获后要立刻下。
 *     - 直链 URL 里内嵌 vid=wxv_...，文件命名必须用它（捕获顺序 != DOM 顺序）。
 *     - Python requests 直接下载签名 URL 会随机 403，必须在浏览器
 *       context.request 里下载（同源 cookie/UA）。
 */
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright-core');

const sleep = (ms) => new Promise(r => setTimeout(r, ms));

(async () => {
  const articleDir = process.argv[2];
  if (!articleDir || !fs.existsSync(path.join(articleDir, 'source_url.txt'))) {
    console.log('用法: node video_grab.js <文章文件夹>\n（文件夹需先由 wechat_fetch.py 生成，内含 source_url.txt）');
    process.exit(1);
  }
  const url = fs.readFileSync(path.join(articleDir, 'source_url.txt'), 'utf-8').trim();
  const htmlFile = fs.readdirSync(articleDir).find(f => f.endsWith('.html'));
  const videosDir = path.join(articleDir, 'videos');
  fs.mkdirSync(videosDir, { recursive: true });
  console.log('article: ' + url);
  console.log('dir:     ' + articleDir);

  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const context = await browser.newContext({
    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
    viewport: { width: 1280, height: 2000 },
  });
  const page = await context.newPage();

  const vids = [];            // 已捕获的 vid
  const downloading = [];

  page.on('response', async (resp) => {
    const u = resp.url();
    if (!/mpvideo\.qpic\.cn.*\.mp4/i.test(u)) return;
    const m = u.match(/vid=(wxv_\d+)/);
    if (!m || vids.includes(m[1])) return;
    const vid = m[1];
    vids.push(vid);
    const dest = path.join(videosDir, vid + '.mp4');
    if (fs.existsSync(dest) && fs.statSync(dest).size > 1048576) {
      console.log('[skip] ' + vid + ' 已存在');
      return;
    }
    console.log('[captured] ' + vid);
    const p = context.request.get(u, { timeout: 180000 })
      .then(async r => {
        const buf = await r.body();
        fs.writeFileSync(dest, buf);
        console.log('[dl-ok] ' + vid + ' HTTP ' + r.status() + ' ' + buf.length + ' bytes');
      })
      .catch(e => console.log('[dl-fail] ' + vid + ' ' + e.message.slice(0, 150)));
    downloading.push(p);
  });

  console.log('goto ' + url);
  await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await sleep(3000);

  // 激活懒加载 iframe（有的页面渲染不出 iframe，视频组件也会自行请求，不强求）
  await page.evaluate(() => {
    document.querySelectorAll('iframe').forEach(f => {
      if (f.dataset.src && /video/.test(f.className) && !f.src) f.src = f.dataset.src;
    });
  });

  // 滚动全页触发加载
  const height = await page.evaluate(() => document.body.scrollHeight);
  for (let y = 0; y < height; y += 800) {
    await page.evaluate(_y => window.scrollTo(0, _y), y);
    await sleep(600);
  }
  await sleep(5000);

  // 逐个视频 iframe 点播放
  for (const handle of await page.$$('iframe')) {
    try {
      const frame = await handle.contentFrame();
      if (!frame || !/readtemplate|video/.test(frame.url())) continue;
      const r = await frame.evaluate(() => {
        const btn = document.querySelector('[class*="play"]') || document.querySelector('video');
        if (btn) { btn.click(); return 'clicked'; }
        return 'nobtn';
      });
      console.log('frame click: ' + r);
      await sleep(4000);
    } catch (e) { console.log('frame err ' + e.message.slice(0, 80)); }
  }

  await sleep(8000);
  await Promise.all(downloading);
  await browser.close();

  // 替换 HTML 里的视频 iframe 为本地 <video> 标签
  const htmlPath = path.join(articleDir, htmlFile);
  let html = fs.readFileSync(htmlPath, 'utf-8');
  let replaced = 0;
  html = html.replace(/<iframe[^>]*class="[^"]*video_iframe[^"]*"[^>]*>\s*<\/iframe>/g, (tag) => {
    const m = tag.match(/vid=(wxv_\d+)/);
    const ratio = (tag.match(/data-ratio="([\d.]+)"/) || [])[1] || '0.5625';
    if (m && fs.existsSync(path.join(videosDir, m[1] + '.mp4'))) {
      replaced++;
      return '<video controls preload="metadata" src="videos/' + m[1] +
        '.mp4" style="width:100%;aspect-ratio:' + ratio + ';background:#000;"></video>';
    }
    return tag;
  });
  fs.writeFileSync(htmlPath, html);
  console.log('iframe -> <video>: ' + replaced + ' 处');

  const files = fs.readdirSync(videosDir).map(f => f + ' (' + fs.statSync(path.join(videosDir, f)).size + ' B)');
  console.log('videos/: ' + files.join(', '));
  console.log('done');
})().catch(e => { console.error('FATAL ' + (e.stack || e)); process.exit(1); });
