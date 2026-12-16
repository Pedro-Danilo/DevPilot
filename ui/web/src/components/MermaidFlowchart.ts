/** Inert local rendering of a bounded Mermaid flowchart subset. No general Mermaid execution. */
export type Flowchart = {direction:string; nodes:{id:string;label:string}[]; edges:[string,string][]};
const node='([A-Za-z][A-Za-z0-9_]{0,31})(?:\\["([^"<>\\\\\\[\\]\\x00-\\x1f]{1,72})"\\])?';
const edge=new RegExp('^'+node+'\\s*-->\\s*'+node+'$','u');
const single=new RegExp('^'+node+'$','u');
export function parseFlowchart(source:string):Flowchart {
  if(new TextEncoder().encode(source).length>8192)throw Error('MERMAID_SUBSET_SIZE');
  const lines=source.split('\n').map(x=>x.trim()).filter(Boolean);
  const head=/^flowchart (TB|TD|LR)$/.exec(lines[0]??'');
  if(!head||lines.length>65)throw Error('MERMAID_SUBSET_HEADER');
  const nodes=new Map<string,string>(), explicit=new Map<string,string>(), edges:[string,string][]=[];
  const add=(id:string,label:string|undefined)=>{
    if(label!==undefined){if(!label.trim()||(explicit.has(id)&&explicit.get(id)!==label))throw Error('MERMAID_SUBSET_LABEL');explicit.set(id,label);}
    nodes.set(id,explicit.get(id)??id);
  };
  for(const line of lines.slice(1)){
    const e=edge.exec(line),s=single.exec(line);
    if(e){add(e[1],e[2]);add(e[3],e[4]);if(e[1]===e[3]||edges.some(([a,b])=>a===e[1]&&b===e[3]))throw Error('MERMAID_SUBSET_EDGE');edges.push([e[1],e[3]]);}
    else if(s)add(s[1],s[2]);else throw Error('MERMAID_SUBSET_STATEMENT');
  }
  if(nodes.size<2||nodes.size>24||edges.length<1||edges.length>40)throw Error('MERMAID_SUBSET_GRAPH');
  return {direction:head[1],nodes:Array.from(nodes,([id,label])=>({id,label})),edges};
}
const ns='http://www.w3.org/2000/svg';
function shape(tag:string,attrs:Record<string,string|number>,text?:string):SVGElement{
  const el=document.createElementNS(ns,tag);for(const [key,v] of Object.entries(attrs))el.setAttribute(key,String(v));if(text!==undefined)el.textContent=text;return el;
}
type Point=[number,number];
export function layoutFlowchart(g:Flowchart){
  const lr=g.direction==='LR';
  const layers=new Map<string,number>(), incoming=new Map(g.nodes.map(n=>[n.id,0]));
    for(const [,b] of g.edges)incoming.set(b,incoming.get(b)!+1);
    const queue=g.nodes.filter(n=>incoming.get(n.id)===0).map(n=>n.id);
    for(const id of queue)layers.set(id,0);
    for(let i=0;i<queue.length;i++){const id=queue[i];for(const [a,b] of g.edges)if(a===id){layers.set(b,Math.max(layers.get(b)??0,layers.get(a)!+1));incoming.set(b,incoming.get(b)!-1);if(incoming.get(b)===0)queue.push(b);}}
    if(queue.length!==g.nodes.length){layers.clear();g.nodes.forEach((n,i)=>layers.set(n.id,Math.floor(i/3)));}
    const groups=new Map<number,string[]>();for(const n of g.nodes){const l=layers.get(n.id)!;groups.set(l,[...(groups.get(l)??[]),n.id]);}
  const w=lr?84:220,h=lr?220:84,gap=64+g.edges.length*3,margin=gap;
  const pos=new Map<string,Point>(),maxLayer=Math.max(...groups.keys()),maxRow=Math.max(...Array.from(groups.values(),x=>x.length));
  for(const [l,ids] of groups)ids.forEach((id,i)=>pos.set(id,[margin+i*(w+32),margin+l*(h+gap)]));
  const outer=margin+maxRow*(w+32),height=margin*2+h+maxLayer*(h+gap),width=outer+gap;
  const trans=([x,y]:Point):Point=>lr?[y,x]:[x,y];
  const routes=g.edges.map(([a,b],i)=>{
    const [ax,ay]=pos.get(a)!,[bx,by]=pos.get(b)!,lane=12+i*3;
    const start:Point=[ax+w/2,ay+h],end:Point=[bx+w/2,by];
    const ys=ay+h+lane,yt=by-lane;
    const points:Point[]=layers.get(b)===layers.get(a)!+1?[start,[start[0],ys],[end[0],ys],end]:[start,[start[0],ys],[outer+lane,ys],[outer+lane,yt],[end[0],yt],end];
    return points.map(trans).filter((p,i,a)=>i===0||p[0]!==a[i-1][0]||p[1]!==a[i-1][1]);
  });
  return {width:lr?height:width,height:lr?width:height,w:lr?h:w,h:lr?w:h,positions:new Map(Array.from(pos,([id,p])=>[id,trans(p)])),routes};
}
/** Safe diagram, raw remains available. Bounded layer layout with stable cycle fallback. */
export function renderFlowchart(source:string):HTMLElement{
  const section=document.createElement('figure');section.className='mermaid-inert';
  try{
    const g=parseFlowchart(source);
    const {width,height,w,h,positions:pos,routes}=layoutFlowchart(g);
    const svg=shape('svg',{viewBox:`0 0 ${width} ${height}`,width:'100%',role:'img','aria-label':'Diagrama Mermaid de flujo (subconjunto local)'});
    for(const points of routes){const [endX,endY]=points[points.length-1],[px,py]=points[points.length-2],len=Math.hypot(endX-px,endY-py),ux=(endX-px)/len,uy=(endY-py)/len;svg.append(shape('polyline',{points:points.map(p=>p.join(',')).join(' '),fill:'none',stroke:'currentColor','stroke-width':1.4,'stroke-linejoin':'round',opacity:0.65}),shape('polygon',{points:`${endX},${endY} ${endX-10*ux-5*uy},${endY-10*uy+5*ux} ${endX-10*ux+5*uy},${endY-10*uy-5*ux}`,fill:'currentColor'}));}
    for(const n of g.nodes){const [x,y]=pos.get(n.id)!;svg.append(shape('rect',{x,y,width:w,height:h,rx:8,fill:'currentColor','fill-opacity':0.06,stroke:'currentColor','stroke-opacity':0.55}));const chars=Array.from(n.label),chunks:string[]=[];for(let i=0;i<chars.length;i+=24)chunks.push(chars.slice(i,i+24).join(''));chunks.forEach((c,i)=>svg.append(shape('text',{x:x+w/2,y:y+h/2+(i-(chunks.length-1)/2)*17+5,'text-anchor':'middle','font-size':13,fill:'currentColor'},c)));}
    section.append(svg);const cap=document.createElement('figcaption');cap.textContent='Vista local: flowchart Mermaid admitido. Código y relaciones literales disponibles.';section.append(cap);
    const relations=document.createElement('ul');for(const [a,b] of g.edges){const item=document.createElement('li');item.textContent=`${g.nodes.find(n=>n.id===a)!.label} → ${g.nodes.find(n=>n.id===b)!.label}`;relations.append(item);}const details=document.createElement('details');const summary=document.createElement('summary');summary.textContent='Relaciones del diagrama';details.append(summary,relations);section.append(details);
  }catch{const warning=document.createElement('figcaption');warning.textContent='Diagrama fuera del subconjunto Mermaid admitido; se conserva el código literal. No se ejecuta contenido.';section.append(warning);}
  const details=document.createElement('details');const summary=document.createElement('summary');summary.textContent='Código Mermaid literal';const pre=document.createElement('pre'),code=document.createElement('code');code.textContent=source;pre.append(code);details.append(summary,pre);section.append(details);return section;
}
