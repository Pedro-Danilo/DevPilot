"""INT03-I02 staging-only lifecycle over canonical PreCode/Review/UOC005.

This vertical is an exact synthetic fixture, not a professional evaluation.
The authenticated Owner explicitly accepts the revised bytes and separately
approves the immutable plan. I01's checkpoint is never changed. No new store.
"""
from __future__ import annotations
from dataclasses import asdict
import json, os, time
from contextvars import ContextVar
from contextlib import contextmanager
from devpilot_core.approval.models import is_expired
from pathlib import Path
from copy import deepcopy
from devpilot_core.policy.authoring_budget import digest,sha,require,canonical
from devpilot_core.validation.authoring_identity import strict_json,_physical_d_path
from devpilot_core.cli_models import CommandResult, ExitCode, Finding, Severity
from . import authoring_runtime_d as rt
from .authoring_review_checkpoint_d import _verified_candidate
from .authoring_quality_d import (RawCandidateD, PhysicalSpan, IntentWitnessD,CoverageWitnessD,
    ReviewerD, BlindPacketD, RULE_VERSION, capture_manual_d,q1,blind_packets,reconcile,fidelity,check_semantic_fixture,SemanticSlotWitnessD)
from .frozen_successor import FrozenSuccessorPlanner,DependencyNode,DependencyEdge
from .governed_jobs import governed_file_lock
from devpilot_core.generation.contracts import ArtifactCandidateEnvelope
from devpilot_core.modeling.authoring_d import select_d

FLAG='DEVPILOT_IE_I02_ACT_SHA256'
DEST='docs/00_product/product_vision.md'
SUCCESSOR='docs/00_product/product_vision_v2.md'
STAGE='product-vision'
ZERO='0'*64
_EFFECT=ContextVar('i02_effect',default=None)

@contextmanager
def effect(kind,row,actor):
    token=_EFFECT.set((kind,row['plan_id'],row['plan_hash'],row['approval_id'],row['review_id'],row['execution_id'],actor))
    try:yield
    finally:_EFFECT.reset(token)



def enabled(): return bool(os.environ.get(FLAG))


def fixture_text():
    c=rt.CLAUSES
    return ('---\ndoc_id: "IE_PV_LIBRARY_D"\ntitle: "Product Vision - Biblioteca vecinal D"\nstatus: "draft"\nversion: "0.1.0"\nowner: "Owner"\nupdated: "2026-12-04"\n---\n\n# Product Vision\n\n'
            '## Resumen ejecutivo\n\nEnsayo sintético D de ciclo de vida, no evidencia de calidad profesional.\n\n'+c['target_beneficiaries']+'\n\n'
            '## Problema\n\n'+c['problem_definition']+'\n\n'+c['user_needs']+'\n\n'
            '## Visión\n\n'+c['value_proposition']+'\n\n'+c['business_objectives']+'\n\n'
            '## MVP\n\n'+c['business_constraints']+'\n\n'+c['privacy_and_safety']+'\n\n'
            '## Indicadores\n\n'+c['success_measures']+'\n\n'
            '## Preguntas abiertas y fuentes\n\n'+c['assumptions_unknowns']+'\n\n'+c['source_traceability']+'\n')


def fixture_sha(): return sha(fixture_text().encode())


def act_for(root,*,i01_sha,expires_at):
    """Operator/test fixture construction only; not called by HTTP routes."""
    return {'contract':'IE-INT03-I02-D-LIFECYCLE/1','root':str(root),'workspace_root':str(root.parent/'w'/rt.WORKSPACE),
            'workspace_id':rt.WORKSPACE,'actor':'local-owner','i01_sha256':i01_sha,'expires_at':expires_at,
            'source_sha256':sha(rt._read(root.parent/'w'/rt.WORKSPACE/'README.md')),
            'bootstrap_sha256':sha(rt._read(root.parent/'w'/rt.WORKSPACE/'.devpilot/bootstrap-execution.json')),
            'lifecycle_policy_sha256':sha(rt._read(__import__('devpilot_core.application.artifact_lifecycle_service',fromlist=['ArtifactLifecycleService']).ArtifactLifecycleService(root).resolved_policy_path)),
            'target':DEST,'pre_sha256':ZERO,'revision_sha256':fixture_sha(),'successor_path':SUCCESSOR,
            'effect_cap':1,'route':'D_SYNTHETIC_LIFECYCLE_ONLY','professional':False,'external_http':False}


