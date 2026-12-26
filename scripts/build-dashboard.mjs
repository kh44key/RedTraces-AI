import { build } from "esbuild";
import { readFile,writeFile,mkdir,cp } from "node:fs/promises";
import postcss from "postcss";
import tailwind from "@tailwindcss/postcss";
import path from "node:path";
const out = process.argv[2] || "outputs/dashboard-static";
await mkdir(out, {recursive:true});
for(const f of ["fonts","images","favicon.svg","inventory"]){
  await cp("public/"+f,out+"/"+f,{recursive:true});
}
const root=path.resolve("app");
const plugin={
  name:"postcss",
  setup(b) { b.onLoad({filter:/globals\.css$/},async args=>{
    const input=await readFile(args.path,"utf8");
    const data=await postcss([tailwind({base:root})]).process(input,{from:args.path});
    return {contents:data.css,loader:"css",resolveDir:root};
  }) }
};
await build({entryPoints:{main:"app/dashboard-client.tsx"},outdir:out,bundle:true,format:"esm",splitting:true,
  minify:true,jsx:"automatic",target:"es2022",external:["/fonts/*","/images/*"],plugins:[plugin],
  define:{"import.meta.env.VITE_LOCAL_INFERENCE_ONLY":'"0"',"import.meta.env.VITE_REDTRACES_API_URL":'""',"process.env.NODE_ENV":'"production"'},
  logLevel:"info",chunkNames:"lib/[name]-[hash]"});
await writeFile(out+"/index.html",'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#0c0e13"><title>RedTraces • Threat intelligence</title><link rel="icon" href="/favicon.svg"><link rel="stylesheet" href="/main.css"></head><body><div id="root"></div><script type="module" src="/main.js"></script></body></html>');
