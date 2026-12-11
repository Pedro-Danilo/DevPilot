"""I05 composition of PRODUCT D ports. No store, provider, writer or approval.

Internal server-side test/engineering entry only. A D review is a *proposal*,
not the legacy approval-bound review record. Real state and permissions remain
with the existing services. All bytes/receipts stay in the private caller scope.
"""
from dataclasses import dataclass
from devpilot_core.application import authoring_quality_d as quality
from devpilot_core.modeling.authoring_d import AuthoringRequestD, RouteBindingD, attempt_plan
from devpilot_core.policy.authoring_budget import (
    require, sha, digest, canonical, hash_valid, DeferredSlotD, JointAuthoringBudget,
)
from devpilot_core.observability.tracing import TraceContext, SpanStatus
from devpilot_core.application.artifact_lifecycle_service import ArtifactLifecycleService, ArtifactState
from devpilot_core.rag.authoring_context import check_parity
from devpilot_core.policy.authoring_eco import plan_d

VERSION='IE-I05-D/1.0.0'
JUDGES=quality.JUDGES


def _bound_receipt(request, receipt, ledger, rid):
    """Check actual reservation and complete RAW recorded at adapter boundary.

    Hashes are integrity bindings, not signatures or proof of independent judges.
    The ledger is the trusted in-process PRODUCT instance, not a caller JSON map.
    """
    require(type(ledger) is JointAuthoringBudget and type(request) is AuthoringRequestD and type(receipt) is dict,'EVIDENCE_INCOMPLETE')
    request.validate()
    try:
        route=RouteBindingD(**receipt['route_binding'])
        snap=ledger.snapshot(rid)
        rows=[x for x in snap['attempts'] if x['attempt_id']==request.attempt_id]
        require(len(rows)==1,'EVIDENCE_INCOMPLETE');row=rows[0]
        raw=receipt['raw_bytes'];sim=receipt.get('simulated_tokens')
        require(route.sha256==receipt['route_sha256']==row['route_sha256'] and route.request_sha256==row['request_sha256']==receipt['request_sha256']==request.request_sha256 and route.role==row['role']==receipt['role']==request.role and route.profile_version==request.profile_version and route.policy_sha256==snap['policy_sha256'] and hash_valid(route.catalog_sha256) and route.access_route_id=='mock' and route.eligible_for_d and not route.eligible_for_professional,'RECEIPT_ROUTE_BLOCK')
        require(receipt['reservation_id']==rid and receipt['attempt_id']==request.attempt_id and receipt['payload_sha256']==sha(request.payload) and receipt['transport']=='NO_HTTP' and receipt['retry_allowed'] is False and receipt['usage_real']=='UNKNOWN' and ledger.workspace_id==request.workspace_id,'RECEIPT_SCOPE_BLOCK')
        require(type(raw) is bytes and sha(raw)==receipt['response_sha256']==row['complete_raw_sha256'] and receipt['capture_status']=='CAPTURED_COMPLETE' and receipt['capture_trusted_adapter'] is True and receipt['finish_reason']=='MOCK_COMPLETE' and receipt['status']=='MOCK_COMPLETED_NOT_QUALITY' and row['state']=='SETTLED','RECEIPT_INCOMPLETE')
        result=receipt['result'];require(result.model==route.model_id and result.provider=='mock' and result.ok and not result.external_api_used and result.content.encode('utf-8')==raw,'RECEIPT_ROUTE_BLOCK')
        require(type(sim) is int and sim==row['settled_simulated_tokens'] and row['settled_simulated_usd'] in ('0','0.0') and receipt['external_charge_usd']=='0','EVIDENCE_INCOMPLETE')
    except (KeyError,TypeError,AttributeError):require(False,'EVIDENCE_INCOMPLETE')
    return {'role':request.role,'attempt_sha256':digest(request.attempt_id),'request_sha256':request.request_sha256,'route_sha256':route.sha256,'payload_sha256':sha(request.payload),'raw_sha256':sha(raw),'catalog_sha256':route.catalog_sha256,'policy_sha256':route.policy_sha256,'model_identity_sha256':digest({'provider':route.provider_id,'model':route.model_id,'adapter':route.gateway_adapter_id,'auth':route.auth_adapter_id}),'usage_real':'UNKNOWN','simulated_tokens':sim,'external_charge_usd':'0','transport':'NO_HTTP'}