def act(root):
    require(enabled() and rt.enabled() and root.name=='s','I02_ACT_REQUIRED')
    raw=rt._read(root.parent/'c/I02_RUNTIME_ACT.json',65536); a=strict_json(raw)
    require(sha(raw)==os.environ.get(FLAG) and rt._act_time_valid(a['expires_at'],sha(raw),'i02_sha256'),'I02_ACT_EXPIRED_OR_DRIFT')
    expected=act_for(root,i01_sha=os.environ[rt.FLAG],expires_at=a['expires_at'])
    require(a==expected,'I02_ACT_SOURCE_OR_SCOPE_DRIFT')
    old=rt._read(root.parent/'c/I01_RUNTIME_ACT.json',65536); require(sha(old)==a['i01_sha256'],'I02_I01_ACT_DRIFT')
    old=strict_json(old)
    require(old['root']==str(root) and old['workspace_id']==rt.WORKSPACE and a['expires_at']<=old['expires_at'],'I02_ACT_SCOPE')
    for path,h in old['authority_pins'].items():require(sha(rt._read(root/path))==h,'I02_AUTHORITY_DRIFT')
    require(sha(rt._read(root/'docs/validation/artifact_profiles.json'))==old['profile_sha256'],'I02_PROFILE_DRIFT')
    return a,sha(raw)


def _span(raw,quote):
    b=quote.encode();require(raw.count(b)==1,'I02_FIXTURE_SPAN');i=raw.index(b);return PhysicalSpan(i,i+len(b),quote)


def _fixture_quality(child,ctx,*,saved_packets=None):
    """The reports are predetermined D assertions, NOT real model receipts."""
    raw=child.raw; require(raw==fixture_text().encode(),'I02_FIXTURE_CONTENT')
    src=strict_json(ctx.common)['EvidencePack']['sources'][0]['literal_source_data'].encode()
    iw=IntentWitnessD(child.physical_sha256,sha(ctx.common),RULE_VERSION,STAGE,'AUTHORING_PASS',_span(raw,'# Product Vision\n'),'Preregistered exact D fixture only')
    coverage=[CoverageWitnessD(k,'primary',child.physical_sha256,_span(raw,v),'project-intake',_span(src,v),'Exact fixture clause, not professional judgment') for k,v in rt.CLAUSES.items()]
    q=q1(child,ctx,intent=iw,coverage=coverage);require(q['status']=='Q1_PASS_OBJECTIVE_ONLY','I02_FIXTURE_Q1_BLOCK')
    reviewers=(ReviewerD('EVALUATOR_PRIMARY','fixture-rater-1','fixture-session-1'),ReviewerD('EVALUATOR_SECONDARY','fixture-rater-2','fixture-session-2'))
    packets=blind_packets(child,ctx,q,reviewers) if saved_packets is None else {k:BlindPacketD(v['public'].encode(),v['private'].encode()) for k,v in saved_packets.items()}
    reports={};serialized={}
    for r in reviewers:
        packet=packets[r.role];pub,_=packet.checked(child,ctx,r); rows=[]
        for slot in pub['rubric_slots']:
            span=_span(raw,rt.CLAUSES[slot]);rows.append({'slot':slot,'score':3,'severity':'NONE','evidence_quote':span.quote,'evidence_start':span.start,'evidence_end':span.end,'reason':'Preregistered synthetic clause check; no professional score'})
        response=canonical({'alias':pub['alias'],'commitment':pub['commitment'],'rubric_version':pub['rubric_version'],'rows':rows})
        report={'status':'D_ROWS_PHYSICALLY_VALIDATED','candidate_sha256':child.physical_sha256,'packet_sha256':sha(packet.public),'reviewer':asdict(r),'raw_response_sha256':sha(response),'raw_response':response,'professional_verified':False,'rows':rows}
        witnesses=[SemanticSlotWitnessD(child.physical_sha256,sha(packet.public),sha(response),x['slot'],_span(raw,rt.CLAUSES[x['slot']]),'D fixture literal correspondence only') for x in rows]
        reports[r.role]=check_semantic_fixture(child,packet,report,witnesses)
        serialized[r.role]={'public':packet.public.decode(),'private':packet.private.decode(),'response':response.decode(),'semantic_witnesses':reports[r.role]['synthetic_semantic_witnesses']}
    q2=reconcile(child,ctx,packets,reviewers,reports);require(q2['d_status']=='D_RECONCILED_PHYSICAL_ONLY' and q2['status']=='Q2_PENDING' and not q2['owner_approved'],'I02_FIXTURE_Q2_BLOCK')
    return {'q1':q,'q2':q2,'packets':serialized,'evaluator_execution':'NONE_PREREGISTERED_SYNTHETIC_ROWS','professional_verified':False}


