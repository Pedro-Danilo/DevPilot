"""Minimal allowlisted operational metadata; reuse existing local trace store.

No request/response bodies, headers, cookies, query strings or exception text.
A failure to persist telemetry never changes the result of a business mutation.
"""
from __future__ import annotations
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from devpilot_core.observability.events import EventRecord, EventLogger
from devpilot_core.observability.trace_store import TraceStore
from devpilot_core.observability.tracing import TraceContext, SpanStatus

_STAGES = frozenset(('discovery','business-case','stakeholders','product-vision','scope','requirements','domain-rules','risk-register','acceptance-scenarios','architecture','technology-options','adr-index','security','test-strategy','traceability'))
_ACTIONS = frozenset(('draft','review','approval-request','apply','freeze','status'))
_AUTH = frozenset(('session','session/status','login','logout'))

def safe_route(path: str) -> str | None:
    prefix='/api/v1/guided-sdlc/pre-code'
    if path == prefix: return path
    if path.startswith(prefix+'/stages/'):
        parts=path[len(prefix+'/stages/'):].split('/')
        if len(parts)==2 and parts[0] in _STAGES and parts[1] in _ACTIONS:return path
    if path.startswith('/api/v1/auth/') and path[len('/api/v1/auth/'):] in _AUTH:return path
    return None

def code(value):
    return value if isinstance(value,str) and re.fullmatch(r'[A-Z][A-Z0-9_]{1,119}',value) else None

def summarize(request,payload):
    """Called with server-built payload; select scalars only, never retain it."""
    if not isinstance(payload,dict):return
    data=payload.get('data') or {}
    if not isinstance(data,dict):data={}
    result=next((data[k] for k in ('authoring_e','authoring_d','authoring_local','pre_code','operation_result') if isinstance(data.get(k),dict)),{})
    if isinstance(result.get('authoring_e'),dict):result=result['authoring_e']
    findings=[code(row.get('id')) for row in (payload.get('findings') or []) if isinstance(row,dict)]
    info={'domain_ok':payload.get('ok') is True,'domain_status':code(result.get('status')),'diagnostic_code':next((x for x in findings if x),None) or code(payload.get('message'))}
    ws=result.get('workspace_id'); binding=result.get('binding_sha256')
    if isinstance(ws,str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}',ws):info['workspace_id']=ws
    if isinstance(binding,str) and re.fullmatch(r'[a-f0-9]{64}',binding):info['binding_sha256']=binding
    request.state.operational_result={k:v for k,v in info.items() if v is not None}

def emit(root: Path, context: TraceContext, row: dict, *, persist: bool) -> None:
    # This line is also mirrored by start_local.py after sanitization.
    print('DEVPILOT_OP '+json.dumps(row,ensure_ascii=True,separators=(',',':')),flush=True)
    if not persist:return
    try:
        status=SpanStatus.ERROR if row['http']>=500 else SpanStatus.BLOCK if row['http']>=400 or row.get('domain_ok') is False or 'BLOCK' in row.get('domain_status','') else SpanStatus.OK
        span=context.child_span(name='Operational API',span_type='api.operation',payload=row).finish(status=status,payload=row)
        event=EventRecord(event_type='api.operation.completed',command=context.command or 'api',status=status.value,ok=status==SpanStatus.OK,summary=row)
        # Existing JSONL + indexed trace projection; no separate database/schema.
        EventLogger(root).emit(event,trace_context=context,span=span)
        store=TraceStore(root);store.record_span(span);store.record_event(event,trace_context=context,span=span)
    except Exception:
        print('DEVPILOT_OP '+json.dumps({'operation_id':row['operation_id'],'diagnostic_code':'OP_TELEMETRY_PERSIST_FAILED'}),flush=True)

async def observe(root,request,call_next):
    path=safe_route(request.url.path)
    if path is None or request.method not in ('GET','POST'):return await call_next(request)
    from starlette.concurrency import run_in_threadpool
    ctx=TraceContext.start(command=request.method+' '+path);start=time.monotonic();response=None
    try:
        response=await call_next(request)
        response.headers['X-DevPilot-Operation-Id']=ctx.trace_id
        exposed=response.headers.get('Access-Control-Expose-Headers','')
        response.headers['Access-Control-Expose-Headers']=(exposed+', ' if exposed else '')+'X-DevPilot-Operation-Id'
        return response
    finally:
        row={'utc':datetime.now(timezone.utc).isoformat(),'operation_id':ctx.trace_id,'method':request.method,'path':path,'http':response.status_code if response is not None else 500,'duration_ms':round((time.monotonic()-start)*1000)}
        action=getattr(request.state,'operational_action',None)
        if isinstance(action,str) and re.fullmatch(r'[A-Za-z0-9_:-]{1,80}',action):row['action']=action
        row.update(getattr(request.state,'operational_result',{}))
        # Successful reads stay business-state read-only; mutations/errors are traceable.
        try:await run_in_threadpool(emit,root,ctx,row,persist=request.method=='POST' or row['http']>=400)
        except Exception:pass
