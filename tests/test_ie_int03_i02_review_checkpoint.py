"""I02 partial: authenticated I01 RAW -> existing Q1 facade, read only."""
from copy import deepcopy
import subprocess
import json
from test_ie_int03_i01_runtime import runtime, ROUTE
from devpilot_core.policy.authoring_budget import digest


def test_i02_review_http_and_no_authority(runtime):
    root,target,client,headers,svc=runtime
    response=client.post(ROUTE,json={'mode':'IE_D','content':''},headers=headers)
    assert response.status_code==200,response.text
    data=response.json()['data']['authoring_d']; review=data['review_d']
    assert data['status']=='RAW_CAPTURED' and review['status'] in ('REVIEW_REQUIRED','BLOCK'),review
    assert review['q1_status'] in ('REVIEW_REQUIRED','BLOCK'),review
    assert review['q2_status']=='Q2_PENDING' and review['raw_sha256']==data['job']['raw_sha256']
    assert review['findings'] and any(x['code']=='INTENT_UNRESOLVED' for x in review['findings'])
    assert review['fidelity_status']=='PASS_PHYSICAL_IDENTITY_ONLY'
    assert review['browser_fidelity_verified'] is False
    for k in ('approval_allowed','freeze_allowed','source_write_allowed','professional_verified','owner_approved'):
        assert review[k] is False
    assert review['candidate_store']=='DEFER_NOT_ENABLED'
    assert 'settlement' not in review and 'raw_b64' not in review
    jid=data['job']['job_id']; before=deepcopy(svc.governed_jobs.store.load(jid))
    r=client.get('/api/v1/guided-sdlc/pre-code',headers=headers)
    assert r.status_code==200 and r.json()['data']['pre_code']['authoring_d']==data
    for suffix,body in [('review',{}),('approval-request',{'reason':'No grant from Q1'}),('apply',{}),('freeze',{'review_id':'arev_'+'0'*32,'execution_id':'uedit_'+'0'*32})]:
        r=client.post(ROUTE.replace('/draft','/'+suffix),json=body,headers=headers)
        assert r.status_code==403,(suffix,r.text)
    assert svc.governed_jobs.store.load(jid)==before
    assert subprocess.check_output(['git','-C',str(target),'status','--porcelain=v1','-z'])==b''
    assert not (target/'docs/00_product/product_vision.md').exists()


def test_i02_tampered_persisted_checkpoint(runtime):
    root,target,client,headers,svc=runtime
    r=client.post(ROUTE,json={'mode':'IE_D','content':''},headers=headers);assert r.status_code==200,r.text
    data=r.json()['data']['authoring_d']; assert data['review_d']['q1_status']!='NOT_VERIFIED',data
    jid=data['job']['job_id']; row=svc.governed_jobs.store.load(jid)
    cp=row['coordination']['checkpoint'];cp['evidence']['settlement']['attempts'][0]['state']='CANCELLED'
    row['coordination']['checkpoint_sha256']=digest(cp)
    path=svc.governed_jobs.store.jobs_root/f'{jid}.json'
    path.write_text(json.dumps(row),encoding='utf-8')
    p=client.get('/api/v1/guided-sdlc/pre-code',headers=headers)
    assert p.status_code==200,p.text
    review=p.json()['data']['pre_code']['authoring_d']['review_d']
    assert review['status']=='BLOCK' and review['q1_status']=='NOT_VERIFIED'
    assert review['approval_allowed'] is False and review['source_write_allowed'] is False
    assert not (target/'docs/00_product/product_vision.md').exists()
