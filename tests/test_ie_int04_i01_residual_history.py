import base64,json,os
from pathlib import Path
import pytest
from test_ie_int04_i01_workspace_e import workspace_runtime,ORIGIN
from test_ie_int04_i01_focal_operations import operation
from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import _intake,PASSWORD
from devpilot_core.application.historical_authoring_import import inspect_bundle,verify_export
from devpilot_core.policy.authoring_budget import sha

def originals():
    stage=os.environ.get('I41_ORIGIN_STAGING');historical=os.environ.get('DEVPILOT_I41_HISTORICAL_DIR')
    if not stage or not historical:pytest.skip('Exact original input locators required, never reconstruct')
    stage=Path(stage);archive=Path(historical)/'i45_17bdc5c0_serve.zip';act=(stage/'c/I41_E_ACT.json').read_bytes()
    sources={sid:(stage/'w/ie-pv-b-e'/m['source_ref']).read_text(encoding='utf-8') for sid,m in json.loads(act)['sources'].items()}
    return archive.read_bytes(),act,sources

def test_integrity_covers_all_export_content():
    from copy import deepcopy
    archive,act,sources=originals();root=Path(__file__).resolve().parents[1]
    data=inspect_bundle(base64.b64encode(archive).decode(),root=root,workspace_id='fixture',expected_workspace='fixture')
    assert verify_export(data)
    for key in ('raw','q1','q2','receipt','owner_review'):
        bad=deepcopy(data);bad[key]='tampered'
        with pytest.raises(ValueError,match='INTEGRITY'):verify_export(bad)
    assert data['receipt_sha256']==data['export_sha256'] and data['legacy_export_sha256_scope'].startswith('receipt-only')
    assert not data['inspection_context']['is_origin_authority']

def test_original_rebind_draft_and_idempotence_no_new_spend(workspace_runtime):
    root,target,c,h=workspace_runtime;archive,act,sources=originals()
    payload={'workspace_id':target.name,'origin_workspace_id':'ie-pv-b-e','archive_base64':base64.b64encode(archive).decode(),'source_act_base64':base64.b64encode(act).decode(),'sources':sources}
    assert operation(c,h,'preview_history_rebind',payload).status_code==409 # unrelated Biblioteca fixture
    b=target.parent/'historical-domain-b';intake=_intake(b);intake.update(project_id=b.name,project_name='Dominio B histórico fixture',business_need=sources['business-need'])
    r=c.post('/api/v1/project-entry/dry-run',headers=h,json={'intake':intake});assert r.status_code==200,r.text
    dry=r.json()['data']['dry_run'];exact={'intake':intake,'expected_plan_hash':dry['plan_hash'],'expected_preimage_hash':dry['preimage_hash']}
    r=c.post('/api/v1/project-entry/execution-approval-request',headers=h,json={**exact,'reason':'Bootstrap original B fixture','ttl_minutes':30});assert r.status_code==200,r.text
    aid=r.json()['data']['approval']['approval_id'];assert c.post('/api/v1/approvals/'+aid+'/approve',headers=h,json={'reason':'Approve only isolated domain B fixture'}).status_code==200
    r=c.post('/api/v1/project-entry/execute',headers=h,json={**exact,'approval_id':aid,'dependency_mode':'defer-network'});assert r.status_code==200,r.text
    assert c.post('/api/v1/auth/login',headers={'origin':ORIGIN},json={'username':'fixture.owner','password':PASSWORD}).status_code==200
    h={'origin':ORIGIN,'X-DevPilot-CSRF':c.cookies['devpilot_csrf']};payload['workspace_id']=b.name
    r=operation(c,h,'preview_history_rebind',payload);assert r.status_code==200,r.text
    data=r.json()['data']['operation_result'];assert data['status']=='REBIND_REVIEW_REQUIRED'
    plan=data['plan'];assert plan['historical_cost_micro_usd']==94539 and not plan['egress_granted'] and not plan['owner_approved']
    assert not (root/'outputs/authoring_e'/b.name/'budget.sqlite').exists()
    confirm={**payload,'confirmed':True,'expected_plan_sha256':data['plan_sha256'],'reason':'Rebind explícito del original al dominio B fixture.'}
    assert operation(c,h,'confirm_history_rebind',{**confirm,'expected_plan_sha256':'f'*64}).status_code==409
    r=operation(c,h,'confirm_history_rebind',confirm);assert r.status_code==200,r.text
    assert r.json()['data']['operation_result']['status']=='DRAFT_IMPORTED_NOT_APPROVED'
    r=operation(c,h,'confirm_history_rebind',confirm);assert r.status_code==200,r.text
    assert r.json()['data']['operation_result']['status']=='ALREADY_IMPORTED'
    stage=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['stages'][0]
    assert stage['status']=='DRAFT' and stage['draft_content'].encode()[stage['derivation']['metadata_prefix_bytes']:]==data['raw'].encode()
    assert stage['derivation']['historical_cost_micro_usd']==94539
    # Existing lifecycle, controlled fixture only. No real COR05 action is performed.
    url='/api/v1/guided-sdlc/pre-code/stages/product-vision'
    r=c.post(url+'/review',headers=h);assert r.status_code==200,r.text
    r=c.post(url+'/approval-request',headers=h,json={'reason':'Approve imported fixture only'});assert r.status_code==200,r.text
    aid=r.json()['data']['pre_code']['approval_id'];assert c.post('/api/v1/approvals/'+aid+'/approve',headers=h,json={'reason':'Approve only imported fixture bytes'}).status_code==200
    r=c.post(url+'/apply',headers=h);assert r.status_code==200,r.text
    record=r.json()['data']['pre_code'];r=c.post(url+'/freeze',headers=h,json={'review_id':record['review_id'],'execution_id':record['execution_id']});assert r.status_code==200,r.text
    assert sha((b/'docs/00_product/product_vision.md').read_bytes())==plan['draft_sha256']
    assert not (root/'outputs/authoring_e'/b.name/'budget.sqlite').exists()
    # A source correction invalidates downstream readiness without editing the
    # frozen artifact. Preparing a separate successor never inherits Q2.
    frozen=(b/'docs/00_product/product_vision.md').read_bytes()
    current=operation(c,h,'source_history',{'source_id':'owner-constraints'}).json()['data']['operation_result']
    change={'source_id':'owner-constraints','expected_sequence':current['sequence'],'expected_sha256':current['sha256'],'text':current['text']+'\nRestricción adicional de prueba.','reason':'Revalidación explícita de la restricción fixture.'}
    preview=operation(c,h,'source_preview',change).json()['data']['operation_result']
    r=operation(c,h,'source_activate',{**change,'confirmed':True,'proposal_sha256':preview['proposal_sha256']});assert r.status_code==200,r.text
    p=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code'];pv=p['stages'][0]
    assert pv['status']=='FROZEN' and pv['upstream_revalidation_required']
    assert c.post(url+'/review',headers=h).status_code in (403,409)
    proposal={'stage_id':'product-vision','expected_sha256':sha(frozen),'content':frozen.decode()+'\nPropuesta adicional de revalidación.\n','reason':'Nuevo candidato tras corregir fuente fixture.','confirmed':True}
    r=operation(c,h,'plan_source_revalidation',proposal);assert r.status_code==200,r.text
    successor=r.json()['data']['operation_result'];assert successor['status']=='REVIEW_REQUIRED' and not successor['published'] and not successor['q2_inherited'] and successor['plan']['successor']['artifact_version']==2
    assert operation(c,h,'plan_source_revalidation',proposal).json()['data']['operation_result']==successor
    assert (b/'docs/00_product/product_vision.md').read_bytes()==frozen
