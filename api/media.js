// Vercel bridge for modal-hosted/hosted-media-studio-v3.html.
// Mirrors the local embedded bridge's routes and proxies them to the Modal
// gateway using a server-side proxy token. The token is never sent to the browser.
// WARNING: these routes are public; anyone who can reach the deployment can
// spend Modal credits through them.
const GATEWAY = (process.env.MODAL_MEDIA_URL || 'https://emilalvaroserrano--eburon-media-api.us-east.modal.run').replace(/\/$/, '');
const LTX = (process.env.NOMADGEN_MODAL_LTX_URL || 'https://emilalvaroserrano--hostedvidgen-inference-web.us-east.modal.run').replace(/\/$/, '');
const TOKEN = (process.env.MEDIA_API_TOKEN || '').trim();

function json(res, status, value) {
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.end(JSON.stringify(value));
}

async function rawBody(req) {
  if (Buffer.isBuffer(req.body)) return req.body;
  if (req.body && typeof req.body === 'object' && Object.keys(req.body).length) return Buffer.from(JSON.stringify(req.body));
  const parts = [];
  for await (const chunk of req) parts.push(chunk);
  return Buffer.concat(parts);
}

async function upstream(req, res, url, body) {
  if (!TOKEN) return json(res, 503, { detail: 'MEDIA_API_TOKEN is not configured on this Vercel project.' });
  const method = req.method === 'GET' ? 'GET' : 'POST';
  const headers = {
    Authorization: 'Bearer ' + TOKEN,
    Accept: '*/*',
    'Accept-Encoding': 'identity'
  };
  if (body && body.length) headers['Content-Type'] = req.headers['content-type'] || 'application/octet-stream';
  let response;
  try {
    response = await fetch(url, { method, headers, body: method === 'POST' ? body : undefined, redirect: 'error' });
  } catch (error) {
    return json(res, 502, { detail: 'Modal upstream connection failed: ' + String(error && error.message || error).slice(0, 300) });
  }
  const data = Buffer.from(await response.arrayBuffer());
  res.statusCode = response.status;
  res.setHeader('Content-Type', response.headers.get('content-type') || 'application/octet-stream');
  res.setHeader('Cache-Control', 'no-store');
  res.end(data);
}

export default async function handler(req, res) {
  const url = new URL(req.url || '/', 'http://localhost');
  const op = url.searchParams.get('op') || '';
  let route = url.searchParams.get('path') || '';
  try { route = decodeURIComponent(route); } catch (_) {}
  route = route.replace(/^\/+/, '');
  // Vercel rewrites from the pre-patch page's original paths arrive here as ?op=...
  const id = url.searchParams.get('id') || '';
  const ops = { catalog: 'api/catalog', health: 'media/health', openapi: 'api/openapi.json', generations: 'media/v1/generations' };
  if (ops[op]) route = ops[op];
  else if ((op === 'jobs' || op === 'results') && id) route = 'media/v1/' + op + '/' + id;
  else if (op === 'ltx') {
    const original = [...url.searchParams].filter(([k]) => k !== 'op').map(([k, v]) => encodeURIComponent(k) + '=' + encodeURIComponent(v)).join('&');
    route = 'api/?' + original;
  }
  const method = (req.method || 'GET').toUpperCase();

  if (route === 'api/catalog' && method === 'GET') {
    return json(res, 200, { legacy: true, media: Boolean(TOKEN), vercel: true });
  }
  if (route === 'media/health' && method === 'GET') {
    return upstream(req, res, GATEWAY + '/health', null);
  }
  if (route === 'api/openapi.json' && method === 'GET') {
    return upstream(req, res, LTX + '/openapi.json', null);
  }
  if (route === 'media/v1/generations' && method === 'POST') {
    const body = await rawBody(req);
    return upstream(req, res, GATEWAY + '/v1/generations', body);
  }
  let match = route.match(/^media\/v1\/(jobs|results)\/([a-f0-9]{32})$/);
  if (match && method === 'GET') {
    return upstream(req, res, GATEWAY + '/v1/' + match[1] + '/' + match[2], null);
  }
  if (route.startsWith('api/') && method === 'POST') {
    const query = route.slice(3); // keep the LTX query string after "api/"
    const body = await rawBody(req);
    return upstream(req, res, LTX + '/' + query, body);
  }
  return json(res, 404, { detail: 'Unknown Vercel media route: ' + route.slice(0, 120) });
}
