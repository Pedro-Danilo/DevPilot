"""Exact reviewed locator recovery, not a general fidelity waiver."""
from pathlib import Path
from devpilot_core.policy.authoring_budget import require,sha,digest,canonical
from devpilot_core.modeling.authoring_e import request_fingerprint
from devpilot_core.modeling.authoring_capacity_profile import settled_usage,ACCOUNTING
from devpilot_core.modeling import authoring_continuation_scope as scope
from . import authoring_engine_e as engine,authoring_locator_repair as locator

def preview(root,a,h,ctx,auth,ledger,result):
    if not result or not result.get('raw') or result.get('child_adjudication') or not a.get('phase_reservation_contract') or not a.get('refinement') or not auth.enabled:return None
    if result.get('status') not in ('REVIEW_REQUIRED','E_REVIEW_OR_RECONCILIATION_REQUIRED'):return None
    cycle=result['cycle'];raw=result['raw'].encode();repair=locator.reviewed(root,raw,ctx,result['q2'],result['adjudication'],binding=h,cycle=cycle) if result.get('q2') else None
    if not repair:return None
    d,targets=repair;roles=dict(auth.role_providers)
    require(a['mode']==engine.SINGLE and set(roles)=={'AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY'},'E_LOCATOR_REVIEW_ROLE_SCOPE')
    phase=ledger.phase_state(cycle);plan=phase['PHASE_PLAN'];require(plan and plan['authority']==a['limited_authority_sha256'] and plan['binding']==h and plan.get('technical_accounting')==ACCOUNTING and plan['max_micro_usd']==d['max_cycle_micro_usd'] and plan['max_dispatches']==4,'E_LOCATOR_REVIEW_PHASE_SCOPE')
    rows={x['role']:x for x in ledger.view(cycle)['attempts']};require(set(rows) in ({'AUTHOR','EVALUATOR_PRIMARY'},{'AUTHOR','EVALUATOR_PRIMARY','REFINER'},{'AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY'}) and all(x['status']=='SETTLED' for x in rows.values()),'E_LOCATOR_REVIEW_UNSETTLED')
    require(not ledger.job_view(cycle)['cancelled'] and not any(x['status'] not in ('SETTLED','RELEASED','REJECTED_HELD') for x in ledger.view()['attempts']),'E_LOCATOR_REVIEW_UNCERTAIN')
    author,caps=engine.plan(ctx,root=root,strategy=a['strategy'],refinement=True,author_provider=roles['AUTHOR'],evaluator_provider=roles['EVALUATOR_PRIMARY'],refiner_provider=roles['REFINER'],mode=a['mode'],phased=True)
    require(caps==plan['caps'] and cycle==digest({'authorization':h,'workspace':auth.workspace,'context':sha(ctx.common),'strategy':a['strategy'],'refinement':True,'caps':caps}),'E_LOCATOR_REVIEW_CYCLE_DRIFT')
    ar=engine._result(ledger,cycle,'AUTHOR',request_fingerprint(author,auth));require(ar and ar[0]['text']==raw and ar[1]==result['author_receipt'],'E_LOCATOR_REVIEW_AUTHOR_DRIFT')
    qp,qr=engine.quality.evaluation_request(raw,ctx,cycle=cycle,role='EVALUATOR_PRIMARY',provider=roles['EVALUATOR_PRIMARY'],auth=auth,stored_request=ledger.read_attempt(cycle,'EVALUATOR_PRIMARY')['request'])
    qe=engine._result(ledger,cycle,'EVALUATOR_PRIMARY',request_fingerprint(qr,auth));require(qe and engine.quality.validate_e(raw,qp,qe[0]['text'])==result['q2'] and qe[1]==result['q2_receipt'],'E_LOCATOR_REVIEW_Q2_DRIFT')
    child=locator.expected_child(raw,targets);require(engine.quality.q1_e(child,ctx,completed=True,root=root)['eligible_for_q2'],'E_LOCATOR_REVIEW_CHILD_Q1')
    ref=locator.request(targets,roles['REFINER'],auth.source_set_sha256)
    _,reeval=engine.quality.evaluation_request(child,ctx,cycle=cycle,role='REEVAL_PRIMARY',provider=roles['REEVAL_PRIMARY'],auth=auth)
    from devpilot_core.modeling.authoring_token_scope import phase_role_input_upper
    future={r:(roles[r],engine.REFINE_CAP if r=='REFINER' else engine.EVAL_CAP) for r in ('EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY')};limits=phase_role_input_upper(root,author,future)
    used=sum(settled_usage(ledger.read_attempt(cycle,r),phase['PHASE_REQUEST_'+r]) for r in rows)
    cost=sum(x['cost_micro_usd'] for x in rows.values());extra=0;units=used
    for req in (ref,reeval):
        require(req.cap()<=caps[req.role] and req.upper()<=limits[req.role],'E_LOCATOR_REVIEW_ROLE_CAP')
        if req.role in rows:
            old=engine._result(ledger,cycle,req.role,request_fingerprint(req,auth));require(old is not None,'E_LOCATOR_REVIEW_RECEIPT_DRIFT')
            if req.role=='REFINER':require(engine.quality.apply_refinement(raw,old[0]['text'],targets)[0]==child,'E_LOCATOR_REVIEW_INVALID_DELTA')
        else:extra+=req.cap();units+=req.upper()+req.output_cap
    require(units<=d['max_cycle_units'] and cost+extra<=plan['max_micro_usd'] and extra<=ledger.view()['remaining_micro_usd'],'E_LOCATOR_REVIEW_CAPACITY')
    return {'schema':'IE-E-REVIEWED-PHASE-PLAN/1','binding':h,'cycle':cycle,'parent_result_sha256':digest(result),'raw_sha256':sha(raw),'expected_child_sha256':sha(child),'review_sha256':digest(d),'source_set_sha256':auth.source_set_sha256,'refiner_request_sha256':request_fingerprint(ref,auth),'reeval_request_sha256':request_fingerprint(reeval,auth),'refiner_cost_upper_micro_usd':ref.cap(),'reeval_cost_ceiling_micro_usd':reeval.cap(),'additional_cost_upper_micro_usd':extra,'max_cycle_micro_usd':plan['max_micro_usd'],'max_cycle_units':d['max_cycle_units'],'prior_units':used,'projected_units':units,'additional_author_calls':0,'targets':[{'old':t['quote'],'new':t['required_replacement']} for t in targets]}