def _parent(service,principal,session,job_id,revision):
    prepared=rt._prepare(service,principal,session);a,h,ctx,router,policy,_,req,_=prepared
    row=service.governed_jobs.store.load(job_id);require(row['coordination']['revision']==revision,'I02_JOB_STALE')
    parent=_verified_candidate(record=row,context=ctx,request=req,route=select_d(router,req,policy),actor_id=principal.actor_id,act_sha256=h,enabled=True)
    revised_ctx=rt._prepare(service,principal,session,parent_hash=parent.physical_sha256)[2]
    return parent,revised_ctx,row['coordination']['checkpoint_sha256']


def _row(service):
    wizard=service.pre_code_wizard;p=wizard._state_path(rt.WORKSPACE)
    if p.exists() or p.is_symlink():
        state=strict_json(rt._read(p,8_000_000));require(state['schema_id']=='devpilot.gsdlc05e.pre_code_state.v1' and state['workspace_id']==rt.WORKSPACE,'I02_STATE_CORRUPT')
    else:state=wizard._load_state(rt.WORKSPACE)
    return wizard,state,state['stages'][STAGE]


def _target(root):
    p=root.parent/'w'/rt.WORKSPACE/DEST;_physical_d_path(p.parent)
    if p.exists() or p.is_symlink():_physical_d_path(p);require(p.is_file(),'I02_TARGET_TYPE')
    return p


def _evidence(row):
    d=row.get('derivation') or {};e=d.get('ie_i02');require(isinstance(e,dict) and d.get('ie_i02_sha256')==digest(e),'I02_EVIDENCE_DRIFT');return e


def _binding(service,principal,session,row,job_id,revision):
    a,h=act(service.root);e=_evidence(row);parent,ctx,cp=_parent(service,principal,session,job_id,revision)
    require(e['act_sha256']==h and e['job_id']==job_id and e['job_revision']==revision and e['checkpoint_sha256']==cp and e['parent_candidate_id']==parent.envelope.candidate_id and e['parent_raw_sha256']==parent.physical_sha256,'I02_BINDING_DRIFT')
    env=ArtifactCandidateEnvelope.from_dict(e['child_envelope']);raw=fixture_text().encode();
    child=RawCandidateD(env,raw,sha(raw),sha(ctx.common),parent.source_set_sha256,parent.profile_version,parent.rubric_version,'MANUAL_COMPLETE','CAPTURED_COMPLETE',env.request_id,principal.actor_id,parent.physical_sha256).verify()
    require(env.lineage.parent_candidate_id==parent.envelope.candidate_id and env.lineage.parent_version==parent.envelope.version and env.lineage.root_candidate_id==parent.envelope.lineage.root_candidate_id and env.version==parent.envelope.version+1 and env.lineage.reason.value=='human-edit','I02_LINEAGE_DRIFT')
    saved={k:{'public':v['public'],'private':v['private']} for k,v in e['quality']['packets'].items()}
    require(_fixture_quality(child,ctx,saved_packets=saved)==e['quality'] and e['post_owner']==fidelity(parent,raw,owner_edited=True) and e['render']==fidelity(child,raw),'I02_QUALITY_DRIFT')
    require(row.get('content_sha256')==a['revision_sha256'] and (row.get('content')==fixture_text() or (row.get('content') is None and row['status']=='FROZEN')),'I02_CONTENT_DRIFT')
    return e


