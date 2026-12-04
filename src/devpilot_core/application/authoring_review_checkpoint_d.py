"""Read-only adaptation of the I01 durable checkpoint to existing Q1/fidelity.

No new store or in-process ledger reconstruction; the persisted settlement is
historical evidence, never an authorization. No synthetic intent/coverage is
invented. A complete transport response can still be a deficient document.
"""
from __future__ import annotations
import base64
from devpilot_core.application.authoring_quality_d import RawCandidateD, fidelity
from devpilot_core.application.r03_04_quality_contract import candidate_quality_d
from devpilot_core.generation.contracts import ArtifactCandidateEnvelope
from devpilot_core.modeling.authoring_d import AuthoringRequestD, RouteBindingD
from devpilot_core.policy.authoring_budget import digest, sha, require, hash_valid


def _verified_candidate(*, record, context, request, route, actor_id, act_sha256, enabled=False):
    require(enabled is True and type(request) is AuthoringRequestD and type(route) is RouteBindingD,
            'D_REVIEW_SCOPE_BLOCK')
    request.validate()
    c=record['coordination']; cp=c['checkpoint']; reservation=c['reservation']
    require(record['workspace_id']==request.workspace_id and record['runtime_adapter_id']=='authoring.d.fenced.v1'
            and c['actor_sha256']==sha(actor_id.encode()) and request.principal_ref==actor_id
            and hash_valid(act_sha256) and c['act_sha256']==act_sha256
            and c['request_sha256']==request.request_sha256 and c['phase']=='RAW_CAPTURED'
            and record['status']=='pass-with-gaps' and c['lease_until'] is None and c['worker_sha256'] is None
            and type(c['revision']) is int and c['revision']>=3, 'D_REVIEW_JOB_BLOCK')
    require(digest(cp)==c['checkpoint_sha256'] and digest(reservation)==c['reservation_sha256'], 'D_REVIEW_CHECKPOINT_BLOCK')
    raw=base64.b64decode(cp['raw_b64'],validate=True)
    require(0<len(raw)<=16_000_000 and sha(raw)==cp['raw_sha256'] and cp['capture_status']=='CAPTURED_COMPLETE'
            and cp['status']=='MOCK_COMPLETED_NOT_QUALITY' and cp['transport']=='NO_HTTP'
            and cp['usage_real']=='UNKNOWN' and cp['finish_reason']=='MOCK_COMPLETE'
            and cp['request_sha256']==request.request_sha256 and cp['payload_sha256']==sha(request.payload)
            and cp['attempt_id']==request.attempt_id and request.role=='AUTHOR'
            and cp['reservation_id']==reservation['reservation_id'] and cp['route_sha256']==route.sha256,
            'D_REVIEW_RECEIPT_BLOCK')
    e=cp['evidence']; settlement=e['settlement']; env=ArtifactCandidateEnvelope.from_dict(e['candidate_envelope'])
    require(RouteBindingD(**e['route_binding'])==route and route.request_sha256==request.request_sha256
            and route.access_route_id=='mock' and route.eligible_for_d and not route.eligible_for_professional
            and route.role=='AUTHOR' and route.profile_version==request.profile_version
            and route.policy_sha256==reservation['policy_sha256']==settlement['policy_sha256']
            and reservation['reservation_id']==settlement['reservation_id']
            and settlement['usage_scope']=='D_PROCESS_FIXTURE_ONLY', 'D_REVIEW_ROUTE_BLOCK')
    planned=reservation['attempts']; final=settlement['attempts']
    roles={'AUTHOR','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY'}
    require(len(planned)==len(final)==3 and {x['role'] for x in planned}=={x['role'] for x in final}==roles
            and len({x['attempt_id'] for x in planned})==len({x['attempt_id'] for x in final})==3,
            'D_REVIEW_RESERVATION_BLOCK')
    for a in planned:
        b=next(x for x in final if x['role']==a['role'])
        require(all(a[k]==b[k] for k in ('attempt_id','role','request_sha256','route_sha256','token_cap','cap_usd'))
                and settlement['states'][a['attempt_id']]==b['state'], 'D_REVIEW_RESERVATION_BLOCK')
        if a['role']=='AUTHOR':
            require(a['attempt_id']==cp['attempt_id'] and a['request_sha256']==cp['request_sha256']
                    and a['route_sha256']==route.sha256 and b['state']=='SETTLED'
                    and b['complete_raw_sha256']==cp['raw_sha256'] and b['settled_simulated_usd'] in ('0','0.0')
                    and type(b['settled_simulated_tokens']) is int and 0<=b['settled_simulated_tokens']<=a['token_cap'],
                    'D_REVIEW_RESERVATION_BLOCK')
        else:
            require(b['state']=='CANCELLED' and b['complete_raw_sha256'] is None, 'D_REVIEW_RESERVATION_BLOCK')
    require(env.candidate_id==cp['candidate_id'] and env.canonical_input_sha256==request.request_sha256
            and env.provenance.prompt_ref==cp['payload_sha256'] and env.origin.provider_id==route.provider_id
            and env.origin.model_id==route.model_id and env.origin.actor_id==actor_id
            and e['common_context_sha256']==request.common_context_sha256==sha(context.common)
            and e['source_set_sha256']==request.source_set_sha256,
            'D_REVIEW_CANDIDATE_BLOCK')
    rubric=env.provenance.evidence_refs[2]
    candidate=RawCandidateD(env,raw,cp['raw_sha256'],request.common_context_sha256,request.source_set_sha256,
                            request.profile_version,rubric,cp['finish_reason'],cp['capture_status'],cp['attempt_id'],actor_id,
                            route_sha256=cp['route_sha256']).verify()
    return candidate


def inspect_checkpoint(*, record, context, request, route, actor_id, act_sha256, enabled=False):
    candidate=_verified_candidate(record=record,context=context,request=request,route=route,actor_id=actor_id,act_sha256=act_sha256,enabled=enabled)
    c=record['coordination']; cp=c['checkpoint']; env=candidate.envelope; raw=candidate.raw
    q1=candidate_quality_d(candidate,context,enabled=True)
    # Server byte identity only. The browser's actual rendering is not measured.
    same=fidelity(candidate,raw)
    return {'schema':'IE-I02-CHECKPOINT-REVIEW/1','status':'BLOCK' if q1['status']=='BLOCK' else 'REVIEW_REQUIRED',
            'job_id':record['job_id'],'job_revision':c['revision'],'candidate_id':env.candidate_id,
            'raw_sha256':cp['raw_sha256'],'context_sha256':request.common_context_sha256,
            'checkpoint_sha256':c['checkpoint_sha256'],'q1_status':q1['status'],'q1_sha256':digest(q1),
            'intent_status':q1['intent_status'],'findings':q1['findings'],'q2_status':'Q2_PENDING',
            'fidelity_status':same['status'],'browser_fidelity_verified':False,'post_owner_status':'NOT_EXECUTED',
            'owner_approved':False,'professional_verified':False,'source_write_allowed':False,
            'approval_allowed':False,'freeze_allowed':False,'candidate_store':'DEFER_NOT_ENABLED'}
