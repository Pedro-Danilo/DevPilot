import type { DevPilotApiClient } from '../api/client';

/** Explicit discovery-only opt-in. Saving never probes or enables inference. */
export function renderLocalDiscoveryConfig(client: DevPilotApiClient): HTMLElement {
  const box=document.createElement('details');box.dataset.localDiscoveryConfig='true';
  const title=document.createElement('summary');title.textContent='Configurar descubrimiento de Ollama';
  const note=document.createElement('p');note.textContent='Owner: registra un endpoint loopback para consultar modelos instalados. No activa el routing global ni ejecuta modelos. La generación documental requiere una actuación explícita del Owner y sus guardas; no modifica credenciales ni activa proveedores externos.';
  const label=document.createElement('label');label.textContent='Endpoint local de Ollama';
  const endpoint=document.createElement('input');endpoint.value='http://127.0.0.1:11434';endpoint.setAttribute('aria-label','Endpoint local de Ollama');label.append(endpoint);
  const preview=document.createElement('button');preview.type='button';preview.textContent='Revisar configuración de descubrimiento';
  const confirm=document.createElement('button');confirm.type='button';confirm.textContent='Confirmar descubrimiento (sin habilitar inferencias)';confirm.hidden=true;
  const feedback=document.createElement('p');feedback.setAttribute('role','status');feedback.setAttribute('aria-live','polite');
  let plan:any=null;
  endpoint.oninput=()=>{plan=null;confirm.hidden=true;};
  const run=async(confirmed:boolean)=>{
    preview.disabled=confirm.disabled=true;
    try {
      const response=await client.probeLocalModelReadiness({operation:'configure_discovery',endpoint:endpoint.value,confirmed,...(confirmed?{plan_sha256:plan.plan_sha256,expected_sha256:plan.expected_sha256}:{})});
      if(!response.ok)throw new Error(response.message);
      plan=response.data;confirm.hidden=confirmed;
      feedback.textContent=confirmed?'Descubrimiento configurado. Pulsa Consultar modelos instalados / Comprobar proveedores locales. La generación conserva sus permisos anteriores.':`Revisa ${plan.endpoint}. Sólo descubrimiento; inferencia deshabilitada. Confirma expresamente para guardar.`;
    }catch(error){plan=null;confirm.hidden=true;feedback.textContent='No se guardó: '+(error instanceof Error?error.message:String(error));}
    finally{preview.disabled=confirm.disabled=false;}
  };
  preview.onclick=()=>void run(false);confirm.onclick=()=>{if(plan)void run(true);};
  box.append(title,note,label,preview,confirm,feedback);return box;
}

export function localDiscoveryMessage(provider:any):string {
  if(provider?.provider_id&&provider.provider_id!=='ollama')return `${provider.provider_id}: ${provider.discovery_status??'NOT_PROBED'}. ${(provider.reasons??[]).join(', ')}. No se ejecutó inferencia.`;
  const messages:Record<string,string>={
    NOT_CONFIGURED:'Falta configuración explícita. Abre Configurar descubrimiento de Ollama, revisa el endpoint y confirma; después consulta otra vez.',
    ENDPOINT_DENIED:'La política deniega el endpoint. Revisa la configuración loopback; no se intentó conexión.',
    PROVIDER_DENIED:'El registro no admite la operación local. Revisa la política del proveedor; no se usó otro endpoint ni fallback.',
    NOT_PROBED:'Disponibilidad aún no consultada. Pulsa Consultar modelos instalados.',
    TIMEOUT:'Ollama excedió el tiempo de espera. Comprueba el servicio y el puerto local.',
    HTTP_ERROR:'Ollama devolvió un error HTTP. Comprueba el endpoint y su puerto.',
    INVALID_RESPONSE:'La respuesta de Ollama no cumple el schema esperado de /api/tags.',
    NETWORK_ERROR:'No fue posible conectar con Ollama. Comprueba el servicio y el endpoint local.',
    EMPTY:'Ollama responde, pero no informa modelos instalados en este endpoint.',
    HEALTHY:`Ollama responde: ${provider?.models?.length??0} modelo(s) instalado(s).`,
  };
  return (messages[provider?.discovery_status]??'Consulta local no disponible.')+(provider?.discovery_status==='HEALTHY'&&!provider?.document_authoring_allowed?' No hay modelo de texto con capacidad confirmada para esta operación. Consulta los motivos; no se habilita generación.':' Disponible para una generación documental explícita del Owner; el routing global conserva su estado.')+' No se ejecutó inferencia.';
}