def _review_plan(service,row,e):
    """Use the canonical persisted review, never a browser-supplied plan."""
    rid=row.get('review_id');require(isinstance(rid,str),'I03_REVIEW_ID_REQUIRED')
    path=service.artifact_reviews._record_path(rid);require(path is not None,'I03_REVIEW_PATH')
    record=strict_json(rt._read(path,8_000_000));plan=record.get('plan')
    require(record.get('review_id')==rid and record.get('workspace_id')==rt.WORKSPACE
            and record.get('relative_path')==DEST and record.get('content_sha256')==fixture_sha()
            and isinstance(plan,dict) and plan.get('plan_id')==row.get('plan_id')
            and plan.get('plan_hash')==row.get('plan_hash') and plan.get('workspace_id')==rt.WORKSPACE
            and plan.get('proposed_content')==fixture_text() and plan.get('document',{}).get('relative_path')==DEST
            and plan['document'].get('proposed_sha256')==fixture_sha()
            and plan['document'].get('document_sha_before')==ZERO
            and digest(plan)==e.get('review_plan_fingerprint'),'I03_REVIEW_PLAN_DRIFT')
    return record,plan


def _effect_observation(service,row,review,plan):
    """Read-only projection; physical bytes alone are not a receipt."""
    from .workspace_edit_execution_service import _id
    p=_target(service.root); current=sha(p.read_bytes()) if p.is_file() else ZERO
    approval=row.get('approval_id');eid=_id('uedit',f"{row['plan_id']}|{row['plan_hash']}|{approval}") if approval else None
    execution=service.workspace_edit_execution.get_execution(execution_id=eid) if eid else None
    if execution is not None and not execution.ok:
        summary=(execution.data or {}).get('summary') or {}
        if summary.get('status')=='APPLY_RESULT_UNCERTAIN':
            return 'BLOCK_APPLY_RESULT_UNCERTAIN', {'execution_id':eid,'observation':summary.get('observation'),'retry_allowed':False}
    # Also deny a new approval/plan for the same target when any prior intent is unresolved.
    writer=service.workspace_edit_execution; root=p.parents[2]
    control=writer._control_root(root)
    if control is None or writer._unresolved_intent(control,root,DEST):
        return 'BLOCK_APPLY_RESULT_UNCERTAIN', {'execution_id':eid,'observation':'TARGET_INTENT_UNRESOLVED','retry_allowed':False}
    if row['status']=='APPROVAL_REQUIRED':
        if current==ZERO and (execution is None or not execution.ok):return None,None
        # A completed write with an unadvanced wizard must be reconciled explicitly.
        return 'BLOCK_APPLY_RECONCILIATION_REQUIRED', {'execution_id':eid,'observation':'RECEIPT_OR_TARGET_ALREADY_PRESENT','retry_allowed':False}
    if row['status'] not in ('APPLIED','FROZEN'):return None,None
    exe=(execution.data or {}).get('execution',{}) if execution is not None and execution.ok else {}
    if (current!=fixture_sha() or eid!=row.get('execution_id') or exe.get('execution_id')!=eid
            or exe.get('status')!='applied' or exe.get('plan_id')!=row['plan_id'] or exe.get('plan_hash')!=row['plan_hash']
            or exe.get('approval_id')!=approval or exe.get('workspace_id')!=rt.WORKSPACE
            or exe.get('relative_path')!=DEST or exe.get('actor')!='local-owner'
            or exe.get('pre_sha256')!=ZERO or exe.get('post_sha256')!=current or exe.get('proposed_sha256')!=current
            or exe.get('post_validation',{}).get('status')!='PASS'):
        return 'BLOCK_EFFECT_DRIFT', {'execution_id':eid,'observation':'RECEIPT_OR_PHYSICAL_HASH_DRIFT','retry_allowed':False}
    if row['status']=='FROZEN':
        f=review.get('freeze_record') or {}
        if (review.get('status')!='FROZEN' or review.get('approval_valid') is not True or review.get('execution_id')!=eid
                or f.get('execution_id')!=eid or f.get('approval_id')!=approval or f.get('plan_hash')!=row['plan_hash']
                or f.get('approved_sha256')!=current or row.get('approved_sha256')!=current):
            return 'BLOCK_FROZEN_RECEIPT_DRIFT', {'execution_id':eid,'observation':'FREEZE_BINDING_DRIFT','retry_allowed':False}
    return None,None


