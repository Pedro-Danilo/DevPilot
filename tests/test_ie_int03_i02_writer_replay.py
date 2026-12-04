"""Actual canonical writer and review on disposable authenticated fixtures."""
import hashlib
from test_devpl_gsdlc_04_d_artifact_review_apply_freeze import env,make_review,approve


def test_exact_apply_and_freeze_replay(env):
    started,_,actor,role=make_review(env,destination='docs/i02-replay.md'); assert started.ok
    platform,ws,control,auth,issue,docs,plans,execs,imports,reviews=env
    plan=started.data['plan']; rid=started.data['review']['review_id']; target=ws/'docs/i02-replay.md'
    args={'plan_id':plan['plan_id'],'plan_hash':plan['plan_hash'],'actor':actor}
    assert not execs.apply(**args,approval_id='').ok and not target.exists()
    req=execs.request_apply_approval(**args,reason='Approve exact staging fixture');assert req.ok
    aid=req.data['approval']['approval_id'];approve(platform,auth,issue,aid)
    first=execs.apply(**args,approval_id=aid);assert first.ok,first.to_dict()
    eid=first.data['execution']['execution_id']; original=target.read_bytes(); stamp=target.stat().st_mtime_ns
    again=execs.apply(**args,approval_id=aid);assert again.ok,again.to_dict()
    assert again.data['summary']['idempotent'] and again.data['execution']==first.data['execution']
    assert target.stat().st_mtime_ns==stamp and target.read_bytes()==original
    assert not execs.apply(**args,approval_id='').ok
    frozen=reviews.freeze(review_id=rid,execution_id=eid,actor=actor,actor_role=role,session_principal=actor);assert frozen.ok
    assert frozen.data['freeze_record']['approved_sha256']==hashlib.sha256(original).hexdigest()
    assert not reviews.freeze(review_id=rid,execution_id='uedit_'+'0'*32,actor=actor,actor_role=role,session_principal=actor).ok
    assert not reviews.freeze(review_id=rid,execution_id=eid,actor=actor,actor_role='viewer',session_principal=actor).ok
    assert not reviews.freeze(review_id=rid,execution_id=eid,actor=actor,actor_role=role,session_principal='other').ok
    assert reviews.freeze(review_id=rid,execution_id=eid,actor=actor,actor_role=role,session_principal=actor).ok
    target.write_bytes(original+b'\nexternal drift\n')
    assert not reviews.freeze(review_id=rid,execution_id=eid,actor=actor,actor_role=role,session_principal=actor).ok
    assert not execs.apply(**args,approval_id=aid).ok
    assert target.read_bytes()==original+b'\nexternal drift\n'
    assert not execs.get_execution(execution_id='uedit_../escape').ok

import pytest
from devpilot_core.application.workspace_edit_execution_service import WorkspaceEditExecutionApplicationService

@pytest.mark.parametrize('failure,observation,exists',[('after-intent-before-write','PREIMAGE_PRESENT',False),('after-write-before-receipt','PROPOSED_BYTES_PRESENT',True)])
def test_durable_intent_blocks_replay_and_freeze(env,failure,observation,exists):
    started,_,actor,role=make_review(env,destination='docs/i02-crash.md');assert started.ok
    platform,ws,control,auth,issue,docs,plans,execs,imports,reviews=env
    plan=started.data['plan'];rid=started.data['review']['review_id'];target=ws/'docs/i02-crash.md'
    args={'plan_id':plan['plan_id'],'plan_hash':plan['plan_hash'],'actor':actor}
    req=execs.request_apply_approval(**args,reason='Approve exact staging fixture');assert req.ok
    aid=req.data['approval']['approval_id'];approve(platform,auth,issue,aid)
    fault=WorkspaceEditExecutionApplicationService(platform,documents=docs,plans=plans,approval_auth_store=auth.store,failure_injection_stage=failure)
    r=fault.apply(**args,approval_id=aid);assert not r.ok and target.exists() is exists
    intents=list((control/'records').glob('*.intent.json'));assert len(intents)==1
    eid=intents[0].name.split('.')[0]; before=intents[0].read_bytes(); stamp=target.stat().st_mtime_ns if exists else None
    # Restarted service reads the same canonical intent from disk, even without
    # the original process-local plan. It cannot manufacture an applied receipt.
    fresh=WorkspaceEditExecutionApplicationService(platform,documents=docs,approval_auth_store=auth.store)
    got=fresh.get_execution(execution_id=eid);assert not got.ok,got.to_dict()
    assert got.data['summary']['observation']==observation and not got.data['summary']['retry_allowed']
    assert not execs.apply(**args,approval_id=aid).ok
    assert not reviews.freeze(review_id=rid,execution_id=eid,actor=actor,actor_role=role,session_principal=actor).ok
    assert intents[0].read_bytes()==before and not (control/'records'/f'{eid}.json').exists()
    assert target.exists() is exists and (target.stat().st_mtime_ns if exists else None)==stamp

    if not exists:
        newreq=execs.request_apply_approval(**args,reason='Different approval must not bypass unresolved intent');assert newreq.ok
        newaid=newreq.data['approval']['approval_id']; assert newaid!=aid
        approve(platform,auth,issue,newaid)
        denied=execs.apply(**args,approval_id=newaid);assert not denied.ok
        assert any(f.id=='UOC005_TARGET_INTENT_UNCERTAIN' for f in denied.findings),denied.to_dict()
        assert not target.exists()
