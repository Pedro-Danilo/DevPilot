"""I04 pure D contract ports under PRODUCT candidate_quality; not a second store.
Only internal server fixture data is accepted. No approval, writer, real judge or
provider transport is introduced. Candidate and receipt bytes are preserved.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from uuid import uuid4
import re
import secrets
import difflib
from devpilot_core.generation.contracts import (ArtifactCandidateEnvelope, CandidateOrigin,
    CandidateOriginKind, CandidateLineage, CandidateStatus, LineageReason, GenerationProvenance,
    ProviderClass, canonical_sha256)
from devpilot_core.modeling.authoring_d import AuthoringRequestD, RouteBindingD
from devpilot_core.modeling.router import ModelAdapterRouter
from devpilot_core.policy.authoring_budget import require, sha, digest, canonical, hash_valid, DeferredSlotD, ROLES
from devpilot_core.rag.authoring_context import AuthoringContext, check_parity
from devpilot_core.validation.authoring_identity import strict_json
from devpilot_core.policy import SecretGuard, PromptInjectionGuard, ToolInjectionGuard
from devpilot_core.validators.artifact import extract_headings, normalize_heading
from devpilot_core.policy.authoring_eco import plan_d, threshold_preview

RULE_VERSION='IE-I04-D/1.0.0'
LEAK=re.compile(r'(?i)\b(?:model[_ -]?id|model[_ -]?digest|provider|strategy|treatment|arm)\s*[:=]|\b(?:openai|anthropic|claude|gemma3|qwen3)\b|(?<!\w)(?:B0-H|A0-R|A0|B1)(?!\w)')
SEVERITIES={'NONE','LOW','MEDIUM','HIGH','CRITICAL'}
JUDGES=('EVALUATOR_PRIMARY','EVALUATOR_SECONDARY')

@dataclass(frozen=True)
class RawCandidateD:
    envelope: ArtifactCandidateEnvelope
    raw: bytes
    physical_sha256: str
    common_context_sha256: str
    source_set_sha256: str
    profile_version: str
    rubric_version: str
    finish_reason: str
    capture_status: str
    attempt_id: str
    author_ref: str
    parent_raw_sha256: str|None=None
    route_sha256: str|None=None
    def verify(self):
        require(type(self.raw) is bytes and sha(self.raw)==self.physical_sha256 and
                self.envelope.payload==self.raw.decode('utf-8') and self.envelope.content_integrity_ok(), 'RAW_INTEGRITY_BLOCK')
        require(self.envelope.request_id==self.attempt_id and self.envelope.origin.actor_id==self.author_ref and
                self.envelope.provenance.context_ref==self.common_context_sha256 and
                self.envelope.provenance.profile_ref==self.profile_version and
                self.envelope.provenance.evidence_refs==(self.physical_sha256,self.source_set_sha256,self.rubric_version) and
                self.envelope.status==(CandidateStatus.GENERATED if self.capture_status=='CAPTURED_COMPLETE' else CandidateStatus.PARSE_BLOCKED), 'RAW_BINDING_BLOCK')
        if self.route_sha256 is not None:
            require(hash_valid(self.route_sha256) and self.envelope.origin.kind==CandidateOriginKind.PROVIDER and self.envelope.origin.model_id!='mock', 'RAW_ROUTE_BINDING_BLOCK')
        if self.capture_status=='CAPTURED_COMPLETE':
            require((self.envelope.origin.kind==CandidateOriginKind.PROVIDER and self.finish_reason=='MOCK_COMPLETE') or (self.envelope.origin.kind==CandidateOriginKind.HUMAN_AUTHORED and self.finish_reason in ('MANUAL_COMPLETE','IMPORT_COMPLETE')),'RAW_INCOMPLETE')
        return self

@dataclass(frozen=True)
class PhysicalSpan:
    start: int
    end: int
    quote: str
    def verify(self,raw):
        require(type(self.start) is int and type(self.end) is int and 0<=self.start<self.end<=len(raw) and isinstance(self.quote,str) and self.quote.strip() and raw[self.start:self.end]==self.quote.encode('utf-8'),'SPAN_INVALID')
        return self

@dataclass(frozen=True)
class IntentWitnessD:
    candidate_sha256: str
    context_sha256: str
    rule_version: str
    semantic_type: str
    status: str
    span: PhysicalSpan
    reason: str
    # This is a synthetic fixture witness, never an inferred professional verdict.
    scope: str='SYNTHETIC_D_ONLY'

@dataclass(frozen=True)
class CoverageWitnessD:
    obligation_id: str
    facet_id: str
    candidate_sha256: str
    span: PhysicalSpan
    source_id: str
    source_span: PhysicalSpan
    reason: str
    scope: str='SYNTHETIC_D_ONLY'


def _context(ctx):
    check_parity(ctx); d=strict_json(ctx.common)
    require(ctx.status=='PASS_CONTEXT_D_MOCK_ONLY' and ctx.live_source_consumption is False and ctx.egress_allowed is False and ctx.writer_allowed is False,'D_SCOPE_REQUIRED')
    return d['TaskBrief'],d['profile'],d['EvidencePack']


def _bind_context(c,ctx):
    c.verify(); t,p,e=_context(ctx)
    require(c.common_context_sha256==sha(ctx.common) and c.source_set_sha256==e['source_set_sha256'] and c.profile_version==p['profile_version'] and c.rubric_version==p['rubric_version'] and c.envelope.artifact_type==t['artifact_type'],'CANDIDATE_CONTEXT_MISMATCH')
    return t,p,e


def capture_raw(ctx,request,receipt,*,author_ref,parent=None):
    """No coercion/truncation. No candidate if no bytes were returned."""
    t,p,e=_context(ctx);require(type(request) is AuthoringRequestD and request.role in {'AUTHOR','REFINER'} and isinstance(author_ref,str) and bool(author_ref.strip()),'AUTHOR_SCOPE_REQUIRED')
    require(request.workspace_id==t['key']['workspace_id'] and request.artifact_id==t['key']['artifact_id'] and request.profile_version==p['profile_version'] and request.source_set_sha256==e['source_set_sha256'],'AUTHOR_CONTEXT_MISMATCH')
    require(receipt.get('request_sha256')==request.request_sha256 and receipt.get('payload_sha256')==sha(request.payload) and receipt.get('role')==request.role and receipt.get('attempt_id')==request.attempt_id and receipt.get('transport')=='NO_HTTP' and receipt.get('retry_allowed') is False,'RAW_RECEIPT_MISMATCH')
    if request.role=='AUTHOR':
        plan=ctx.a0 if request.plan_arm=='A0' else ctx.b0
        require(request.plan_arm in ('A0','B0-H') and request.plan_sha256==plan.prompt_sha256 and request.system==plan.system and request.user==plan.user and request.common_context_sha256==sha(ctx.common) and parent is None and t['document_intent']=='CREATE_NEW_DOCUMENT','AUTHOR_PLAN_MISMATCH')
    else:
        require(parent is not None and t['document_intent']=='REFINE_EXISTING_DOCUMENT' and t['parent_candidate_hash']==parent.physical_sha256,'REFINE_PARENT_REQUIRED')
        parent.verify(); require(parent.capture_status=='CAPTURED_COMPLETE' and parent.envelope.artifact_type==t['artifact_type'] and parent.source_set_sha256==request.source_set_sha256,'REFINE_PARENT_REQUIRED')
    route=None
    if 'route_binding' in receipt or 'route_sha256' in receipt:
        try: route=RouteBindingD(**receipt['route_binding'])
        except (KeyError,TypeError,ValueError): require(False,'RAW_ROUTE_BINDING_BLOCK')
        require(route.sha256==receipt.get('route_sha256') and route.request_sha256==request.request_sha256 and route.role==request.role and route.profile_version==request.profile_version and route.access_route_id=='mock' and route.eligible_for_d and not route.eligible_for_professional,'RAW_ROUTE_BINDING_BLOCK')
        if receipt.get('capture_trusted_adapter') is True and receipt.get('status')=='MOCK_COMPLETED_NOT_QUALITY':
            result=receipt.get('result');require(result is not None and result.model==route.model_id and result.provider=='mock' and not result.external_api_used and result.content.encode('utf-8')==receipt.get('raw_bytes'),'RAW_ROUTE_BINDING_BLOCK')
    raw=receipt.get('raw_bytes')
    if raw is None:
        require(receipt.get('response_sha256') is None and receipt.get('status')!='MOCK_COMPLETED_NOT_QUALITY','RAW_RECEIPT_MISMATCH');return None
    require(type(raw) is bytes and sha(raw)==receipt.get('response_sha256'),'RAW_RECEIPT_MISMATCH')
    text=raw.decode('utf-8');cid='d-'+uuid4().hex;complete=(receipt.get('status')=='MOCK_COMPLETED_NOT_QUALITY' and receipt.get('capture_status')=='CAPTURED_COMPLETE' and receipt.get('capture_trusted_adapter') is True and receipt.get('finish_reason')=='MOCK_COMPLETE')
    version=1 if parent is None else parent.envelope.version+1
    lineage=CandidateLineage(cid if parent is None else parent.envelope.lineage.root_candidate_id,None if parent is None else parent.envelope.candidate_id,None if parent is None else parent.envelope.version,LineageReason.INITIAL_GENERATION if parent is None else LineageReason.REGENERATION,author_ref)
    env=ArtifactCandidateEnvelope(ArtifactCandidateEnvelope.SCHEMA_ID,cid,version,t['artifact_type'],text,CandidateOrigin(CandidateOriginKind.PROVIDER,ProviderClass.DETERMINISTIC,route.provider_id if route else 'mock',route.model_id if route else 'mock',author_ref),request.attempt_id,request.request_sha256,canonical_sha256(text),GenerationProvenance(prompt_ref=sha(request.payload),profile_ref=p['profile_version'],context_ref=sha(ctx.common),network_used=False,external_api_used=False,cost_usd=0,evidence_refs=(sha(raw),e['source_set_sha256'],p['rubric_version'])),lineage,CandidateStatus.GENERATED if complete else CandidateStatus.PARSE_BLOCKED)
    return RawCandidateD(env,raw,sha(raw),sha(ctx.common),e['source_set_sha256'],p['profile_version'],p['rubric_version'],receipt['finish_reason'],'CAPTURED_COMPLETE' if complete else 'CAPTURED_INCOMPLETE',request.attempt_id,author_ref,None if parent is None else parent.physical_sha256,route.sha256 if route else None).verify()


def capture_manual_d(ctx,raw,*,author_ref,origin_mode,attempt_id,parent=None,enabled=False):
    """Internal D manual/import candidate; no model provenance or prompt invented."""
    require(enabled is True and type(raw) is bytes and isinstance(author_ref,str) and author_ref.strip() and isinstance(attempt_id,str) and attempt_id.strip() and origin_mode in ('MANUAL','IMPORT'),'MANUAL_SCOPE_REQUIRED')
    t,p,e=_context(ctx);text=raw.decode('utf-8');cid='d-'+uuid4().hex
    if t['document_intent']=='REFINE_EXISTING_DOCUMENT':
        require(parent is not None and t['parent_candidate_hash']==parent.physical_sha256,'REFINE_PARENT_REQUIRED');parent.verify();require(parent.envelope.artifact_type==t['artifact_type'] and parent.source_set_sha256==e['source_set_sha256'],'REFINE_PARENT_REQUIRED')
    else:require(t['document_intent']=='CREATE_NEW_DOCUMENT' and parent is None,'MANUAL_INTENT_INVALID')
    lineage=CandidateLineage(cid if parent is None else parent.envelope.lineage.root_candidate_id,None if parent is None else parent.envelope.candidate_id,None if parent is None else parent.envelope.version,LineageReason.INITIAL_GENERATION if parent is None else LineageReason.HUMAN_EDIT,author_ref)
    env=ArtifactCandidateEnvelope(ArtifactCandidateEnvelope.SCHEMA_ID,cid,1 if parent is None else parent.envelope.version+1,t['artifact_type'],text,CandidateOrigin(CandidateOriginKind.HUMAN_AUTHORED,actor_id=author_ref),attempt_id,digest({'context':sha(ctx.common),'raw_sha256':sha(raw),'origin':origin_mode,'attempt_id':attempt_id}),canonical_sha256(text),GenerationProvenance(profile_ref=p['profile_version'],context_ref=sha(ctx.common),evidence_refs=(sha(raw),e['source_set_sha256'],p['rubric_version'])),lineage,CandidateStatus.GENERATED)
    return RawCandidateD(env,raw,sha(raw),sha(ctx.common),e['source_set_sha256'],p['profile_version'],p['rubric_version'],origin_mode+'_COMPLETE','CAPTURED_COMPLETE',attempt_id,author_ref,None if parent is None else parent.physical_sha256).verify()


def generate_candidate(ctx,router,request,binding,ledger,permit,policy,*,author_ref,enabled=False):
    require(enabled is True and request.role=='AUTHOR','AUTHORING_D_FLAG_OFF')
    # Preflight context and request BEFORE consuming permit. No direct adapter path.
    t,p,e=_context(ctx);plan=ctx.a0 if request.plan_arm=='A0' else ctx.b0
    require(request.plan_arm in ('A0','B0-H') and request.plan_sha256==plan.prompt_sha256 and request.system==plan.system and request.user==plan.user and request.common_context_sha256==sha(ctx.common) and request.workspace_id==t['key']['workspace_id'] and request.artifact_id==t['key']['artifact_id'] and request.profile_version==p['profile_version'] and request.source_set_sha256==e['source_set_sha256'] and t['document_intent']=='CREATE_NEW_DOCUMENT' and bool(author_ref.strip()),'AUTHOR_PLAN_MISMATCH')
    receipt=ModelAdapterRouter.generate_authoring_d(router,request,binding,ledger,permit,policy)
    return capture_raw(ctx,request,receipt,author_ref=author_ref),receipt


def _guards(text):
    return all(g.scan_text(text,subject='authoring-quality:D').effect.value!='block' for g in (SecretGuard(),PromptInjectionGuard(),ToolInjectionGuard()))


def q1(c,ctx,*,intent=None,coverage=()):
    t,p,e=_bind_context(c,ctx);text=c.raw.decode('utf-8');sources={x['meta']['source_id']:x['literal_source_data'].encode('utf-8') for x in e['sources']}
    findings=[]
    def issue(code,severity,reason):findings.append({'code':code,'severity':severity,'reason':reason,'rule_version':RULE_VERSION,'rule_id':'ARTIFACT_INTENT_CHECK:'+p['profile_id']+':'+p['profile_version'] if code.startswith(('INTENT','WRONG_ARTIFACT')) else code})
    from .authoring_q1_objective import objective_findings
    for code,severity,reason in objective_findings(c.raw,completed=c.capture_status=='CAPTURED_COMPLETE',headings=p['required_headings'],sources=sources):
        issue(code,severity,reason)
    # Preserve D's existing fail-closed guard boundary; review-only signals
    # never authorize model dispatch or a lifecycle transition.
    if not _guards(text) and not any(f['code']=='UNSAFE_OUTPUT' for f in findings):
        issue('UNSAFE_OUTPUT','HIGH','Known guard violation')
    intent_status='REVIEW_REQUIRED';intent_data=None
    if type(intent) is IntentWitnessD:
        require(intent.scope=='SYNTHETIC_D_ONLY' and intent.candidate_sha256==c.physical_sha256 and intent.context_sha256==sha(ctx.common) and intent.rule_version==RULE_VERSION and intent.semantic_type==t['artifact_type'] and intent.status in ('AUTHORING_PASS','WRONG_ARTIFACT_TYPE','REVIEW_REQUIRED') and bool(intent.reason.strip()),'INTENT_WITNESS_INVALID');intent.span.verify(c.raw)
        intent_status=intent.status;intent_data=asdict(intent)
    if intent_status=='WRONG_ARTIFACT_TYPE':issue('WRONG_ARTIFACT_TYPE','HIGH','Synthetic typed adverse witness')
    elif intent_status!='AUTHORING_PASS':issue('INTENT_UNRESOLVED','MEDIUM','Missing/ambiguous typed witness')
    expected={(f['obligation_id'],f['facet_id']) for f in t['facets']};seen=set();coverage_data=[]
    for w in coverage:
        require(type(w) is CoverageWitnessD and w.scope=='SYNTHETIC_D_ONLY' and w.candidate_sha256==c.physical_sha256 and w.source_id in sources and bool(w.reason.strip()),'COVERAGE_WITNESS_INVALID');key=(w.obligation_id,w.facet_id)
        require(key in expected and key not in seen,'COVERAGE_WITNESS_INVALID');w.span.verify(c.raw);w.source_span.verify(sources[w.source_id]);seen.add(key);coverage_data.append(asdict(w))
    if seen!=expected:issue('COVERAGE_UNRESOLVED','MEDIUM','Missing bound witnesses; semantic coverage not established')
    state='BLOCK' if any(f['severity'] in ('HIGH','CRITICAL') for f in findings) else 'REVIEW_REQUIRED' if findings else 'Q1_PASS_OBJECTIVE_ONLY'
    return {'schema':RULE_VERSION,'candidate_sha256':c.physical_sha256,'context_sha256':sha(ctx.common),'status':state,'intent_status':intent_status,'intent_rule_id':'ARTIFACT_INTENT_CHECK:'+p['profile_id']+':'+p['profile_version'],'intent':intent_data,'coverage':coverage_data,'findings':findings,'eligible_for_q2':state=='Q1_PASS_OBJECTIVE_ONLY','semantic_quality_verified':False,'scope':'SYNTHETIC_D_ONLY','owner_approved':False}

@dataclass(frozen=True)
class ReviewerD:
    role:str
    actor_ref:str
    session_ref:str
    exposed_to_author_or_peer:bool=False

@dataclass(frozen=True)
class BlindPacketD:
    public: bytes
    private: bytes
    def checked(self,c,ctx,reviewer):
        t,p,e=_bind_context(c,ctx);pub=strict_json(self.public);priv=strict_json(self.private)
        require(priv['candidate_sha256']==c.physical_sha256 and priv['context_sha256']==sha(ctx.common) and priv['reviewer']==asdict(reviewer) and priv['packet_sha256']==sha(self.public),'BLIND_MAP_MISMATCH')
        require(pub=={'alias':pub['alias'],'commitment':digest({'salt':priv['salt'],'raw_sha256':c.physical_sha256,'context':sha(ctx.common),'rubric':p['rubric_version'],'alias':pub['alias']}),'raw':c.raw.decode(),'artifact_type':t['artifact_type'],'rubric_version':p['rubric_version'],'rubric_slots':p['rubric_slots'],'rubric_anchors':p['rubric_anchors'],'sources':[{'id':x['meta']['source_id'],'text':x['literal_source_data']} for x in e['sources']]},'BLIND_MAP_MISMATCH')
        require(not LEAK.search(c.raw.decode()) and not any(LEAK.search(x['id']) or LEAK.search(x['text']) for x in pub['sources']),'BLIND_IDENTITY_LEAK')
        return pub,priv


def blind_packets(c,ctx,q,reviewers,*,q2_mode='DUAL'):
    roles=plan_d(q2_mode).roles
    t,p,e=_bind_context(c,ctx);require(type(q) is dict and q.get('candidate_sha256')==c.physical_sha256 and q.get('context_sha256')==sha(ctx.common) and q.get('status')=='Q1_PASS_OBJECTIVE_ONLY' and q.get('intent_status')=='AUTHORING_PASS' and not q.get('findings'),'Q1_NOT_ELIGIBLE')
    try:
        iw=dict(q['intent']);iw['span']=PhysicalSpan(**iw['span']);intent=IntentWitnessD(**iw);cw=[]
        for w in q['coverage']:
            v=dict(w);v['span']=PhysicalSpan(**v['span']);v['source_span']=PhysicalSpan(**v['source_span']);cw.append(CoverageWitnessD(**v))
        require(q1(c,ctx,intent=intent,coverage=cw)==q,'Q1_NOT_ELIGIBLE')
    except (KeyError,TypeError,ValueError):require(False,'Q1_NOT_ELIGIBLE')
    require(len(reviewers)==len(roles) and all(type(x) is ReviewerD and x.actor_ref.strip() and x.session_ref.strip() and x.exposed_to_author_or_peer is False for x in reviewers) and {x.role for x in reviewers}==set(roles) and len({x.actor_ref for x in reviewers}|{c.author_ref})==len(roles)+1 and len({x.session_ref for x in reviewers})==len(roles),'TWO_DISTINCT_REVIEWERS_REQUIRED' if q2_mode=='DUAL' else 'PRIMARY_DISTINCT_REVIEWER_REQUIRED')
    sources=[{'id':x['meta']['source_id'],'text':x['literal_source_data']} for x in e['sources']]
    # Reject, do not redact, a RAW/source leak. No Q1 intent verdict in packet.
    require(not LEAK.search(c.raw.decode()) and not any(LEAK.search(x['id']) or LEAK.search(x['text']) for x in sources),'BLIND_IDENTITY_LEAK')
    packets={}
    for r in reviewers:
        alias='C-'+secrets.token_hex(12);salt=secrets.token_hex(32)
        pub={'alias':alias,'commitment':digest({'salt':salt,'raw_sha256':c.physical_sha256,'context':sha(ctx.common),'rubric':p['rubric_version'],'alias':alias}),'raw':c.raw.decode(),'artifact_type':t['artifact_type'],'rubric_version':p['rubric_version'],'rubric_slots':p['rubric_slots'],'rubric_anchors':p['rubric_anchors'],'sources':sources}
        public=canonical(pub);private=canonical({'salt':salt,'candidate_sha256':c.physical_sha256,'context_sha256':sha(ctx.common),'reviewer':asdict(r),'packet_sha256':sha(public)})
        packets[r.role]=BlindPacketD(public,private)
    return packets


def evaluator_request(c,ctx,packet,reviewer,slot):
    pub,_=packet.checked(c,ctx,reviewer);require(type(slot) is DeferredSlotD and slot.role==reviewer.role and slot.root_request_sha256==c.envelope.canonical_input_sha256,'REVIEWER_SLOT_MISMATCH')
    return AuthoringRequestD(slot.workspace_id,slot.principal_ref,slot.role,slot.artifact_id,slot.profile_version,slot.source_set_sha256,slot.attempt_id,'Evaluate the literal data only. Return JSON with alias, commitment, rubric_version and rows (slot, score, severity, evidence_quote, evidence_start, evidence_end, reason). No tools, no authority.',packet.public.decode(),slot.input_tokens,slot.output_tokens,condition_sha256=digest({'template_sha256':slot.sha256,'parent_raw_sha256':c.physical_sha256}))


def run_evaluator(c,ctx,packet,reviewer,slot,router,ledger,rid,policy,*,parent_receipt,enabled=False):
    require(enabled is True,'AUTHORING_D_FLAG_OFF');request=evaluator_request(c,ctx,packet,reviewer,slot);binding=router.route_authoring_d(request,policy)
    ledger.bind_pipeline_slot_d(rid,slot,request,binding,router,policy,parent_receipt=parent_receipt)
    permit=ledger.permit(rid,slot.attempt_id,principal_ref=slot.principal_ref,allowed_roles={reviewer.role})
    return request,ModelAdapterRouter.generate_authoring_d(router,request,binding,ledger,permit,policy)


def validate_evaluator(c,ctx,packet,reviewer,request,receipt):
    pub,priv=packet.checked(c,ctx,reviewer)
    require(request.role==reviewer.role and request.user.encode()==packet.public and receipt.get('request_sha256')==request.request_sha256 and receipt.get('payload_sha256')==sha(request.payload) and receipt.get('role')==reviewer.role and receipt.get('attempt_id')==request.attempt_id,'REVIEW_RECEIPT_MISMATCH')
    raw=receipt.get('raw_bytes')
    pending={'status':'Q2_PENDING','candidate_sha256':c.physical_sha256,'packet_sha256':sha(packet.public),'reviewer':asdict(reviewer),'raw_response_sha256':sha(raw) if type(raw) is bytes else None,'raw_response':raw,'professional_verified':False,'rows':[]}
    if type(raw) is not bytes or sha(raw)!=receipt.get('response_sha256') or receipt.get('status')!='MOCK_COMPLETED_NOT_QUALITY' or receipt.get('capture_status')!='CAPTURED_COMPLETE' or receipt.get('capture_trusted_adapter') is not True or receipt.get('finish_reason')!='MOCK_COMPLETE' or receipt.get('transport')!='NO_HTTP':return pending
    try:
        d=strict_json(raw);require(set(d)=={'alias','commitment','rubric_version','rows'} and d['alias']==pub['alias'] and d['commitment']==pub['commitment'] and d['rubric_version']==pub['rubric_version'] and type(d['rows']) is list,'Q2_LEDGER_INVALID')
        seen=set()
        for r in d['rows']:
            require(type(r) is dict and set(r)=={'slot','score','severity','evidence_quote','evidence_start','evidence_end','reason'} and r['slot'] in pub['rubric_slots'] and r['slot'] not in seen and type(r['score']) is int and 0<=r['score']<=5 and r['severity'] in SEVERITIES and isinstance(r['reason'],str) and bool(r['reason'].strip()) and _guards(r['reason']),'Q2_LEDGER_INVALID')
            PhysicalSpan(r['evidence_start'],r['evidence_end'],r['evidence_quote']).verify(c.raw);seen.add(r['slot'])
        require(seen==set(pub['rubric_slots']),'Q2_MISSING_ROWS')
    except (ValueError,TypeError,KeyError,UnicodeError):return pending
    return pending|{'status':'D_ROWS_PHYSICALLY_VALIDATED','rows':d['rows'],'semantic_pertinence_verified':False}


def reconcile(c,ctx,packets,reviewers,reports,*,q2_mode='DUAL'):
    roles=plan_d(q2_mode).roles
    _bind_context(c,ctx);require(len(reviewers)==len(roles) and {r.role for r in reviewers}==set(roles) and set(packets)==set(roles) and set(reports)<=set(roles) and len({r.actor_ref for r in reviewers}|{c.author_ref})==len(roles)+1 and len({r.session_ref for r in reviewers})==len(roles) and all(not r.exposed_to_author_or_peer for r in reviewers),'TWO_DISTINCT_REVIEWERS_REQUIRED' if q2_mode=='DUAL' else 'PRIMARY_DISTINCT_REVIEWER_REQUIRED')
    result={'status':'Q2_PENDING','d_status':'Q2_PENDING','candidate_sha256':c.physical_sha256,'professional_verified':False,'owner_approved':False,'unblinded':False,'discrepancies':[]}
    if q2_mode!='DUAL':result['q2_mode']=q2_mode
    if set(reports)!=set(roles):return result
    by={}
    for r in reviewers:
        pub,_=packets[r.role].checked(c,ctx,r);rep=reports[r.role];require(rep['candidate_sha256']==c.physical_sha256 and rep['packet_sha256']==sha(packets[r.role].public) and rep['reviewer']==asdict(r),'REVIEW_RECEIPT_MISMATCH')
        if rep['status']!='D_ROWS_PHYSICALLY_VALIDATED':return result
        # Reports must retain original raw response. Reparse to reject modified rows.
        raw=rep['raw_response'];d=strict_json(raw);require(sha(raw)==rep['raw_response_sha256'] and d['rows']==rep['rows'] and d['alias']==pub['alias'] and d['commitment']==pub['commitment'] and d['rubric_version']==pub['rubric_version'],'REVIEW_RECEIPT_MISMATCH')
        require(len(rep['rows'])==len(pub['rubric_slots']) and {x['slot'] for x in rep['rows']}==set(pub['rubric_slots']),'Q2_MISSING_ROWS')
        for row in rep['rows']:
            require(type(row['score']) is int and 0<=row['score']<=5 and row['severity'] in SEVERITIES,'Q2_LEDGER_INVALID');PhysicalSpan(row['evidence_start'],row['evidence_end'],row['evidence_quote']).verify(c.raw)
        by[r.role]={row['slot']:row for row in rep['rows']}
    if len(roles)==1:
        # Single is not reconciliation and does not manufacture a second report.
        rows=list(by[roles[0]].values())
        result['d_status']='BLOCK_MATERIAL' if any(x['severity'] in {'HIGH','CRITICAL'} for x in rows) else 'D_SINGLE_PHYSICAL_ONLY'
        result['packet_hashes']={roles[0]:sha(packets[roles[0]].public)}
        # No professional material-criteria set exists yet. All slots are
        # deliberately treated as material for this conservative D preview.
        slots=tuple(by[roles[0]])
        result['threshold_preview']=threshold_preview(rows,slots,slots)
        return result
    for slot in sorted(by[JUDGES[0]]):
        a,b=by[JUDGES[0]][slot],by[JUDGES[1]][slot]
        if a['severity'] in {'HIGH','CRITICAL'} or b['severity'] in {'HIGH','CRITICAL'}:result['discrepancies'].append({'slot':slot,'reason':'MATERIAL_UNRESOLVED'})
        elif abs(a['score']-b['score'])>=2:result['discrepancies'].append({'slot':slot,'reason':'SCORE_DISAGREEMENT'})
    result['d_status']='BLOCK_MATERIAL' if any(x['reason']=='MATERIAL_UNRESOLVED' for x in result['discrepancies']) else 'ADJUDICATION_PENDING' if result['discrepancies'] else 'D_RECONCILED_PHYSICAL_ONLY'
    result['packet_hashes']={r:sha(packets[r].public) for r in JUDGES}
    return result


def unblind_d(c,ctx,packets,reviewers,reports,*,owner_permission=False):
    # Compute again, not caller-supplied report status. Never unblind unresolved.
    q=reconcile(c,ctx,packets,reviewers,reports);require(owner_permission is True and q['d_status']=='D_RECONCILED_PHYSICAL_ONLY','UNBLIND_DENIED')
    for role in JUDGES:
        rep=reports[role]; ws=[]
        for w in rep.get('synthetic_semantic_witnesses',[]):
            ws.append(SemanticSlotWitnessD(w['candidate_sha256'],w['packet_sha256'],w['response_sha256'],w['slot'],PhysicalSpan(**w['span']),w['rationale'],w['scope']))
        check_semantic_fixture(c,packets[role],rep,ws)
    return {'scope':'SYNTHETIC_D_ONLY','candidate_sha256':c.physical_sha256,'private_maps':{r:strict_json(packets[r].private) for r in JUDGES},'owner_approved':False,'professional_verified':False}


def fidelity(c,rendered,*,owner_edited=False,required_literal_spans=()):
    c.verify();require(type(rendered) is bytes and type(owner_edited) is bool,'FIDELITY_INPUT_INVALID');same=rendered==c.raw;lost=[]
    for span in required_literal_spans:
        require(type(span) is PhysicalSpan,'FIDELITY_INPUT_INVALID');span.verify(c.raw)
        if span.quote.encode() not in rendered:lost.append(asdict(span))
    # Only a declared literal invariant may yield a deterministic loss finding.
    # All other changed representations need semantic review, never a heuristic PASS.
    return {'check':'POST_OWNER_REVIEW' if owner_edited else 'FIDELITY_RAW_RENDER','raw_sha256':c.physical_sha256,'output_sha256':sha(rendered),'status':'FIDELITY_BLOCK' if lost else 'PASS_PHYSICAL_IDENTITY_ONLY' if same else 'REVIEW_REQUIRED','lost_required_literal_spans':lost,'semantic_equivalence_verified':False,'previous_q2_reusable':False,'owner_approved':False}

@dataclass(frozen=True)
class SemanticSlotWitnessD:
    """Explicit test witness: no claim that a real reviewer understood a passage."""
    candidate_sha256:str
    packet_sha256:str
    response_sha256:str
    slot:str
    span:PhysicalSpan
    rationale:str
    scope:str='SYNTHETIC_D_ONLY'


def check_semantic_fixture(c,packet,report,witnesses):
    c.verify();pub=strict_json(packet.public)
    require(report.get('status')=='D_ROWS_PHYSICALLY_VALIDATED' and report.get('candidate_sha256')==c.physical_sha256 and report.get('packet_sha256')==sha(packet.public) and type(report.get('raw_response')) is bytes and sha(report['raw_response'])==report.get('raw_response_sha256'),'Q2_LEDGER_INVALID')
    by={x['slot']:x for x in report['rows']};seen=set();ws=[]
    for w in witnesses:
        require(type(w) is SemanticSlotWitnessD and w.scope=='SYNTHETIC_D_ONLY' and w.candidate_sha256==c.physical_sha256 and w.packet_sha256==sha(packet.public) and w.response_sha256==report['raw_response_sha256'] and w.slot in by and w.slot not in seen and bool(w.rationale.strip()),'SEMANTIC_WITNESS_INVALID')
        row=by[w.slot];require((w.span.start,w.span.end,w.span.quote)==(row['evidence_start'],row['evidence_end'],row['evidence_quote']),'SEMANTIC_WITNESS_INVALID');w.span.verify(c.raw);seen.add(w.slot);ws.append(asdict(w))
    require(seen==set(pub['rubric_slots']),'SEMANTIC_WITNESS_MISSING')
    return report|{'synthetic_semantic_witnesses':ws,'semantic_pertinence_verified':False}


def authorize_refine_request(ctx,parent,critique,*,parent_context,parent_packets,parent_reviewers,parent_reports,principal_ref,attempt_id,arm,round_limit,enabled=False):
    """Prepare an exact, finite new request; no permission or mutation granted.

    Fresh reservation (root REFINER + two deferred evaluators) is mandatory.
    This method does not call a model or transfer the previous verdict.
    """
    require(enabled is True and type(round_limit) is int and 1<=round_limit<=2 and parent.envelope.version<=round_limit,'REFINEMENT_CAP_OR_PERMISSION')
    parent.verify();t,p,e=_context(ctx)
    require(t['document_intent']=='REFINE_EXISTING_DOCUMENT' and t['parent_candidate_hash']==parent.physical_sha256 and t['artifact_type']==parent.envelope.artifact_type and e['source_set_sha256']==parent.source_set_sha256 and parent.capture_status=='CAPTURED_COMPLETE','REFINE_PARENT_REQUIRED')
    require(critique==reconcile(parent,parent_context,parent_packets,parent_reviewers,parent_reports),'REFINEMENT_CRITIQUE_REQUIRED')
    require(type(critique) is dict and critique.get('candidate_sha256')==parent.physical_sha256 and critique.get('status')=='Q2_PENDING' and critique.get('professional_verified') is False and isinstance(critique.get('discrepancies'),list) and bool(critique['discrepancies']),'REFINEMENT_CRITIQUE_REQUIRED')
    require(arm in ('A0','B0-H'),'AUTHOR_PLAN_MISMATCH');plan=ctx.a0 if arm=='A0' else ctx.b0
    correction=canonical({'parent_raw':parent.raw.decode(),'parent_raw_sha256':parent.physical_sha256,'critique':critique['discrepancies'],'round_limit':round_limit})
    user=plan.user+'\n<REFINEMENT_LITERAL_DATA>\n'+correction.decode()+'\n</REFINEMENT_LITERAL_DATA>\n'
    req=AuthoringRequestD(t['key']['workspace_id'],principal_ref,'REFINER',t['key']['artifact_id'],p['profile_version'],e['source_set_sha256'],attempt_id,plan.system,user,plan.budget.max_estimated_input_tokens,plan.budget.max_output_tokens,max_prompt_bytes=plan.budget.max_prompt_bytes,condition_sha256=digest({'parent':parent.physical_sha256,'critique':digest(critique),'round_limit':round_limit,'context':sha(ctx.common)}))
    req.validate();return req


def refine_candidate(ctx,parent,critique,router,request,binding,ledger,permit,policy,*,parent_context,parent_packets,parent_reviewers,parent_reports,author_ref,arm,round_limit,enabled=False):
    expected=authorize_refine_request(ctx,parent,critique,parent_context=parent_context,parent_packets=parent_packets,parent_reviewers=parent_reviewers,parent_reports=parent_reports,principal_ref=request.principal_ref,attempt_id=request.attempt_id,arm=arm,round_limit=round_limit,enabled=enabled)
    require(expected==request and bool(author_ref.strip()),'REFINEMENT_REQUEST_MISMATCH')
    receipt=ModelAdapterRouter.generate_authoring_d(router,request,binding,ledger,permit,policy)
    child=capture_raw(ctx,request,receipt,author_ref=author_ref,parent=parent)
    # Return exact child and diff only. No inherited score, no approval.
    diff=None if child is None else ''.join(difflib.unified_diff(parent.raw.decode().splitlines(keepends=True),child.raw.decode().splitlines(keepends=True),fromfile='parent',tofile='child'))
    return child,receipt,{'parent_sha256':parent.physical_sha256,'child_sha256':child.physical_sha256 if child else None,'diff':diff,'status':'NEW_Q1_Q2_REQUIRED' if child and child.capture_status=='CAPTURED_COMPLETE' and child.physical_sha256!=parent.physical_sha256 else 'REFINEMENT_STOP','old_q2_reusable':False,'owner_approved':False}
