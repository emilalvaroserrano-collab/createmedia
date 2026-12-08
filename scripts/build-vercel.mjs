import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const out=path.join(root,'dist');
const read=p=>fs.readFileSync(path.join(root,p),'utf8');
const write=(p,s)=>{const target=path.join(out,p);fs.mkdirSync(path.dirname(target),{recursive:true});fs.writeFileSync(target,s)};
const copy=p=>{const target=path.join(out,p);fs.mkdirSync(path.dirname(target),{recursive:true});fs.copyFileSync(path.join(root,p),target)};
function replace(source,before,after){if(!source.includes(before))throw new Error('Frontend integration changed: '+before.slice(0,90));return source.replace(before,after)}
fs.rmSync(out,{recursive:true,force:true});fs.mkdirSync(out,{recursive:true});
copy('modal-hosted/hosted-media-studio-v3.html');
write('index.html',read('modal-hosted/hosted-media-studio-v3.html'));
const manifest=JSON.parse(read('examples/demo-manifest.json'));
if(!Array.isArray(manifest)||manifest.length!==2)throw new Error('Expected two example commercials');
copy('examples/demo-manifest.json');
for(const entry of manifest){
 if(!['future','nomad'].includes(entry.id)||entry.clips?.length!==4||entry.meeting?.length!==7)throw new Error('Invalid archive manifest');
 for(const clip of entry.clips)if(!clip.imagePrompt||!clip.prompt)throw new Error('Missing generation prompt');
 for(const name of ['original.mp4',...Array.from({length:4},(_,i)=>['clip-'+(i+1)+'.mp4','ref-'+(i+1)+'.jpg']).flat()]){
  const p='examples/'+entry.id+'/'+name;const fd=fs.openSync(path.join(root,p),'r');const header=Buffer.alloc(12);fs.readSync(fd,header,0,12,0);fs.closeSync(fd);
  if(name.endsWith('.mp4')&&header.toString('ascii',4,8)!=='ftyp')throw new Error('Not a playable MP4: '+p);
  if(name.endsWith('.jpg')&&(header[0]!==255||header[1]!==216))throw new Error('Not a JPEG: '+p);
  copy(p);
 }
}
const knowledge=path.join(root,'knoledge-base','knowledge');
if(!fs.existsSync(knowledge))throw new Error('Knowledge base missing');
function walk(dir){for(const ent of fs.readdirSync(dir,{withFileTypes:true})){const p=path.join(dir,ent.name);if(ent.isDirectory())walk(p);else if(/\.(md|html)$/.test(ent.name))write('knowledge/'+path.relative(knowledge,p),fs.readFileSync(p));}}
walk(knowledge);
let html=read('index.html');
html=replace(html,'<script src="/studio.js">','<script>window.__NOMAD_STATIC__=true;</script><script src="/studio.js">');
html=replace(html,'<button id="openSettings"','<a href="/gallery" style="color:var(--accent)">Gallery</a><button id="openSettings"');
html=replace(html,'Connecting…</small></div><div class="models-layout">','Connect your own provider keys</small></div><p class="example-banner">Completed examples require no keys. To generate new ads, connect your own API keys in Settings, choose text, image and video models, and run the creative pipeline.</p><div class="models-layout">');
html=replace(html,'<script src="/studio.js"></script>','<script src="/studio.js"></script><script src="/cloud.js"></script>');
html=replace(html,'Keys remain on the local server for this session; the browser stores only model preferences.','Keys remain in this browser tab for the session and are transmitted per request. Only model preferences persist across reloads.');
write('studio/index.html',html);
copy('cloud.js');
for(const [pkg,target] of [['ffmpeg','ffmpeg'],['core','core']]){
 const dir=path.join(root,'node_modules','@ffmpeg',pkg,'dist','umd');
 if(!fs.existsSync(dir))throw new Error('Missing FFmpeg dependency: '+pkg+'; run npm install first');
 fs.cpSync(dir,path.join(out,'vendor',target),{recursive:true});
 const license=path.join(root,'node_modules','@ffmpeg',pkg,'LICENSE');if(fs.existsSync(license))write('vendor/'+target+'/LICENSE',fs.readFileSync(license));
}
let js=read('studio.js');
js=replace(js,"function galleryOriginal(example){return example.firebase?.original||","function galleryOriginal(example){return (window.__NOMAD_STATIC__?null:example.firebase?.original)||");
js=replace(js,"window.__NOMAD_FIREBASE__=d.config||{};firebaseAuth();","window.__NOMAD_FIREBASE__=d.config||{};Object.assign(FIREBASE_WEB,d.config||{});firebaseAuth();");
js=replace(js,"${d.gcloud?'gcloud ready':'gcloud required'}","${window.__NOMAD_STATIC__?'user-scoped storage · rules must permit uploads':d.gcloud?'gcloud ready':'gcloud required'}");
js=replace(js,"studio.examples=data;renderGallery();if(location.pathname.startsWith('/gallery'))","studio.examples=data;renderGallery();if(location.pathname==='/studio/demo'){const id=new URLSearchParams(location.search).get('project');selectExample(data.find(e=>e.id===id)||data[0]);}else if(location.pathname.startsWith('/gallery'))");
write('studio.js',js);
const source=read('server.py');const block=source.match(/FIREBASE_CONFIG=\{([\s\S]*?)\n\}/)?.[1];
if(!block)throw new Error('Public Firebase web config missing');
const config={};for(const match of block.matchAll(/'([A-Za-z]+)'\s*:\s*'([^'\n]+)'/g)){if(['apiKey','authDomain','databaseURL','projectId','storageBucket','messagingSenderId','appId','measurementId'].includes(match[1]))config[match[1]]=match[2]}
if(!config.apiKey||!config.projectId)throw new Error('Invalid public Firebase web configuration');
write('firebase-status.json',JSON.stringify({config,bucket:config.storageBucket,gcloud:false,mode:'byok'},null,2));
console.log('Vercel static archive prepared: 2 originals, 8 clips, 8 reference images, 14 agent records and knowledge documents. No server-side credentials included.');
