import {cp, mkdir, readFile, rm, writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const root=fileURLToPath(new URL('../',import.meta.url));
const out=path.join(root,'dist');
await rm(out,{recursive:true,force:true});
await mkdir(out,{recursive:true});
// Only explicitly public files are published; no Python, school corpus or secrets.
await cp(path.join(root,'index.html'),path.join(out,'index.html'));
await cp(path.join(root,'assets'),path.join(out,'assets'),{recursive:true});
const config=await readFile(path.join(root,'assets/backend.js'),'utf8');
await writeFile(path.join(out,'assets/backend.js'),config.replace("window.JEIL_BACKEND = '';","window.JEIL_BACKEND = 'https://jail-bot-r4zi.onrender.com';"));
console.log('Built static frontend in dist/');
