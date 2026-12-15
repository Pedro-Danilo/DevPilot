"""Single pinned I01 decision, using existing ledger, dispatch and ECO ports.

No parent result/review/attempt replacement, no general recovery lifecycle.
"""
import time
from devpilot_core.policy.authoring_budget import require,sha,digest,canonical
from devpilot_core.validation.authoring_identity import strict_json
from devpilot_core.modeling.authoring_e import MODELS,request_fingerprint
from devpilot_core.modeling.authoring_token_scope import REGISTRY,_pinned
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from . import authoring_engine_e as engine

RESULT_NAME='same-raw-evaluation.json'

def result_path(original):return original.with_name(RESULT_NAME)
def review_path(selected):
    return selected.with_name('same-raw-owner-review.json' if selected.name==RESULT_NAME else 'owner_review.json')

def current_result(original,binding,ctx):
    from . import authoring_runtime_e as legacy
    parent=legacy._load_result(original,binding);selected=result_path(original)
    if not selected.exists():return parent,original
    res=legacy._load_result(selected,binding)
    require(parent and res['historical_result_sha256']==digest(parent) and res['parent_cycle']==parent['cycle'] and res['raw']==parent['raw'] and not res.get('child'),'E_SAME_RAW_RESULT_DRIFT')
    require(res['context_sha256']==sha(ctx.common) and res['cycle']==digest({'parent_cycle':parent['cycle'],'same_raw_decision_sha256':res['same_raw_decision_sha256']}),'E_SAME_RAW_RESULT_DRIFT')
    packet=engine.quality.packet_e(res['raw'].encode(),ctx,cycle=parent['cycle'],role='REEVAL_PRIMARY')
    require(res['corrected_packet_sha256']==sha(canonical(packet)),'E_SAME_RAW_PACKET_DRIFT')
    if res.get('q2'):
        require(res['q2']['packet_sha256']==res['corrected_packet_sha256'] and res['q2']['raw_sha256']==sha(res['raw'].encode()),'E_SAME_RAW_RESULT_DRIFT')
    return res,selected

def decision(root,a,binding,ctx,original,*,allow_expired=False):
    from . import authoring_runtime_e as legacy
    registry=strict_json(legacy.read(root/REGISTRY,65536))
    entries=[r for r in registry.get('same_raw_evaluations',[]) if r['workspace_id']==a['workspace_id'] and (r.get('artifact_key')==a.get('artifact_key'))]
    require(len(entries)==1,'E_SAME_RAW_DECISION_ABSENT')
    entry=entries[0];d=_pinned(root,entry['decision_ref'],entry['decision_sha256'])
    require(d['status']=='LIMITED_OWNER_DECISION_REQUIRES_RUNTIME_MATERIALIZATION' and d['workspace_id']==a['workspace_id'] and d['artifact_type']==(a['artifact_key']['semantic_type'] if a.get('artifact_key') else 'product-vision') and d.get('artifact_key')==a.get('artifact_key') and a['mode']==engine.SINGLE and a['strategy']=='A0','E_SAME_RAW_SCOPE')
    require(d['original_binding']==binding and d['cycle']==original['cycle'] and d['original_result_canonical_sha256']==digest(original) and d['raw_sha256']==sha(original['raw'].encode()) and not original.get('child'),'E_SAME_RAW_IDENTITY_DRIFT')
    require(d['original_context_sha256']==sha(ctx.common) and d['source_snapshot_sha256']==digest(a['source_snapshot']) and d['parent_material_decision_sha256']==a['limited_authority_sha256'] and d['original_q2_packet_sha256']==original['q2']['packet_sha256'],'E_SAME_RAW_CONTEXT_DRIFT')
    require(d['expires_at']==a['expires_at'] and (allow_expired or time.time()<d['expires_at']),'E_SAME_RAW_EXPIRED')
    require(d['role']=='REEVAL_PRIMARY' and d['provider']=='anthropic' and d['model']==MODELS['anthropic'][0]=='claude-sonnet-5-5' and d['corrected_projection_version']==2 and d['max_additional_dispatches']==1 and d['author_calls_additional']==d['refiner_calls_additional']==0,'E_SAME_RAW_SCOPE')
    require(type(d['max_additional_cost_micro_usd']) is int and 0<d['max_additional_cost_micro_usd']<=203052 and d['original_cycle_cap_micro_usd']==a['cap_micro_usd']<=2000000,'E_SAME_RAW_COST_CAP')
    return d,entry['decision_sha256']