@dataclass(frozen=True)
class RoundD:
    candidate: object
    request: AuthoringRequestD
    receipt: dict
    slots: tuple
    reservation_id: str
    envelope_sha256: str|None
    q2_mode: str='DUAL'
    # No storage/approval methods; private in-process evidence only.


def begin_round(ctx,router,ledger,policy,request,slots,*,key,expires_at,author_ref,enabled=False,before_dispatch=None,q2_mode='DUAL'):
    roles=plan_d(q2_mode).roles
    require(enabled is True,'AUTHORING_D_FLAG_OFF')
    check_parity(ctx);require(type(ledger) is JointAuthoringBudget and type(request) is AuthoringRequestD and request.role=='AUTHOR' and request.plan_arm in ('A0','B0-H'),'D_SCOPE_REQUIRED')
    t,p,e=quality._context(ctx);plan=ctx.a0 if request.plan_arm=='A0' else ctx.b0
    require(request.plan_sha256==plan.prompt_sha256 and request.system==plan.system and request.user==plan.user and request.common_context_sha256==sha(ctx.common) and request.workspace_id==t['key']['workspace_id'] and request.artifact_id==t['key']['artifact_id'] and request.profile_version==p['profile_version'] and request.source_set_sha256==e['source_set_sha256'] and t['document_intent']=='CREATE_NEW_DOCUMENT' and isinstance(author_ref,str) and author_ref.strip(),'AUTHOR_PLAN_MISMATCH')
    slots=tuple(slots);require(len(slots)==len(roles) and all(type(s) is DeferredSlotD for s in slots) and {s.role for s in slots}==set(roles),'TWO_DISTINCT_REVIEWERS_REQUIRED')
    # Both alternative plans and the evaluator caps must fit the SAME selected
    # catalog before an author permit is issued. No automatic larger catalog.
    from dataclasses import replace
    other=ctx.b0 if request.plan_arm=='A0' else ctx.a0
    other_request=AuthoringRequestD.from_prompt_plan(other,workspace_id=request.workspace_id,principal_ref=request.principal_ref,role='AUTHOR',artifact_id=request.artifact_id,profile_version=request.profile_version,attempt_id=request.attempt_id)
    router.route_authoring_d(other_request,policy)
    binding=router.route_authoring_d(request,policy)
    route=router.catalog.access_route(binding.access_route_id)
    model=next((x for x in router.catalog.payload['models'] if x['model_id']==route.model_id),{})
    window=model.get('context_window',{}).get('tokens')
    require(ledger.workspace_id==request.workspace_id and ledger.policy_sha256==binding.policy_sha256,'PIPELINE_SCOPE_MISMATCH')
    for slot in slots:
        slot.validate();require(slot.input_tokens+slot.output_tokens<=window,'CONTEXT_WINDOW_EXCEEDED')
        require((slot.artifact_id,slot.profile_version,slot.source_set_sha256)==(request.artifact_id,request.profile_version,request.source_set_sha256),'PIPELINE_SCOPE_MISMATCH')
    rid=ledger.reserve_pipeline_d(key=key,principal_ref=request.principal_ref,root_attempt=attempt_plan(request,binding),deferred_slots=slots,expires_at=expires_at,q2_mode=q2_mode)
    permit=ledger.permit(rid,request.attempt_id,principal_ref=request.principal_ref,allowed_roles={'AUTHOR'})
    try:
        if before_dispatch is not None:
            before_dispatch(ledger.snapshot(rid))
        c,receipt=quality.generate_candidate(ctx,router,request,binding,ledger,permit,policy,author_ref=author_ref,enabled=True)
    except Exception:
        ledger.cancel(rid);raise
    if c is None or c.capture_status!='CAPTURED_COMPLETE':ledger.cancel(rid)
    else:_bound_receipt(request,receipt,ledger,rid)
    return RoundD(c,request,receipt,slots,rid,None if c is None else digest(c.envelope.to_dict()),q2_mode)


