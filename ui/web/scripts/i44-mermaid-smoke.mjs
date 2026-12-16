import fs from 'node:fs';import assert from 'node:assert/strict';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);const {parseFlowchart,renderFlowchart,layoutFlowchart}=require(process.argv[2]);
class Element {constructor(tag){this.tag=tag;this.children=[];this.attrs={};this.textContent='';} append(...a){this.children.push(...a);}setAttribute(k,v){assert(!/^on|href|src/i.test(k));this.attrs[k]=v;}}
global.document={createElement:t=>new Element(t),createElementNS:(_n,t)=>new Element(t)};
const all=e=>[e,...e.children.flatMap(all)];
const cases=JSON.parse(fs.readFileSync(new URL('./i44-mermaid-cases.json',import.meta.url),'utf8'));
for(const c of cases){if(c.valid){const g=parseFlowchart(c.source);assert.deepEqual(g.nodes,c.nodes);assert.deepEqual(g.edges,c.edges);}else assert.throws(()=>parseFlowchart(c.source));const rendered=all(renderFlowchart(c.source));assert.equal(rendered.some(x=>x.tag==='svg'),c.valid);assert(rendered.some(x=>x.tag==='code'&&x.textContent===c.source));assert(!rendered.some(x=>['script','a','iframe','foreignObject'].includes(x.tag)));}
console.log(`PASS: ${cases.length} shared Mermaid cases; inert SVG and literal fallback`);

const geometries=['flowchart TB\nA --> B\nB --> C\nA --> C','flowchart LR\nA --> B\nB --> C\nC --> A','flowchart TD\nA --> C\nB --> D\nC --> D\nD --> A'];
if(process.argv[3]){const raw=fs.readFileSync(process.argv[3],'utf8');for(const m of raw.matchAll(/```mermaid\r?\n([\s\S]*?)```/g))geometries.push(m[1]);}
function crosses(a,b,x,y,w,h){if(a[0]===b[0])return a[0]>x&&a[0]<x+w&&Math.min(a[1],b[1])<y+h&&Math.max(a[1],b[1])>y;assert.equal(a[1],b[1]);return a[1]>y&&a[1]<y+h&&Math.min(a[0],b[0])<x+w&&Math.max(a[0],b[0])>x;}
for(const src of geometries){const graph=parseFlowchart(src),l=layoutFlowchart(graph);assert.equal(l.routes.length,graph.edges.length);for(const route of l.routes)for(let i=1;i<route.length;i++)for(const [id,[x,y]] of l.positions)assert(!crosses(route[i-1],route[i],x,y,l.w,l.h),`edge crosses ${id}`);}
console.log(`PASS: ${geometries.length} geometry cases, no edge enters node interior`);
