import { renderLongRunningOperation } from './OperationalPatterns';

export function authoringActivity(label:string,detail='Procesando. No reenvíes; consulta el estado persistido si la respuesta se pierde.'):HTMLElement {
  const el=renderLongRunningOperation({state:'running',label,detail});
  el.classList.add('ae-activity');el.setAttribute('role','status');el.setAttribute('aria-live','polite');
  const progress=document.createElement('progress');progress.setAttribute('aria-label',label+' en curso (duración indeterminada)');el.append(progress);
  return el;
}

/** The UI never predicts a backend phase, grant or success. Only one action per rendered scope. */
const active=new WeakSet<HTMLElement>();
export async function withAuthoringActivity(button:HTMLButtonElement,label:string,work:()=>Promise<void>|void):Promise<void>{
  const scope=button.closest<HTMLElement>('.pre-code-wizard')??button.closest<HTMLElement>('form')??button;
  if(active.has(scope)||button.disabled)return;
  active.add(scope);button.setAttribute('aria-busy','true');button.setAttribute('aria-disabled','true');
  const original=button.textContent;button.textContent=label+'…';
  const el=authoringActivity(label);button.insertAdjacentElement('afterend',el);
  // Do not restore disabled flags set intentionally by domain handlers after uncertain writes.
  try{await work();}finally{active.delete(scope);el.remove();button.removeAttribute('aria-busy');button.removeAttribute('aria-disabled');button.textContent=original;}
}