def _verify_round(ctx,round_,ledger):
    require(type(round_) is RoundD and type(round_.candidate) is quality.RawCandidateD,'RECEIPT_INCOMPLETE')
    roles=plan_d(round_.q2_mode).roles
    snap=ledger.snapshot(round_.reservation_id)
    require(snap['q2_mode']==round_.q2_mode and {x['role'] for x in snap['attempts']}==set(roles)|{'AUTHOR'} and len(round_.slots)==len(roles) and {s.role for s in round_.slots}==set(roles),'Q2_MODE_BINDING_MISMATCH')
    c=round_.candidate;quality._bind_context(c,ctx)
    require(round_.envelope_sha256==digest(c.envelope.to_dict()),'CANDIDATE_RECEIPT_MISMATCH')
    evidence=_bound_receipt(round_.request,round_.receipt,ledger,round_.reservation_id)
    route=RouteBindingD(**round_.receipt['route_binding'])
    require(c.capture_status=='CAPTURED_COMPLETE' and c.physical_sha256==evidence['raw_sha256'] and c.envelope.canonical_input_sha256==evidence['request_sha256'] and c.route_sha256==evidence['route_sha256'] and c.envelope.origin.model_id==route.model_id and c.envelope.origin.provider_id==route.provider_id and c.envelope.provenance.prompt_ref==evidence['payload_sha256'],'CANDIDATE_RECEIPT_MISMATCH')
    return c,evidence


def evaluate_round(ctx,round_,router,ledger,policy,*,intent,coverage,reviewers,enabled=False):
    require(enabled is True,'AUTHORING_D_FLAG_OFF');c,_=_verify_round(ctx,round_,ledger)
    q=quality.q1(c,ctx,intent=intent,coverage=coverage)
    if not q['eligible_for_q2']:
        ledger.cancel(round_.reservation_id)
        return {'q1':q,'packets':{},'evaluations':{},'q2':{'status':'Q2_PENDING','d_status':'Q1_NOT_ELIGIBLE','professional_verified':False,'owner_approved':False}}
    reviewers=tuple(reviewers)
    try:packets=quality.blind_packets(c,ctx,q,reviewers,q2_mode=round_.q2_mode)
    except Exception:
        ledger.cancel(round_.reservation_id);raise
    slots={s.role:s for s in round_.slots};evaluations={};reports={}
    for reviewer in reviewers:
        try:
            req,receipt=quality.run_evaluator(c,ctx,packets[reviewer.role],reviewer,slots[reviewer.role],router,ledger,round_.reservation_id,policy,parent_receipt=round_.receipt,enabled=True)
            report=quality.validate_evaluator(c,ctx,packets[reviewer.role],reviewer,req,receipt)
            evaluations[reviewer.role]=(req,receipt);reports[reviewer.role]=report
            # Do not make a second call after an incomplete first response.
            if receipt.get('status')!='MOCK_COMPLETED_NOT_QUALITY':break
        except Exception:
            ledger.cancel(round_.reservation_id);raise
    ledger.cancel(round_.reservation_id)
    return {'q1':q,'packets':packets,'evaluations':evaluations,'q2':quality.reconcile(c,ctx,packets,reviewers,reports,q2_mode=round_.q2_mode)}


