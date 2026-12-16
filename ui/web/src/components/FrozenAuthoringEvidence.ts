import { withAuthoringActivity } from './AuthoringActivity';
import type { PreCodeWizardStage } from '../api/types';

type Row = Record<string, unknown>;
const obj = (v: unknown): Row => v && typeof v === 'object' && !Array.isArray(v) ? v as Row : {};
const str = (v: unknown): string => typeof v === 'string' ? v : '';
const hex = (v: unknown): boolean => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v);
const fail = (): never => { throw new Error('El expediente disponible no corresponde exactamente a la versión FROZEN; no se atribuyen calificaciones.'); };
async function hash(text: string): Promise<string> {
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))), b => b.toString(16).padStart(2, '0')).join('');
}

// Projection of the existing authenticated export. No new authoring operation,
// persisted score, inferred authority or optimistic FROZEN status.
export async function frozenQuality(stage: PreCodeWizardStage, workspace: string, packet: unknown) {
  const p = obj(packet), d = obj(stage.derivation), key = obj(d.artifact_key);
  if (stage.status !== 'FROZEN' || d.schema !== 'IE-E-TRANSFER/1' ||
      key.workspace_id !== workspace || d.stage_id !== stage.stage_id ||
      p.schema !== 'IE-E-RESULT-EXPORT/1' || p.workspace_id !== workspace || p.binding !== d.binding ||
      p.model_calls !== 0 || p.export_does_not_grant_authority !== true ||
      !hex(d.candidate_sha256) || !hex(d.result_sha256) || !hex(d.binding) ||
      !hex(d.draft_sha256) || d.draft_sha256 !== stage.approved_sha256 ||
      d.draft_sha256 !== stage.content_sha256 || !stage.approval_id) fail();
  const choices = [[obj(p.result), obj(p.owner_review)], [obj(p.same_raw_evaluation), obj(p.same_raw_owner_review)]];
  const matching = choices.filter(([r, v]) => v.result_sha256 === d.result_sha256 &&
    v.candidate_sha256 === d.candidate_sha256 && v.binding === d.binding && r.cycle === d.cycle);
  if (matching.length !== 1) fail();
  const [r, review] = matching[0];
  const refined = typeof r.child === 'string' && r.child.length > 0;
  const raw = str(refined ? r.child : r.raw);
  const q1 = obj(refined ? r.child_q1 : r.q1), verdict = obj(refined ? r.child_adjudication : r.adjudication);
  if (!raw || await hash(raw) !== d.candidate_sha256 || obj(r.fidelity).raw_sha256 !== d.candidate_sha256 ||
      q1.raw_sha256 !== d.candidate_sha256 || verdict.raw_sha256 !== d.candidate_sha256 ||
      verdict.thresholds_satisfied !== true || r.status !== d.quality_scope || review.status !== 'REVIEW_OBSERVED_NOT_APPROVED') fail();
  const dual = verdict.mode === 'DUAL';
  if (!dual && verdict.mode !== 'SINGLE_PILOT_UNCALIBRATED') fail();
  const prefix = refined ? 'REEVAL_' : 'EVALUATOR_';
  const reports = obj(r.reports), receipts = obj(r.evaluation_receipts);
  const report = obj(refined ? r.child_q2 : r.q2);
  const selected = [{ role: prefix+'PRIMARY', report, receipt: obj(refined ? r.reeval_receipt : r.q2_receipt) }];
  if (dual) selected.push({role:prefix+'SECONDARY',report:obj(reports[prefix+'SECONDARY']),receipt:obj(receipts[prefix+'SECONDARY'])});
  const judges = selected.map(({role,report,receipt}) => {
    if (report.raw_sha256 !== d.candidate_sha256 || !Array.isArray(report.rows) || !report.rows.length) fail();
    const rows = (report.rows as unknown[]).map(obj);
    if (rows.some(row => !Number.isInteger(row.score) || Number(row.score)<0 || Number(row.score)>5 || !str(row.slot)) ||
        new Set(rows.map(row=>row.slot)).size !== rows.length) fail();
    return {role, model:str(receipt.model), mean:rows.reduce((a,b)=>a+Number(b.score),0)/rows.length, rows};
  });
  const budget = obj(r.budget);
  const attempts = Array.isArray(budget.attempts) ? (budget.attempts as unknown[]).map(obj) : [];
  // Only settled rate-derived amounts, not a statement of provider invoicing.
  const settled = attempts.filter(x=>x.status==='SETTLED');
  const cost = settled.length && settled.every(x=>Number.isInteger(x.cost_micro_usd) && Number(x.cost_micro_usd)>=0)
    ? settled.reduce((a,b)=>a+Number(b.cost_micro_usd),0) : null;
  return {judges,q1,mode:str(verdict.mode),author:str(obj(r.author_receipt).model),strategy:str(r.strategy),cost,raw,packet};
}

