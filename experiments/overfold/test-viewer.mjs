/** Execute the actual viewer module against an isolated archive, counting draws. */
import {readFile} from 'node:fs/promises';
import {dirname,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {webcrypto} from 'node:crypto';
const here=dirname(fileURLToPath(import.meta.url)),repo=resolve(here,'../..'),archive=resolve(process.argv[2]);
let fills=0;
const element=()=>({textContent:'',className:'',value:'',checked:false,append(){},replaceChildren(){},addEventListener(){}});
const nodes=Object.fromEntries(['status','load','wire','reset','panels'].map(n=>['#'+n,element()]));
const document={querySelector:s=>nodes[s],createElement(tag){
 if(tag!=='article')return element();
 const children={h2:element(),small:element(),canvas:{...element(),getBoundingClientRect:()=>({width:500,height:500}),
  getContext:()=>({setTransform(){},clearRect(){},beginPath(){},moveTo(){},lineTo(){},closePath(){},fill(){fills++},stroke(){},fillRect(){}})}};
 return {...element(),querySelector:s=>children[s]};
}};
const fetch=async url=>{
 const path=new URL(url,'http://localhost/experiments/overfold/viewer.html').pathname;
 const dataPrefix='/experiments/overfold/data/';
 // The production version path is deliberately read from the real module.
 let file;
 if(path.startsWith(dataPrefix))file=resolve(archive,path.slice(dataPrefix.length).split('/').slice(1).join('/'));
 else file=resolve(repo,'.'+path);
 try{const b=await readFile(file);return {ok:true,arrayBuffer:async()=>b};}
 catch{return {ok:false,status:404};}
};
const html=await readFile(resolve(here,'viewer.html'),'utf8');
const script=html.match(/<script type="module">([\s\S]*?)<\/script>/)[1];
const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
await new AsyncFunction('document','window','fetch','crypto','devicePixelRatio',script)(document,{addEventListener(){}},fetch,webcrypto,1);
console.log(JSON.stringify({fills,status:nodes['#status'].textContent}));