def review_proposal(ctx,round_,evaluated,ledger,*,intent,coverage,reviewers,rendered,owner_bytes,current_candidate_sha256,current_candidate_id,lifecycle,lifecycle_policy_sha256,enabled=False):
    """IF19 non-executable review packet. Never invoke material review/freeze.

    Source of truth is the exact private round and live D ledger, not supplied
    status labels. A changed render or Owner edit cannot inherit evidence.
    """
    require(enabled is True,'AUTHORING_D_FLAG_OFF');c,author=_verify_round(ctx,round_,ledger)
    require(current_candidate_sha256==c.physical_sha256 and current_candidate_id==c.envelope.candidate_id,'STALE_REVIEW_BLOCK')
    require(type(lifecycle) is ArtifactLifecycleService and hash_valid(lifecycle_policy_sha256),'LIFECYCLE_POLICY_REQUIRED')
    require(sha(lifecycle.resolved_policy_path.read_bytes())==lifecycle_policy_sha256,'LIFECYCLE_POLICY_STALE')
    lifecycle_policy=lifecycle.policy()
    require(sha(lifecycle.resolved_policy_path.read_bytes())==lifecycle_policy_sha256,'LIFECYCLE_POLICY_STALE')
    freeze_rule=next((r for r in lifecycle_policy['transitions'] if r['from']==ArtifactState.APPROVED.value and r['to']==ArtifactState.FROZEN.value),None)
    require(freeze_rule is not None and freeze_rule['mode']=='actor' and freeze_rule['requires_reviewer'] is True,'LIFECYCLE_RULE_REQUIRED')
    q1=quality.q1(c,ctx,intent=intent,coverage=coverage);require(q1==evaluated.get('q1'),'REVIEW_EVIDENCE_MISMATCH')
    packets=evaluated.get('packets',{});evaluations=evaluated.get('evaluations',{});receipts=[author];reports={}
    reviewers=tuple(reviewers)
    if q1['eligible_for_q2']:
        roles=plan_d(round_.q2_mode).roles
        require(set(packets)==set(roles) and set(evaluations)==set(roles),'Q2_PENDING')
        slots={s.role:s for s in round_.slots}
        for r in reviewers:
            req,receipt=evaluations[r.role]
            require(req==quality.evaluator_request(c,ctx,packets[r.role],r,slots[r.role]),'REVIEW_RECEIPT_MISMATCH')
            receipts.append(_bound_receipt(req,receipt,ledger,round_.reservation_id));reports[r.role]=quality.validate_evaluator(c,ctx,packets[r.role],r,req,receipt)
        q2=quality.reconcile(c,ctx,packets,reviewers,reports,q2_mode=round_.q2_mode)
    else:
        require(not packets and not evaluations,'Q1_NOT_ELIGIBLE');q2={'status':'Q2_PENDING','d_status':'Q1_NOT_ELIGIBLE','professional_verified':False,'owner_approved':False}
    require(q2==evaluated.get('q2'),'REVIEW_EVIDENCE_MISMATCH')
    spans=tuple(quality.PhysicalSpan(**x['span']) for x in q1['coverage'])
    render=quality.fidelity(c,rendered,required_literal_spans=spans)
    post=quality.fidelity(c,owner_bytes,owner_edited=True,required_literal_spans=spans) if owner_bytes is not None else None
    trace=TraceContext.start(command='authoring D review')
    # Only digests and fixed enum/numeric fields pass to TraceStore-compatible spans.
    safe={'schema':VERSION,'candidate_sha256':c.physical_sha256,'candidate_identity_sha256':digest(c.envelope.candidate_id),'lineage_sha256':digest(c.envelope.lineage.to_dict()),'context_sha256':sha(ctx.common),'source_set_sha256':c.source_set_sha256,'reservation_sha256':digest(round_.reservation_id),'receipts':receipts,'q1_status':q1['status'],'intent_status':q1['intent_status'],'q2_status':q2['status'],'q2_d_status':q2['d_status'],'render_sha256':render['output_sha256'],'post_owner_sha256':None if post is None else post['output_sha256'],'usage_real':'UNKNOWN','owner_approved':False,'promotion_allowed':False,'q1_sha256':digest(q1),'q2_sha256':digest(q2),'envelope_sha256':round_.envelope_sha256,'lifecycle_policy_sha256':lifecycle_policy_sha256}
    span=trace.child_span(name='Authoring D review proposal',span_type='authoring.d.review',payload=safe).finish(status=SpanStatus.OK if q1['status']=='Q1_PASS_OBJECTIVE_ONLY' else SpanStatus.BLOCK)
    private={'raw':c.raw,'rendered':rendered,'owner_bytes':owner_bytes,'q1':q1,'q2':q2,'fidelity':render,'post_owner':post,'candidate':c.envelope,'evaluation_reports':reports,'blind_maps':{k:v.private for k,v in packets.items()}}
    return {'schema':VERSION,'status':'REVIEW_REQUIRED' if q1['status']!='BLOCK' and q2['d_status']!='BLOCK_MATERIAL' and render['status']!='FIDELITY_BLOCK' and (post is None or post['status']!='FIDELITY_BLOCK') else 'BLOCK','private_evidence':private,'sanitized_evidence':safe,'trace':trace,'span':span,'freeze_proposal':{'status':'DEFERRED_NO_EXECUTABLE_PLAN','candidate_sha256':c.physical_sha256,'candidate_id':c.envelope.candidate_id,'lifecycle_policy_sha256':lifecycle_policy_sha256,'required_canonical_transition':freeze_rule,'review_evidence_sha256':digest(safe),'review_id':None,'plan_id':None,'plan_hash':None,'execution_id':None,'approval_id':None,'authority':'ArtifactReviewApplicationService / ArtifactLifecycleService / ApprovalService / WorkspaceEditExecutionApplicationService','owner_approved':False,'frozen':False},'candidate_store':'DEFER_NOT_ENABLED','source_write_allowed':False,'professional_verified':False}
