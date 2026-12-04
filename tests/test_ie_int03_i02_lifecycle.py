import json,time,subprocess
from pathlib import Path
from test_ie_int03_i01_runtime import runtime,ROUTE
from devpilot_core.application import authoring_lifecycle_d as lc
from devpilot_core.application.authoring_runtime_d import FLAG as I01
from devpilot_core.policy.authoring_budget import sha


def enable(root,monkeypatch):
    import os
    a=lc.act_for(root,i01_sha=os.environ[I01],expires_at=int(time.time())+1800)
    raw=json.dumps(a,sort_keys=True).encode();(root.parent/'c/I02_RUNTIME_ACT.json').write_bytes(raw);monkeypatch.setenv(lc.FLAG,sha(raw));return a


def test_complete_lifecycle(runtime,monkeypatch):
    root,target,client,headers,svc=runtime;enable(root,monkeypatch)
    r=client.post(ROUTE,json={'mode':'IE_D','content':''},headers=headers);assert r.status_code==200,r.text
    d=r.json()['data']['authoring_d'];j=d['job'];assert d['lifecycle_d']['allowed_actions']==['review_fixture'],d
    before=svc.governed_jobs.store.load(j['job_id'])
    binding=d['lifecycle_d']
    def act(action,expected=None,ok=True,**override):
        nonlocal binding
        r=client.post(ROUTE,json={'mode':'IE_D','content':'','d_action':action,'d_job_id':j['job_id'],'d_expected_revision':j['revision'],'d_expected_sha256':expected or lc.fixture_sha(),'d_plan_hash':binding.get('plan_hash'),'d_approval_id':binding.get('approval_id'),'d_execution_id':binding.get('execution_id'),**override},headers=headers)
        assert (r.status_code==200)==ok,(action,r.status_code,r.text)
        value=r.json().get('data',{}).get('authoring_d',{}).get('lifecycle_d')
        if ok:binding=value
        return value
    p=target/lc.DEST
    act('apply_plan',ok=False);act('review_fixture','f'*64,False);assert not p.exists()
    review=act('review_fixture');assert review['status']=='APPROVAL_REQUIRED',review;assert review['q2_status']=='Q2_PENDING' and review['q2_d_status']=='D_RECONCILED_PHYSICAL_ONLY';assert review['parent_candidate_id']!=review['child_candidate_id'];assert not p.exists()
    act('apply_plan',ok=False);act('freeze_plan',ok=False)
    approval=act('request_approval');assert approval['approval_status']=='requested';act('apply_plan',ok=False);assert not p.exists()
    act('approve_plan',ok=False,d_plan_hash='f'*64);approval=act('approve_plan');assert approval['approval_status']=='approved' and approval['approval_expires_at'] and approval['plan_expires_at'];assert not p.exists()
    act('approve_plan',ok=False);act('request_approval',ok=False)
    direct=svc.workspace_edit_execution.apply(plan_id=approval['plan_id'],plan_hash=approval['plan_hash'],approval_id=approval['approval_id'],actor='local-owner');assert not direct.ok and not p.exists()
    applied=act('apply_plan');assert applied['status']=='APPLIED' and sha(p.read_bytes())==lc.fixture_sha();mtime=p.stat().st_mtime_ns
    repeated=act('apply_plan');assert repeated['execution_id']==applied['execution_id'] and p.stat().st_mtime_ns==mtime
    assert not svc.artifact_reviews.freeze(review_id=applied['review_id'],execution_id=applied['execution_id'],actor='local-owner',actor_role='owner',session_principal='local-owner').ok
    frozen=act('freeze_plan');assert frozen['status']=='FROZEN' and frozen['frozen_sha256']==lc.fixture_sha();assert p.stat().st_mtime_ns==mtime
    successor=act('plan_successor');assert successor['successor']['status']=='REVIEW_REQUIRED' and not successor['successor']['prior_approval_reusable'];assert not (target/lc.SUCCESSOR).exists();assert p.stat().st_mtime_ns==mtime
    assert svc.governed_jobs.store.load(j['job_id'])==before
    act('plan_successor',ok=False)
    r=client.get('/api/v1/guided-sdlc/pre-code',headers=headers);assert r.status_code==200 and r.json()['data']['pre_code']['authoring_d']['lifecycle_d']==successor,r.text
    assert subprocess.check_output(['git','-C',str(target),'status','--porcelain=v1','--untracked-files=all','-z'])==b'?? docs/00_product/product_vision.md\0'