def request_for(ctx,auth,d):
    packet,request=engine.quality.evaluation_request(d['_raw'],ctx,cycle=d['cycle'],role='REEVAL_PRIMARY',provider='anthropic',auth=auth)
    require(packet['evidence_projection_version']==2 and sha(canonical(packet))==d['proposed_packet_sha256'],'E_SAME_RAW_PACKET_DRIFT')
    require(request_fingerprint(request,auth)==d['proposed_request_sha256_original_binding'],'E_SAME_RAW_REQUEST_DRIFT')
    require(request.cap()<=d['max_additional_cost_micro_usd'],'E_SAME_RAW_COST_CAP')
    return packet,request

def preview(root,a,binding,ctx,auth,ledger,original):
    try:
        d,proof=decision(root,a,binding,ctx,original,allow_expired=True)
        packet,request=request_for(ctx,auth,d|{'_raw':original['raw'].encode()})
        child=digest({'parent_cycle':d['cycle'],'same_raw_decision_sha256':proof})
        rows=[x for x in ledger.view()['attempts'] if x['cycle']==child] if ledger else []
        state=rows[0]['status'] if rows else 'NOT_RESERVED'
        if state in ('INTENT','UNCERTAIN','BOUNDED'):
            return {'allowed':False,'status':state,'reason':'Recepción incierta. Conserva la retención y usa Recovery; no hay retry.'}
        if result_path(__import__('devpilot_core.application.authoring_workspace_e',fromlist=['paths']).paths(root,a['workspace_id'])[2]).exists():
            return {'allowed':False,'status':'COMPLETE','additional_cost_upper_micro_usd':request.cap(),'original_cost_micro_usd':d['already_settled_micro_usd'],'reason':'Respuesta adicional conservada; no se permite repetirla. Consulta el dictamen y la conciliación si corresponde. Requiere revisión nueva, sin aprobación automática.'}
        replay=state=='SETTLED'
        require(state in ('NOT_RESERVED','RESERVED','SETTLED'),'E_SAME_RAW_NO_RETRY')
        require(replay or time.time()<d['expires_at'],'E_SAME_RAW_EXPIRED')
        if not replay:
            require(auth.enabled,'E_CONSENT_REVOKED')
            require(ledger is not None,'E_SAME_RAW_PARENT_MISSING')
            require(not ledger.job_view(d['cycle'])['cancelled'] and (not rows or not ledger.job_view(child)['cancelled']),'E_JOB_CANCELLED')
            parent_rows=ledger.view(d['cycle'])['attempts'];parent={r['role']:r for r in parent_rows}
            require(set(parent)=={'AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY'} and all(parent[r]['status']=='SETTLED' for r in ('AUTHOR','EVALUATOR_PRIMARY')) and all(parent[r]['status']=='RELEASED' and parent[r]['request_sha256'] is None for r in ('REFINER','REEVAL_PRIMARY')),'E_SAME_RAW_PARENT_NOT_TERMINAL')
            require(sum(r['cost_micro_usd'] or 0 for r in parent_rows)==d['already_settled_micro_usd'],'E_SAME_RAW_COST_DRIFT')
            budget=ledger.view();require(budget['held_or_settled_micro_usd']+(request.cap() if not rows else 0)<=d['original_cycle_cap_micro_usd'] and all(r['status'] not in ('INTENT','UNCERTAIN','BOUNDED') for r in budget['attempts']),'E_BUDGET_RECONCILIATION_REQUIRED')
            from . import authoring_runtime_e as legacy
            # Exact existing parent plan: parent consumption identity, private
            # token policy, native route and all original ceilings are retained.
            _,_,route_report=legacy.preflight_routes(root,a,ctx,auth,include_report=True)
            require(route_report['all_stages_compatible'],'E_SAME_RAW_ROUTE_DENIED')
        return {'allowed':True,'status':'REBUILD_NO_EGRESS' if replay else 'READY','decision_sha256':proof,'request_sha256':request_fingerprint(request,auth),'packet_sha256':sha(canonical(packet)),'additional_cost_upper_micro_usd':0 if replay else request.cap(),'original_cost_micro_usd':d['already_settled_micro_usd'],'expires_at':d['expires_at'],'reason':'Reevaluación integral única del mismo RAW con procedencia v2. No se ejecutan AUTHOR ni REFINER. La nota nueva puede seguir siendo insuficiente.'}
    except (ValueError,OSError,KeyError,TypeError) as exc:
        from . import authoring_runtime_e as legacy
        code=legacy.safe_error(exc)
        explanation={'E_SAME_RAW_EXPIRED':'Venció la vigencia original o no coincide con la decisión. Conserva el candidato; no se amplía el plazo automáticamente.','E_SAME_RAW_DECISION_ABSENT':'No existe decisión focal materializada para este candidato. Conserva la evidencia; no se autoriza otro envío.'}
        return {'allowed':False,'status':'NO_DISPATCH','reason':explanation.get(code,code),'reason_code':code}

