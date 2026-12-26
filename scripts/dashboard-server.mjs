import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import path from "node:path";
const root=path.resolve(process.argv[2]);
const mime={".html":"text/html; charset=utf-8",".css":"text/css",".js":"text/javascript",".svg":"image/svg+xml",".jpg":"image/jpeg",".webp":"image/webp",".png":"image/png",".ttf":"font/ttf",".woff2":"font/woff2",".json":"application/json"};
createServer(async (req,res)=>{
  try {
    if(!["GET","HEAD"].includes(req.method)) {res.writeHead(405).end();return}
    const url=new URL(req.url,"http://localhost");
    const target=path.resolve(root,"."+decodeURIComponent(url.pathname==="/"?"/index.html":url.pathname));
    const type=mime[path.extname(target)];
    if (!type || !target.startsWith(root+path.sep)) throw Error();
    const body=await readFile(target);
    res.writeHead(200,{"Content-Type":type,"Cache-Control":"no-cache","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' http://127.0.0.1:* http://localhost:*; img-src 'self' data: blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"}).end(req.method==='HEAD'?undefined:body);
  } catch {res.writeHead(404).end()}
}).listen(Number(process.argv[3]||3000),process.argv[4]||"0.0.0.0");
