"""Common E composition, durable receipts and independent Q2 rounds.
DUAL never grants routes: three distinct eligible identities are required before
AUTHOR. The installed two-provider policy cannot authorize material DUAL.
"""
from devpilot_core.modeling.authoring_e import EAuthorization,ERequest,MODELS,MAX_INPUT,request_fingerprint
from devpilot_core.modeling.router import ModelAdapterRouter
from devpilot_core.policy.authoring_budget import require,sha,digest,canonical
from . import authoring_quality_e as quality
from devpilot_core.validation.authoring_identity import strict_json

AUTHOR_CAP=24576
EVAL_CAP=16384
REFINE_CAP=16384
SINGLE='SINGLE_PILOT_UNCALIBRATED'

def plan(ctx,*,strategy='A0',refinement=False,author_provider='openai',evaluator_provider='anthropic',mode=SINGLE,secondary_provider=None,refiner_provider=None):
    t,p,e=quality.context_parts(ctx);require(strategy in ('A0','B0-H') and type(refinement) is bool,'E_PLAN_INVALID')
    require(author_provider in MODELS and evaluator_provider in MODELS and author_provider!=evaluator_provider,'E_ROLE_PLAN_MISMATCH')
    require(mode in (SINGLE,'DUAL'),'E_MODE_NOT_AUTHORIZED')
    if mode=='DUAL':
        from devpilot_core.modeling.authoring_role_binding import canonical_model
        require(secondary_provider in MODELS and len({canonical_model(x) for x in (author_provider,evaluator_provider,secondary_provider)})==3,'E_DUAL_THREE_DISTINCT_MODELS_REQUIRED')
    else:require(secondary_provider is None,'E_ROLE_PLAN_MISMATCH')
    refiner_provider=refiner_provider or author_provider
    from devpilot_core.modeling.authoring_role_binding import independent_models
    require(independent_models(author_provider,evaluator_provider),'E_AUTHOR_JUDGE_IDENTITY_COLLISION')
    if refinement:require(refiner_provider in MODELS and independent_models(refiner_provider,evaluator_provider),'E_REFINER_JUDGE_IDENTITY_COLLISION')
    if refinement and mode=='DUAL':require(independent_models(refiner_provider,secondary_provider),'E_REFINER_JUDGE_IDENTITY_COLLISION')
    arm=ctx.a0 if strategy=='A0' else ctx.b0
    author=ERequest('AUTHOR',author_provider,arm.system,arm.user,AUTHOR_CAP,e['source_set_sha256'])
    # Reserve the judge's full bounded input before the candidate exists. No
    # reduction of output caps to make the price fit the remaining budget.
    from devpilot_core.modeling.authoring_role_binding import cost_upper
    def upper(provider,output):return cost_upper(provider,MAX_INPUT,output)
    caps={'AUTHOR':author.cap(),'EVALUATOR_PRIMARY':upper(evaluator_provider,EVAL_CAP)}
    if mode=='DUAL':caps['EVALUATOR_SECONDARY']=upper(secondary_provider,EVAL_CAP)
    if refinement:caps.update(REFINER=upper(refiner_provider,REFINE_CAP),REEVAL_PRIMARY=upper(evaluator_provider,EVAL_CAP))
    if refinement and mode=='DUAL':caps['REEVAL_SECONDARY']=upper(secondary_provider,EVAL_CAP)
    return author,caps

def _result(ledger,cycle,role,expected_request):
    from devpilot_core.modeling.authoring_e import parse_response
    row=ledger.read_attempt(cycle,role)
    if row['status'] not in ('SETTLED','BOUNDED') or not row['receipt']:return None
    receipt=strict_json(row['receipt']);res=parse_response(receipt['provider'],row['raw']);require(receipt['role']==role and receipt['model']==MODELS[receipt['provider']][0] and receipt['cost_micro_usd']==row['cost'] and receipt['raw_sha256']==sha(res['text']) and receipt['wire_response_sha256']==sha(row['raw']) and receipt['request_sha256']==row['request']==expected_request,'E_STORED_RECEIPT_DRIFT');return res,receipt