def execute(service,principal,session,body):
    from . import authoring_workspace_e as ws,authoring_runtime_e as legacy
    a,binding,ctx,auth=ws.prepare(service,principal,session,allow_expired=True)
    require(body.get('confirmed') is True and body.get('expected_binding')==binding,'E_SAME_RAW_CONFIRM_REQUIRED')
    _,db,path=ws.paths(service.root,auth.workspace);original=legacy._load_result(path,binding)
    d,proof=decision(service.root,a,binding,ctx,original,allow_expired=True)
    require(body.get('decision_sha256')==proof and body.get('raw_sha256')==d['raw_sha256'],'E_SAME_RAW_CONFIRM_DRIFT')
    if result_path(path).exists():return {'status':'ALREADY_RECEIVED_NO_DISPATCH'}
    packet,request=request_for(ctx,auth,d|{'_raw':original['raw'].encode()});fingerprint=request_fingerprint(request,auth)
    ledger=DurableAuthoringBudget(db,workspace=auth.workspace,cap=a['cap_micro_usd'])
    child=digest({'parent_cycle':d['cycle'],'same_raw_decision_sha256':proof})
    rows=[x for x in ledger.view()['attempts'] if x['cycle']==child]
    stored=engine._result(ledger,child,'REEVAL_PRIMARY',fingerprint) if rows and rows[0]['status']=='SETTLED' else None
    if stored is None:
        require(not rows or rows[0]['status']=='RESERVED','E_SAME_RAW_NO_RETRY')
        decision(service.root,a,binding,ctx,original) # no extension of expiry
        state=service.pre_code_wizard.status(effective_roles=list(service.rbac.canonical_roles(principal)),workspace_scopes=list(principal.workspace_scopes))
        require(state.ok and next(r for r in state.data['pre_code']['stages'] if r['stage_id']==ws.stage_id())['status']=='MISSING','E_SAME_RAW_DRAFT_OCCUPIED')
        check=preview(service.root,a,binding,ctx,auth,ledger,original);require(check['allowed'],check['reason'])
        require(check['request_sha256']==fingerprint,'E_SAME_RAW_REQUEST_DRIFT')
        child=ledger.reserve_same_raw_evaluation(d,proof,fingerprint,request.cap())
        # LiveDispatch rechecks the actual Owner session, source pins, expiry,
        # credentials, technical token plan and native route immediately here.
        stored=legacy.engine.ModelAdapterRouter.generate_authoring_e(request,auth,ledger,child,root=service.root,live=legacy.LiveDispatch(service,principal,session,workspace_mode=True))
    response,receipt=stored;raw=original['raw'].encode();q1=engine.quality.q1_e(raw,ctx,completed=True,root=service.root)
    res={'cycle':child,'parent_cycle':d['cycle'],'historical_result_sha256':digest(original),'same_raw_decision_sha256':proof,'context_sha256':sha(ctx.common),'corrected_packet_sha256':sha(canonical(packet)),'request_sha256':fingerprint,'raw':original['raw'],'mode':engine.SINGLE,'strategy':'A0','status':'E_BILLING_RECONCILIATION_REQUIRED','owner_approved':False,'professional_full_acceptance':False,'source_write_allowed':False,'q1':q1,'q2_receipt':receipt,'historical_evaluation':{'q2':original['q2'],'adjudication':original['adjudication'],'cost_micro_usd':d['already_settled_micro_usd']},'fidelity':{'raw_sha256':sha(raw),'render_sha256':sha(raw),'render_kind':'literal-text','owner_review':'PENDING'}}
    total=ledger.view()['held_or_settled_micro_usd'];cost=receipt['cost_micro_usd']
    billing_ok=type(cost) is int and cost<=request.cap()<=d['max_additional_cost_micro_usd'] and total<=d['original_cycle_cap_micro_usd']
    if response['complete'] and billing_ok:
        try:
            q2=engine.quality.validate_e(raw,packet,response['text']);_,profile,_=engine.quality.context_parts(ctx)
            verdict=engine.quality.adjudicate_e(q1,{'EVALUATOR_PRIMARY':q2},profile['rubric_slots'],mode=engine.SINGLE,material_slots=profile['rubric_slots'])
            res.update(q2=q2,adjudication=verdict,status=verdict['status'])
            ledger.checkpoint(child,'Q1',q1);ledger.checkpoint(child,'Q2_PRIMARY',q2);ledger.checkpoint(child,'ADJUDICATION',verdict)
        except ValueError as exc:res.update(status='REVIEW_REQUIRED',diagnostic=legacy.safe_error(exc))
    res['budget']=ledger.view()
    legacy._write_new(result_path(path),canonical({'binding':binding,'result_sha256':digest(res),'result':res}))
    return {'status':res['status'],'result_sha256':digest(res),'real_source_write':False,'owner_review_required':True}
