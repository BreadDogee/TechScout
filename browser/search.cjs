const { createServer } = require('node:http');
const { chromium } = require('playwright-core');

const origins = new Set(['https://www.google.com', 'https://www.bing.com', 'https://www.ozon.ru']);
const windowMs = 8500;
const limit = 3;
let running = 0;
let engine;

function openBrowser() {
  engine ??= chromium.launch({
    executablePath: '/usr/bin/chromium-browser',
    args: ['--disable-dev-shm-usage'],
  }).then(browser => {
    browser.once('disconnected', () => { engine = undefined; });
    return browser;
  }).catch(error => {
    engine = undefined;
    throw error;
  });
  return engine;
}

async function offerDetails(page) {
  const product = await page.evaluate(() => {
    const text = document.body.innerText.slice(0, 18000);
    const title = document.querySelector('h1')?.innerText || document.title;
    const sellerLink = [...document.querySelectorAll('a[href*="/seller/"]')]
      .find(link => link.innerText.trim() && !/магазин|продавец/i.test(link.innerText.trim()));
    const sellerWidget = document.querySelector('[data-widget="webSeller"]');
    const seller = sellerLink?.innerText.trim() || sellerWidget?.innerText.split('\n').map(line => line.trim())
      .find(line => line && !/магазин|продавец/i.test(line));
    return { url: location.href, title, text, seller };
  });
  const url = new URL(product.url);
  const id = url.pathname.match(/(?:\/|-)(\d+)\/?$/)?.[1];
  if (!id || !product.seller || !product.text.includes('С другими банками') ||
      /(?:глобальн|китайск)\p{L}*\s+верси|\b(?:global|cn|eac)\b/iu.test(product.title)) return product;
  url.pathname = url.pathname.replace(/\/?$/, '/questions/');
  url.search = '';
  try {
    await page.goto(url.href, { waitUntil: 'domcontentloaded', timeout: 3300 });
    const questionUrl = new URL(page.url());
    if (questionUrl.origin !== 'https://www.ozon.ru' ||
        questionUrl.pathname.match(/(?:\/|-)(\d+)\/questions\/?$/)?.[1] !== id) return product;
    product.seller_answers = await page.evaluate(({ id, seller }) => {
      const results = [];
      for (const link of document.querySelectorAll('a[href*="/product/"]')) {
        const path = new URL(link.href).pathname;
        if (path.match(/(?:\/|-)(\d+)\/?$/)?.[1] !== id || !link.innerText.trim()) continue;
        for (let root = link.parentElement; root && root !== document.body; root = root.parentElement) {
          const lines = root.innerText.split('\n').map(line => line.trim()).filter(Boolean);
          const footers = lines.reduce((indices, line, index) => {
            if (line === 'Вам помог этот ответ?') indices.push(index);
            return indices;
          }, []);
          if (!footers.length) continue;
          const products = new Set([...root.querySelectorAll('a[href*="/product/"]')].map(
            item => new URL(item.href).pathname.match(/(?:\/|-)(\d+)\/?$/)?.[1],
          ).filter(Boolean));
          if (footers.length !== 1 || products.size !== 1 || lines.length > 40) break;
          const end = footers[0];
          const author = lines.lastIndexOf(seller, end - 1);
          const date = (lines[author + 1] || '').match(/^(\d{1,2})\s+([а-яё]+)\s+(\d{4})$/i);
          if (author < 0 || !date) break;
          const months = 'января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split(' ');
          const month = months.indexOf(date[2].toLowerCase());
          const elapsed = Date.now() - Date.UTC(Number(date[3]), month, Number(date[1]));
          if (month < 0 || elapsed < -86400000 || elapsed > 30 * 86400000) break;
          const answer = lines.slice(author + 2, end).join(' ');
          if (answer && answer.length <= 800 && !results.includes(answer)) results.push(answer);
          break;
        }
        if (results.length >= 5) break;
      }
      return results;
    }, { id, seller: product.seller });
  } catch {
    // Product evidence is still useful if the questions page cannot be opened.
  }
  return product;
}

async function lookup(query, provider) {
  const browser = await openBrowser();
  const context = await browser.newContext({ locale: 'ru-RU', serviceWorkers: 'block' });
  try {
    await context.route('**/*', route => {
      const request = route.request();
      const url = new URL(request.url());
      const resource = request.resourceType();
      const assets = ['script', 'xhr', 'fetch'].includes(resource) &&
        /^(?:[\w-]+\.)*(?:ozon\.ru|ozone\.ru|ozonusercontent\.com|gstatic\.com|bing\.com)$/.test(url.hostname);
      const allowed = url.protocol === 'https:' && (origins.has(url.origin) || assets) &&
        ['document', 'script', 'xhr', 'fetch'].includes(resource);
      return allowed ? route.continue() : route.abort();
    });
    const page = await context.newPage();
    const url = provider === 'offer' ? new URL(query) : new URL({
      ozon: 'https://www.ozon.ru/search/', google: 'https://www.google.com/search', bing: 'https://www.bing.com/search',
    }[provider]);
    if (provider !== 'offer') url.searchParams.set(provider === 'ozon' ? 'text' : 'q', query);
    if (provider === 'google') url.searchParams.set('udm', '14');
    await page.goto(url.href, { waitUntil: 'domcontentloaded', timeout: windowMs });
    if (!origins.has(new URL(page.url()).origin)) return [];
    if (provider === 'offer') return [await offerDetails(page)];
    const anchorSelector = provider === 'bing' ? 'li.b_algo h2 a[href]' : 'a[href]';
    return await page.locator(anchorSelector).evaluateAll((anchors, engineName) => {
      const results = [];
      const seen = new Set();
      for (const anchor of anchors) {
        const url = new URL(anchor.href);
        const result = url.pathname === '/url' && url.origin === 'https://www.google.com'
          ? url.searchParams.get('q') || url.searchParams.get('url') : url.href;
        if (!result?.startsWith('https://') || seen.has(result)) continue;
        if (engineName === 'ozon' && !url.pathname.startsWith('/product/')) continue;
        const title = (anchor.querySelector('h3')?.textContent || anchor.innerText).trim();
        if (title.length < 8 || engineName === 'google' && !anchor.querySelector('h3')) continue;
        seen.add(result);
        results.push({ url: result, title: title.slice(0, 400), text: anchor.parentElement.innerText.slice(0, 1200) });
        if (results.length >= 12) break;
      }
      return results;
    }, provider);
  } finally {
    await context.close();
  }
}

createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost');
  const query = url.searchParams.get('q');
  const provider = url.searchParams.get('provider');
  const offer = provider === 'offer' && /^https:\/\/www\.ozon\.ru\/product\/(?:[\w-]+-)?\d+\/$/.test(query || '');
  if (req.method !== 'GET' || url.pathname !== '/search' || !query || query.length > 450 ||
      (!['ozon', 'google', 'bing'].includes(provider) && !offer)) {
    res.writeHead(400).end();
    return;
  }
  if (running >= limit) {
    res.writeHead(429).end();
    return;
  }
  running++;
  try {
    const results = await lookup(query, provider);
    res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(results));
  } catch {
    res.writeHead(503).end();
  } finally {
    running--;
  }
}).listen(8080, '0.0.0.0');
