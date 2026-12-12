const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const root = __dirname;
// Keep the preview rooted in design. Only these walkthrough references live above it.
const sources = new Set(['/README.md', '/docs/architecture.md', '/contracts/README.md']);
const mime = {'.md':'text/plain; charset=utf-8','.pdf':'application/pdf','.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.png':'image/png','.webp':'image/webp','.json':'application/json','.jpg':'image/jpeg'};
http.createServer((req,res)=>{
  let pathname;
  try {
    pathname = decodeURIComponent(new URL(req.url,'http://127.0.0.1').pathname);
  } catch {
    res.writeHead(400);
    return res.end();
  }
  if (pathname === '/') {
    res.writeHead(302, {Location:'/prototype/index.html'});
    return res.end();
  }
  const source = sources.has(pathname);
  const file = path.resolve(source ? path.dirname(root) : root, '.' + pathname);
  if (!source && !file.startsWith(root + path.sep)) {
    res.writeHead(403);
    return res.end();
  }
  fs.readFile(file,(error,bytes)=>{if(error){res.writeHead(404);return res.end('Not found');}res.writeHead(200,{'Content-Type':mime[path.extname(file)]||'application/octet-stream','Cache-Control':'no-store'});res.end(bytes);});
}).listen(8765,'127.0.0.1',()=>console.log('Samanvaya design preview: http://127.0.0.1:8765'));