def run(ctx,ledger,auth,*,root,strategy='A0',refinement=False,post=None,live=None,recheck=lambda:None,resume_cycle=None,reuse_author=False,mode=None):
    require(post is not None or live is not None,'E_LIVE_RUNTIME_NOT_ENABLED')
    t,p,e=quality.context_parts(ctx)
    require(type(auth) is EAuthorization and auth.workspace==t['key']['workspace_id'] and auth.source_set_sha256==e['source_set_sha256'],'E_CONTEXT_AUTH_MISMATCH')
    roles=dict(auth.role_providers);author_provider=roles.get('AUTHOR');evaluator_provider=roles.get('EVALUATOR_PRIMARY')
    mode=mode or ('DUAL' if 'EVALUATOR_SECONDARY' in roles else SINGLE)
    secondary_provider=roles.get('EVALUATOR_SECONDARY');refiner_provider=roles.get('REFINER',author_provider)
    author,caps=plan(ctx,strategy=strategy,refinement=refinement,author_provider=author_provider,evaluator_provider=evaluator_provider,mode=mode,secondary_provider=secondary_provider,refiner_provider=refiner_provider)
    expected={'AUTHOR':author_provider,'EVALUATOR_PRIMARY':evaluator_provider}
    if mode=='DUAL':expected['EVALUATOR_SECONDARY']=secondary_provider
    if refinement:expected.update(REFINER=refiner_provider,REEVAL_PRIMARY=evaluator_provider)
    if refinement and mode=='DUAL':expected['REEVAL_SECONDARY']=secondary_provider
    require(dict(auth.role_providers)==expected,'E_ROLE_PLAN_MISMATCH')
    # Roles are bound to distinct exact routes; no silent fallback.
    cycle=digest({'authorization':auth.binding_sha256,'workspace':auth.workspace,'context':sha(ctx.common),'strategy':strategy,'refinement':refinement,'caps':caps})
    # Replaying a reconciled receipt is not a new grant. Expiry is enforced by
    # dispatch for every unsent stage, including a resumed stage. A completely
    # received cycle may reconstruct its lost projection after expiry.
    if not any(row['cycle']==cycle for row in ledger.view()['attempts']):
        for role,provider in expected.items():auth.check(role,provider)
    if resume_cycle is None:
        scoped=live.limited_authority(auth) if live is not None and hasattr(live,'limited_authority') else None
        ledger.reserve(cycle,auth.binding_sha256,caps,limited_authority=scoped)
        if scoped and scoped.get('token_scope_snapshot'):
            ledger.checkpoint(cycle,'TECHNICAL_TOKEN_SCOPE',scoped['token_scope_snapshot'])
    else:
        # Recover the exact old reservation and candidate, never start a new
        # author call. Original caps used the v1.2.4 two-dollar input ceiling.
        require(author_provider=='openai' and evaluator_provider=='anthropic','E_LEGACY_RESUME_ROLE_DRIFT')
        old_caps={'AUTHOR':2*author.upper()+10*AUTHOR_CAP,'EVALUATOR_PRIMARY':2*MAX_INPUT+10*EVAL_CAP}
        if refinement:old_caps.update(REFINER=2*MAX_INPUT+10*REFINE_CAP,REEVAL_PRIMARY=2*MAX_INPUT+10*EVAL_CAP)
        original=digest({'authorization':auth.binding_sha256,'workspace':auth.workspace,'context':sha(ctx.common),'strategy':strategy,'refinement':refinement,'caps':old_caps})
        require(resume_cycle==original,'E_RESUME_CYCLE_DRIFT');cycle=original
        rows={x['role']:x for x in ledger.view(cycle)['attempts']}
        require({k:v['cap_micro_usd'] for k,v in rows.items()}==old_caps and rows['AUTHOR']['status'] in ('SETTLED','BOUNDED') and rows['EVALUATOR_PRIMARY']['status']=='RESERVED','E_RESUME_LEDGER_STATE')
    ledger.pin_job(cycle,{'workspace':auth.workspace,'authorization_sha256':auth.binding_sha256,'source_set_sha256':auth.source_set_sha256,'context_sha256':sha(ctx.common),'profile_version':p.get('profile_version'),'rubric_version':p['rubric_version'],'mode':mode,'strategy':strategy,'refinement':refinement})
    def call(req):
        old=_result(ledger,cycle,req.role,request_fingerprint(req,auth))
        if old is not None:return old
        require((resume_cycle is None and not reuse_author) or req.role!='AUTHOR','E_RESUME_NEVER_AUTHOR')
        recheck();return ModelAdapterRouter.generate_authoring_e(req,auth,ledger,cycle,root=root,post=post,live=live)
    raw,report,child,delta=b'',None,None,None
    result={'cycle':cycle,'mode':mode,'strategy':strategy,'status':'REVIEW_REQUIRED','owner_approved':False,'professional_full_acceptance':False,'source_write_allowed':False,'test_transport':post is not None}
    try:
        a,ar=call(author);raw=a['text'];result['author_receipt']=ar
        q=quality.q1_e(raw,ctx,completed=a['complete'],root=root);result['q1']=q
        ledger.checkpoint(cycle,'Q1',q)
        if not q['eligible_for_q2']:
            if ar['cost_micro_usd'] is not None: ledger.release_unused(cycle)
            return result|{'status':('TEST_ONLY_Q1_BLOCK' if post is not None else 'Q1_BLOCK'),'raw':raw.decode(errors='replace'),'budget':ledger.view(cycle)}
        if ar['cost_micro_usd'] is None and not (resume_cycle is not None and ledger.read_attempt(cycle,'AUTHOR')['status']=='BOUNDED'):
            return result|{'status':'E_BILLING_RECONCILIATION_REQUIRED','raw':raw.decode(errors='replace'),'budget':ledger.view(cycle)}
        def evaluate(candidate,role):
            packet,req=quality.evaluation_request(candidate,ctx,cycle=cycle,role=role,provider=roles[role],auth=auth,stored_request=ledger.read_attempt(cycle,role)['request'])
            resp,rr=call(req);result.setdefault('evaluation_receipts',{})[role]=rr
            require(resp['complete'],'E_Q2_INCOMPLETE');validated=quality.validate_e(candidate,packet,resp['text'])
            ledger.checkpoint(cycle,('CHILD_Q2_' if role.startswith('REEVAL') else 'Q2_')+role.rsplit('_',1)[1],validated)
            return validated,rr
        def evaluate_round(candidate,prefix):
            reports={};receipts={}
            for suffix in (('PRIMARY','SECONDARY') if mode=='DUAL' else ('PRIMARY',)):
                role=prefix+'_'+suffix
                rep,rec=evaluate(candidate,role);reports['EVALUATOR_'+suffix]=rep;receipts[role]=rec
                # Preserve a valid first report if the second fails/restarts.
                result.setdefault('reports',{})[role]=rep
            return reports,receipts
        reports,receipts=evaluate_round(raw,'EVALUATOR');report=reports['EVALUATOR_PRIMARY'];qr=receipts['EVALUATOR_PRIMARY'];result['q2_receipt']=qr;result['q2']=report
        verdict=quality.adjudicate_e(q,reports,p['rubric_slots'],mode=mode,material_slots=p['rubric_slots']);result['adjudication']=verdict;result['status']=verdict['status']
        ledger.checkpoint(cycle,'ADJUDICATION',verdict)
        if any(r['cost_micro_usd'] is None for r in receipts.values()):
            result['status']='E_BILLING_RECONCILIATION_REQUIRED'
            return result|{'raw':raw.decode(errors='replace'),'budget':ledger.view(cycle)}
        if ar['cost_micro_usd'] is None:
            result['status']='E_BILLING_RECONCILIATION_REQUIRED'
            return result|{'raw':raw.decode(errors='replace'),'budget':ledger.view(cycle)}
        targets=list({r['quote']:r for rep in reports.values() for r in quality.refinement_targets(rep)}.values())
        # Full-document reevaluation is the conservative default; no reuse of
        # earlier scores on new bytes. Only content findings with exact anchors.
        has_critical=any(r['severity']=='CRITICAL' for rep in reports.values() for r in rep['rows'])
        if refinement and targets and not has_critical and not verdict['thresholds_satisfied'] and all(r in ('HIGH_CRITICAL_UNRESOLVED','MEAN_BELOW_4','INDIVIDUAL_BELOW_3','MATERIAL_BELOW_4','MEDIUM_REVIEW_REQUIRED','DUAL_DISCREPANCY_RECONCILIATION_REQUIRED') for r in verdict['reasons']):
            req=ERequest('REFINER',refiner_provider,quality.REFINE_SYSTEM,canonical({'raw':raw.decode(),'targets':targets,'sources':e['sources']}).decode(),REFINE_CAP,e['source_set_sha256'])
            rr,rrc=call(req);result['refiner_receipt']=rrc;require(rr['complete'],'E_REFINEMENT_INCOMPLETE');require(rrc['cost_micro_usd'] is not None,'E_REFINEMENT_BILLING_UNKNOWN')
            child,delta=quality.apply_refinement(raw,rr['text'],targets);result['delta']=delta;result['child']=child.decode()
            ledger.checkpoint(cycle,'REFINEMENT_DELTA',delta)
            qchild=quality.q1_e(child,ctx,completed=True,root=root);result['child_q1']=qchild
            ledger.checkpoint(cycle,'CHILD_Q1',qchild)
            require(qchild['eligible_for_q2'],'E_CHILD_Q1_BLOCK')
            child_reports,child_receipts=evaluate_round(child,'REEVAL');result['child_q2']=child_reports['EVALUATOR_PRIMARY'];result['reeval_receipt']=child_receipts['REEVAL_PRIMARY']
            verdict=quality.adjudicate_e(qchild,child_reports,p['rubric_slots'],mode=mode,material_slots=p['rubric_slots']);result['child_adjudication']=verdict;result['status']=verdict['status'] if all(r['cost_micro_usd'] is not None for r in child_receipts.values()) else 'E_BILLING_RECONCILIATION_REQUIRED'
            ledger.checkpoint(cycle,'CHILD_ADJUDICATION',verdict)
        ledger.release_unused(cycle)
    except (ValueError,KeyError,TypeError,UnicodeError) as exc:
        # Unknown/intent holds are not released; no retry and no promotion.
        result['status']='E_REVIEW_OR_RECONCILIATION_REQUIRED'
        import re
        result['diagnostic']=str(exc) if re.fullmatch(r'E_[A-Z0-9_]{1,100}',str(exc)) else type(exc).__name__
    result.update(raw=raw.decode(errors='replace'),budget=ledger.view(cycle))
    if post is not None:result['status']='TEST_ONLY_'+result['status']
    return result


def readiness_projection():
    """Static server-authoritative capability state, no grant or secret access."""
    return {'status':'MODEL_REQUIRED','mode':SINGLE,'author':'',
            'evaluator':'','initial_candidates':1,
            'network_enabled':False,'allowed_actions':[],
            'budget_status':'NO_LIVE_RESERVATION','professional_verified':False,
            'next_action':'Integrar autoridad de fuentes y S01 en runtime E; no se ha habilitado la ejecución externa.'}
