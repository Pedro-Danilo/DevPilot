"""Three real governed fixture publications; no fabricated FROZEN state."""
import json,os
from pathlib import Path
from test_ie_int04_i01_workspace_e import workspace_runtime,ROUTE
from test_ie_int04_i01_focal_operations import operation,policy
from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import _resolve_semantic_model
from devpilot_core.policy.authoring_budget import sha

def projection(c,h):
    r=c.get('/api/v1/guided-sdlc/pre-code',headers=h);assert r.status_code==200,r.text
    return r.json()['data']['pre_code']

def freeze(c,h,stage,expected_freeze=200):
    url='/api/v1/guided-sdlc/pre-code/stages/'+stage
    r=c.post(url+'/review',headers=h);assert r.status_code==200,r.text
    r=c.post(url+'/approval-request',json={'reason':'Exact fixture successor publication only'},headers=h);assert r.status_code==200,r.text
    aid=r.json()['data']['pre_code']['approval_id'];assert c.post('/api/v1/approvals/'+aid+'/approve',json={'reason':'Fixture only, no real business authority'},headers=h).status_code==200
    r=c.post(url+'/apply',headers=h);assert r.status_code==200,r.text
    data=r.json()['data']['pre_code'];payload={k:data[k] for k in ('review_id','execution_id')}
    r=c.post(url+'/freeze',json=payload,headers=h);assert r.status_code==expected_freeze,r.text
    return payload

def resolve(c,h,stage):
    p=projection(c,h);model=p.get('semantic_model')
    if model:
        r=c.post('/api/v1/guided-sdlc/pre-code/stages/'+stage+'/draft',json={'mode':'DEVPL_MOCK','content':'','semantic_model':_resolve_semantic_model(model)},headers=h);assert r.status_code==200,r.text

def test_three_stage_successor_publication_pointer_stale_and_idempotence(workspace_runtime,monkeypatch):
    root,target,c,h=workspace_runtime
    assert c.post(ROUTE,json={'mode':'IE_E','e_action':'configure','e_policy':policy()},headers=h).status_code==200
    originals={};ids=['product-vision','scope','requirements']
    for stage in ids:
        r=c.post('/api/v1/guided-sdlc/pre-code/stages/'+stage+'/draft',json={'mode':'DEVPL_MOCK','content':''},headers=h);assert r.status_code==200,r.text
        resolve(c,h,stage);freeze(c,h,stage)
        row=next(r for r in projection(c,h)['stages'] if r['stage_id']==stage);originals[row['relative_path']]=(target/row['relative_path']).read_bytes()
    current=operation(c,h,'source_history',{'source_id':'owner-constraints'}).json()['data']['operation_result']
    change={'source_id':'owner-constraints','expected_sequence':current['sequence'],'expected_sha256':current['sha256'],'text':current['text']+'\nLos registros deben conservar la fecha de revisión.','reason':'Cambio de restricción en el fixture de tres documentos.'}
    preview=operation(c,h,'source_preview',change).json()['data']['operation_result']
    r=operation(c,h,'source_activate',{**change,'confirmed':True,'proposal_sha256':preview['proposal_sha256']});assert r.status_code==200,r.text
    p=projection(c,h);assert all(r['upstream_revalidation_required'] for r in p['stages'][:3]),p
    batch=operation(c,h,'plan_source_revalidation',{'preview':True}).json()['data']['operation_result']
    assert batch['plan']['stages']==ids
    assert operation(c,h,'plan_source_revalidation',{'stage_id':'requirements','confirmed':True}).status_code==409
    for stage in ids:
        body={'stage_id':stage,'confirmed':True,'batch_sha256':batch['batch_sha256']}
        r=operation(c,h,'plan_source_revalidation',body);assert r.status_code==200,r.text
        successor=r.json()['data']['operation_result'];assert successor['plan']['successor']['artifact_version']==2 and successor['q2_inherited'] is False
        assert operation(c,h,'plan_source_revalidation',body).json()['data']['operation_result']==successor
        resolve(c,h,stage)
        if stage=='product-vision':
            # An unregistered mid-work source mutation cannot reuse the review.
            source=operation(c,h,'source_history',{'source_id':'owner-constraints'}).json()['data']['operation_result']
            path=target/source['source_ref'];before=path.read_bytes();path.write_bytes(before+b'\nUnregistered fixture mutation.')
            assert c.post('/api/v1/guided-sdlc/pre-code/stages/'+stage+'/review',headers=h).status_code in (403,409)
            path.write_bytes(before)
            from devpilot_core.application.pre_code_wizard_service import PreCodeWizardApplicationService
            publish=PreCodeWizardApplicationService._publish_successor_reference
            failures=[]
            def fail_after_freeze(self,*args):failures.append(True);raise RuntimeError('SOURCE_POINTER_FIXTURE_FAILURE')
            monkeypatch.setattr(PreCodeWizardApplicationService,'_publish_successor_reference',fail_after_freeze)
            payload=freeze(c,h,stage,expected_freeze=500);assert failures==[True]
            monkeypatch.setattr(PreCodeWizardApplicationService,'_publish_successor_reference',publish)
            row=next(r for r in projection(c,h)['stages'] if r['stage_id']==stage)
            payload={k:row[k] for k in ('review_id','execution_id')}
        else:
            payload=freeze(c,h,stage)
        url='/api/v1/guided-sdlc/pre-code/stages/'+stage+'/freeze'
        assert c.post(url,json=payload,headers=h).status_code==200
        row=next(r for r in projection(c,h)['stages'] if r['stage_id']==stage)
        assert row['status']=='FROZEN' and not row['upstream_revalidation_required'] and '/successors/' in row['relative_path']
        assert sha((target/row['relative_path']).read_bytes())==row['approved_sha256']
        assert all((target/p).read_bytes()==raw for p,raw in originals.items())
    p=projection(c,h);assert p['current_stage_id']=='architecture' and p['readiness']['mandatory_stages_frozen']==3
    engineering=json.loads((root/'outputs/workspaces'/target.name/'engineering_state.json').read_bytes());assert engineering['revalidation']['status']=='RESOLVED'
    assert 'Los registros deben conservar la fecha de revisión.' in (target/p['stages'][0]['relative_path']).read_text(encoding='utf-8')
    if os.environ.get('I41_TEST_EVIDENCE_DIR'):
        (Path(os.environ['I41_TEST_EVIDENCE_DIR'])/'B_CHAIN_FIXTURE.json').write_text(json.dumps({'root':str(root),'target':str(target),'projection':p,'original_hashes':{k:sha(v) for k,v in originals.items()},'new_hashes':{r['stage_id']:r['approved_sha256'] for r in p['stages'][:3]},'source_mutation_denied':True,'publication_fault_recovered':True,'external_posts':0},ensure_ascii=False,indent=2),encoding='utf-8')