def execute(service,principal,session,a,h,ctx,auth,ledger,prior,path,confirmation):
    from . import authoring_workspace_e as ws
    import os,tempfile
    require(not path.with_name('owner_review.json').exists(),'E_LOCATOR_REVIEW_ALREADY_OBSERVED')
    plan=preview(service.root,a,h,ctx,auth,ledger,prior)
    require(plan and confirmation=={'confirmed':True,'reviewed_continuation':True,'expected_result_sha256':digest(prior),'expected_phase':plan},'E_PHASE_CONFIRM_STALE')
    root=service.root;legacy=ws.legacy
    prior_raw=legacy.read(path,8_000_000);archive=path.with_name('result-'+sha(prior_raw)+'.json')
    with scope.window(root,a,h,plan,preview=False) as grant:
        aa,hh,cc,actual=ws.prepare(service,principal,session);require(aa==a and hh==h and cc.common==ctx.common and actual.enabled,'E_LOCATOR_REVIEW_BINDING_DRIFT')
        destination=service.pre_code_wizard.destination_preflight(workspace_id=auth.workspace,workspace_root=Path(a['target']),stage_id=ws.stage_id());require(destination.ok,'E_DESTINATION_PREFLIGHT_BLOCK')
        _,token_plan,_=legacy.preflight_routes(root,a,ctx,actual,include_report=True)
        # Authorize the exact pending requests through the real router before recording consent.
        live=legacy.LiveDispatch(service,principal,session,workspace_mode=True)
        repair=locator.reviewed(root,prior['raw'].encode(),ctx,prior['q2'],prior['adjudication'],binding=h,cycle=plan['cycle']);targets=repair[1];roles=dict(actual.role_providers)
        ref=locator.request(targets,roles['REFINER'],actual.source_set_sha256)
        _,reeval=engine.quality.evaluation_request(locator.expected_child(prior['raw'].encode(),targets),ctx,cycle=plan['cycle'],role='REEVAL_PRIMARY',provider=roles['REEVAL_PRIMARY'],auth=actual)
        for req in (ref,reeval):
            scope.check_dispatch(root,actual,req)
            legacy.ExternalProviderEnablementService(root).authorize_authoring_e_staging(request=req,authorization=actual,binding=a,token_plan=token_plan|{'probe':True})
        event={'kind':'REVIEWED_PHASE_CONSENT','binding':h,'actor':principal.actor_id,'plan':plan,'expires_at':grant['expires_at'],'no_author':True}
        with ledger.tx() as c:
            require(ledger._cycle(c,plan['cycle'])['binding']==h,'E_LOCATOR_REVIEW_CYCLE_DRIFT')
            c.execute('INSERT OR IGNORE INTO job_controls VALUES (?,?,?,?)',(plan['cycle'],digest(event),event['kind'],canonical(event)))
        if archive.exists():require(legacy.read(archive,8_000_000)==prior_raw,'E_RESULT_ARCHIVE_DRIFT')
        else:legacy._write_new(archive,prior_raw)
        result=engine.run(ctx,ledger,actual,root=root,strategy=a['strategy'],refinement=True,live=live,reuse_author=True,mode=a['mode'],phased=True,continue_refinement=True)
        text=result.get('child') or result.get('raw','');result['fidelity']={'render_kind':'literal-text','raw_sha256':sha(text.encode()),'render_sha256':sha(text.encode()),'owner_review':'PENDING'};result['prior_result_sha256']=digest(prior)
        fd,tmp=tempfile.mkstemp(prefix='.result-',dir=path.parent)
        try:
            with os.fdopen(fd,'wb') as f:f.write(canonical({'binding':h,'result_sha256':digest(result),'result':result}));f.flush();os.fsync(f.fileno())
            require(legacy.read(path,8_000_000)==prior_raw,'E_RESULT_DRIFT');os.replace(tmp,path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    return ws.project(service,principal,session)