function node<K extends keyof HTMLElementTagNameMap>(tag:K, text?:string):HTMLElementTagNameMap[K] {
  const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;
}
export function frozenEvidencePanel(stages: PreCodeWizardStage[], workspace: string, read:(id:string)=>Promise<unknown>):HTMLElement|null {
  const frozen=stages.filter(s=>s.status==='FROZEN');if(!frozen.length)return null;
  const panel=node('details');panel.className='panel';panel.dataset.frozenAuthoringEvidence='true';
  panel.append(node('summary',`Documentos congelados y calidad (${frozen.length})`),node('p','Consulta de solo lectura. El estado vigente es FROZEN en el lifecycle; el encabezado histórico del archivo puede conservar draft. La calidad Q2 no equivale a aprobación empresarial.'));
  const link=node('a','Abrir Documentos del proyecto');link.href='/workspace/documents';panel.append(link);
  for(const stage of frozen){
    const detail=node('details');const label=node('summary',`${stage.label} · FROZEN`);detail.append(label,node('p',stage.relative_path),node('p',`Approval: ${stage.approval_id??'no disponible'} · SHA-256: ${stage.approved_sha256??'no disponible'}`));
    if(obj(stage.derivation).schema==='IE-E-TRANSFER/1' && obj(stage.derivation).artifact_key){
      const load=node('button','Consultar dictámenes Q1/Q2');load.type='button';const out=node('div');out.setAttribute('aria-live','polite');
      load.onclick=()=>withAuthoringActivity(load,'Consultando expediente congelado',async()=>{load.disabled=true;label.textContent=`${stage.label} · FROZEN`;out.replaceChildren(node('p','Consultando expediente persistido…'));try{
        const q=await frozenQuality(stage,workspace,await read(stage.stage_id));
        label.textContent=`${stage.label} · FROZEN · Q2 ${q.judges.map(j=>j.mean.toFixed(2)+'/5').join(' | ')}`;
        out.replaceChildren(node('p',`Autor: ${q.author||'no disponible'} · Estrategia: ${q.strategy||'no disponible'} · ${q.mode}`),node('p',`Q1: ${str(q.q1.status)} · Consumo SETTLED del resultado: ${q.cost===null?'no disponible':`USD ${(q.cost/1e6).toFixed(6)}`} (no factura)`));
        const findings=Array.isArray(q.q1.findings)?q.q1.findings.map(obj):[];
        for(const f of findings)out.append(node('p',`Q1 ${str(f.severity)} · ${str(f.code)}: ${str(f.reason)}`));
        for(const j of q.judges){out.append(node('h4',`${j.role} · ${j.model||'modelo no disponible'} · ${j.mean.toFixed(2)}/5`));const list=node('ul');for(const r of j.rows)list.append(node('li',`${str(r.slot)}: ${Number(r.score)}/5 · ${str(r.severity)} · ${str(r.finding)} ${str(r.reason)}`));out.append(list);}
        const raw=node('details');const literal=node('pre',q.raw);literal.style.whiteSpace='pre-wrap';literal.style.overflowWrap='anywhere';raw.append(node('summary','Ver RAW evaluado'),literal);out.append(raw);
        const dl=node('button','Exportar expediente JSON');dl.type='button';dl.onclick=()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(q.packet,null,2)],{type:'application/json'}));const a=node('a');a.href=url;a.download=`authoring-${stage.stage_id}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};out.append(dl);
      }catch(e){out.replaceChildren(node('p',e instanceof Error?e.message:'No fue posible consultar el expediente.'));}finally{load.disabled=false;}});detail.append(load,out);
    }else detail.append(node('p','Sin expediente E sucesor enlazado; consultar el documento y su lifecycle.'));
    panel.append(detail);
  }
  return panel;
}