def guard_writer(root,plan,approval_id,actor):
    """Additional staging material scope at the UNIQUE writer boundary."""
    require(not rt.observation_enabled(),'I03_OBSERVATION_MUTATION_DENIED')
    if not rt.enabled() and not enabled():return
    a,h=act(root); require(actor==a['actor'] and plan['workspace_id']==a['workspace_id'],'I02_EFFECT_SCOPE')
    # Canonical wizard state, not a new registry.
    from .pre_code_wizard_service import STORE_ROOT
    state=strict_json(rt._read(root/STORE_ROOT/rt.WORKSPACE/'state.json'));row=state['stages'][STAGE];e=_evidence(row)
    doc=plan['document'];require(e['act_sha256']==h and row['status'] in ('APPROVAL_REQUIRED','APPLIED') and row['approval_id']==approval_id and row['plan_id']==plan['plan_id'] and row['plan_hash']==plan['plan_hash'] and doc['relative_path']==DEST and doc['document_sha_before']==a['pre_sha256'] and doc['proposed_sha256']==a['revision_sha256'] and plan['proposed_content']==fixture_text(),'I02_EFFECT_BINDING')
    require(_EFFECT.get()==('apply',row['plan_id'],row['plan_hash'],row['approval_id'],row['review_id'],row['execution_id'],actor),'I02_DEDICATED_WRITER_REQUIRED')
    p=_target(root);require(not p.exists() or sha(p.read_bytes())==a['revision_sha256'],'I02_EFFECT_TARGET_DRIFT')


def guard_freeze(root,review_id,execution_id,actor):
    require(not rt.observation_enabled(),'I03_OBSERVATION_MUTATION_DENIED')
    if not rt.enabled() and not enabled():return
    act(root)
    from .pre_code_wizard_service import STORE_ROOT
    row=strict_json(rt._read(root/STORE_ROOT/rt.WORKSPACE/'state.json'))['stages'][STAGE]
    require(row['review_id']==review_id and row['execution_id']==execution_id and _EFFECT.get()==('freeze',row['plan_id'],row['plan_hash'],row['approval_id'],review_id,execution_id,actor),'I02_DEDICATED_FREEZE_REQUIRED')


def projection(service,principal,data):
    a,h=act(service.root);_,_,row=_row(service);status=row['status'];d={'status':status,'professional_verified':False,'fixture_sha256':a['revision_sha256'],'allowed_actions':[],'review_id':row.get('review_id'),'plan_id':row.get('plan_id'),'plan_hash':row.get('plan_hash'),'approval_id':row.get('approval_id'),'execution_id':row.get('execution_id'),'frozen_sha256':row.get('approved_sha256'),'diff':row.get('diff'),'fixture_text':fixture_text() if data.get('status')=='RAW_CAPTURED' and status=='MISSING' else None,'candidate_sha256':None,'successor':None}
    if data.get('status')!='RAW_CAPTURED' or data.get('review_d',{}).get('q1_status')=='NOT_VERIFIED':return d
    if status=='MISSING':d['allowed_actions']=['review_fixture'];return d
    e=_evidence(row);require(e['act_sha256']==h and e['job_id']==data['job']['job_id'] and e['parent_raw_sha256']==data['job']['raw_sha256'],'I02_STATE_DRIFT')
    d.update(candidate_sha256=row['content_sha256'],candidate_text=fixture_text(),parent_candidate_id=e['parent_candidate_id'],child_candidate_id=e['child_envelope']['candidate_id'],q1_status=e['quality']['q1']['status'],q2_status=e['quality']['q2']['status'],q2_d_status=e['quality']['q2']['d_status'],post_owner_status=e['post_owner']['status'],successor=e.get('successor'))
    try:
        review,exact=_review_plan(service,row,e)
        blocked,observation=_effect_observation(service,row,review,exact)
        if blocked:d.update(status=blocked,recovery=observation);return d
        if status=='APPROVAL_REQUIRED':service.workspace_edit_planning._restore_exact_artifact_plan(exact,expected_fingerprint=e['review_plan_fingerprint'])
    except (ValueError,KeyError,TypeError,OSError,AttributeError):
        d['status']='BLOCK_REVIEW_PLAN_UNVERIFIED';return d
    if status=='APPROVAL_REQUIRED':
        plan=service.workspace_edit_planning.recheck(plan_id=row['plan_id'],plan_hash=row['plan_hash'])
        if not plan.ok:d['status']='BLOCK_PLAN_STALE_OR_EXPIRED';return d
        stored=service.workspace_edit_planning.get_plan(plan_id=row['plan_id']);require(stored.ok,'I02_PLAN_STALE')
        d['plan_expires_at']=stored.data['plan']['expires_at']
        if not row['approval_id']:d['allowed_actions']=['request_approval']
        else:
            approval=service.approvals.service.store.get(row['approval_id']); d['approval_status']=approval.status if approval else 'MISSING'
            if approval:d['approval_expires_at']=approval.expires_at
            if approval and is_expired(approval.expires_at):d['status']='BLOCK_APPROVAL_EXPIRED';return d
            if approval and approval.status=='requested':d['allowed_actions']=['approve_plan']
            if approval and approval.status=='approved':d['allowed_actions']=['apply_plan']
    elif status=='APPLIED':d['allowed_actions']=['freeze_plan']
    elif status=='FROZEN' and not e.get('successor'):d['allowed_actions']=['plan_successor']
    return d


def command(service,principal,session,*,action,job_id,revision,expected_sha256,plan_hash=None,approval_id=None,execution_id=None):
    from .pre_code_wizard_service import STORE_ROOT
    try:
        require(not rt.observation_enabled(),'I03_OBSERVATION_MUTATION_DENIED')
        rt._live_session(service,principal,session);a,h=act(service.root)
        require(type(revision) is int and expected_sha256==a['revision_sha256'],'I02_EXPECTED_REVISION')
        wizard=service.pre_code_wizard; lock=service.root/STORE_ROOT/rt.WORKSPACE/'.i02-action.lock';lock.parent.mkdir(parents=True,exist_ok=True)
        with governed_file_lock(lock,timeout_seconds=10):
            wizard,state,row=_row(service);p=_target(service.root);args=dict(stage_id=STAGE,actor=principal.actor_id,actor_role='owner',session_principal=principal.actor_id,effective_roles=list(service.rbac.canonical_roles(principal)))
            if action=='review_fixture':
                require(row['status']=='MISSING' and not p.exists(),'I02_REVIEW_STATE')
                parent,ctx,cp=_parent(service,principal,session,job_id,revision)
                child=capture_manual_d(ctx,fixture_text().encode(),author_ref=principal.actor_id,origin_mode='MANUAL',attempt_id='i02-owner-revision-'+job_id,parent=parent,enabled=True)
                quality=_fixture_quality(child,ctx);e={'act_sha256':h,'job_id':job_id,'job_revision':revision,'checkpoint_sha256':cp,'parent_candidate_id':parent.envelope.candidate_id,'parent_raw_sha256':parent.physical_sha256,'child_envelope':child.envelope.to_dict(),'quality':quality,'post_owner':fidelity(parent,child.raw,owner_edited=True),'render':fidelity(child,child.raw),'successor':None}
                result=wizard.save_draft(**args,workspace_scopes=list(principal.workspace_scopes),mode='MANUAL',content=fixture_text());require(result.ok,'I02_CANONICAL_DRAFT_BLOCK')
                wizard,state,row=_row(service);row['derivation']={'ie_i02':e,'ie_i02_sha256':digest(e)};wizard._write_state(rt.WORKSPACE,state)
                result=wizard.start_review(**args);require(result.ok,'I02_CANONICAL_REVIEW_BLOCK')
                # Pin full plan including original TTL, in the existing derivation record.
                wizard,state,row=_row(service);e=_evidence(row);plan=result.data['review']['plan'] if 'review' in result.data else None
                require(isinstance(plan,dict) and plan['plan_id']==row['plan_id'],'I03_PLAN_BINDING_REQUIRED')
                e['review_plan_fingerprint']=digest(plan);row['derivation']['ie_i02_sha256']=digest(e);wizard._write_state(rt.WORKSPACE,state)
            else:
                e=_binding(service,principal,session,row,job_id,revision)
                require((plan_hash or None,approval_id or None,execution_id or None)==(row['plan_hash'],row['approval_id'],row['execution_id']),'I02_UI_BINDING_STALE')
                review,exact=_review_plan(service,row,e)
                blocked,_=_effect_observation(service,row,review,exact)
                require(blocked is None,'I02_EFFECT_RECOVERY_REQUIRED')
                if row['status']=='APPROVAL_REQUIRED' or (row['status']=='APPLIED' and action=='apply_plan'):
                    service.workspace_edit_planning._restore_exact_artifact_plan(exact,expected_fingerprint=e['review_plan_fingerprint'])
                if action=='request_approval':
                    require(row['status']=='APPROVAL_REQUIRED' and not row['approval_id'] and not p.exists(),'I02_APPROVAL_STATE')
                    result=wizard.request_approval(**args,reason='Owner requests exact D synthetic fixture plan; no professional approval')
                elif action=='approve_plan':
                    require(row['status']=='APPROVAL_REQUIRED' and row['approval_id'] and not p.exists(),'I02_APPROVAL_STATE')
                    approval=service.approvals.service.store.get(row['approval_id']);require(approval and approval.status=='requested' and not is_expired(approval.expires_at),'I02_APPROVAL_NOT_REQUESTED_OR_EXPIRED')
                    plan=service.workspace_edit_planning.recheck(plan_id=row['plan_id'],plan_hash=row['plan_hash']);require(plan.ok,'I02_PLAN_STALE')
                    result=service.approvals_decide_authenticated(approval_id=row['approval_id'],decision='approved',principal=principal,session=session,caller_actor=None,reason='Owner approves exact D staging fixture only')
                elif action=='apply_plan':
                    require(row['status'] in ('APPROVAL_REQUIRED','APPLIED') and row['approval_id'],'I02_APPLY_STATE')
                    with effect('apply',row,principal.actor_id):
                        if row['status']=='APPLIED':result=service.workspace_edit_execution.apply(plan_id=row['plan_id'],plan_hash=row['plan_hash'],approval_id=row['approval_id'],actor=principal.actor_id)
                        else:result=wizard.apply(**args)
                elif action=='freeze_plan':
                    require(row['status'] in ('APPLIED','FROZEN') and p.is_file() and sha(p.read_bytes())==a['revision_sha256'],'I02_FREEZE_STATE')
                    with effect('freeze',row,principal.actor_id):
                        if row['status']=='FROZEN':result=service.artifact_reviews.freeze(review_id=row['review_id'],execution_id=row['execution_id'],actor=principal.actor_id,actor_role='owner',session_principal=principal.actor_id)
                        else:result=wizard.freeze(**args,workspace_scopes=list(principal.workspace_scopes),review_id=row['review_id'],execution_id=row['execution_id'])
                elif action=='plan_successor':
                    require(row['status']=='FROZEN' and not e.get('successor') and p.is_file() and sha(p.read_bytes())==a['revision_sha256'],'I02_SUCCESSOR_STATE')
                    record=row['artifact']; old=p.read_text(encoding='utf8');new=old+'\n## Cambio propuesto\n\nRevisar la medición del tiempo de consulta antes de decidir el alcance.\n'
                    node=DependencyNode(record['artifact_id'],'other',DEST);down=DependencyNode('fixture-mvp-scope','requirement','docs/00_product/mvp_scope.md')
                    e['successor']=FrozenSuccessorPlanner().plan(original_record=record,original_content=old,successor_content=new,successor_id='ie-pv-d-successor-2',successor_path=SUCCESSOR,change_kind='SEMANTIC',change_topics=('measurement',),reason='Owner proposes a synthetic upstream measurement change',nodes=(node,down),edges=(DependencyEdge(node.node_id,down.node_id,('measurement',)),))
                    e['successor']['synthetic_dependency_fixture']=True;e['successor']['prior_approval_reusable']=False;e['successor']['prior_q2_reusable']=False
                    row['derivation']['ie_i02_sha256']=digest(e);wizard._write_state(rt.WORKSPACE,state)
                    result=CommandResult('D successor',True,ExitCode.PASS,'Proposal only',data={},findings=[])
                else:raise ValueError('I02_ACTION_DENIED')
                require(result.ok,'I02_CANONICAL_ACTION_BLOCK')
            return CommandResult('D lifecycle',True,ExitCode.PASS,'D staging lifecycle action recorded; no professional credit.',data={'authoring_d':rt.project(service,principal,session)},findings=[])
    except Exception as exc:
        # No raw data, paths or exception bodies from arbitrary downstream code.
        code=str(exc) if isinstance(exc,ValueError) and str(exc).startswith('I02_') else 'I02_LIFECYCLE_BLOCK'
        return CommandResult('D lifecycle',False,ExitCode.BLOCK,code+'; inspect persisted state, no retry.',data={},findings=[Finding(code,'D lifecycle condition not confirmed.',Severity.BLOCK)])
