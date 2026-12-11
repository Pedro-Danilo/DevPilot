import json,time
from copy import deepcopy
from test_ie_int04_i01_workspace_e import workspace_runtime,ROUTE
from test_ie_int04_i01_focal_operations import policy
from devpilot_core.application import authoring_workspace_e as workspace
from devpilot_core.modeling import authoring_e
from devpilot_core.modeling.authoring_role_binding import provider_kind,mode_policy
from devpilot_core.policy.authoring_budget import canonical,sha

def authorities(root,ws):
    # Explicit disposable fixture authority, never the real token policy.
    token_path=root/'.devpilot/modeling/token_budget_policy.json'
    tokens=json.loads(token_path.read_bytes())
    for scope in tokens['scopes'].values():scope.update(max_tokens=1000000,max_cost_usd=8)
    token_path.write_bytes(canonical(tokens))
    policy_path=root/workspace.legacy.POLICY;p=json.loads(policy_path.read_bytes())
    catalog_path=root/workspace.legacy.CATALOG;catalog=json.loads(catalog_path.read_bytes())
    third=deepcopy(next(m for m in catalog['models'] if m['model_id']=='claude-sonnet-5-5'));third['model_id']='fixture-independent-judge';catalog['models'].append(third)
    route=deepcopy(next(r for r in catalog['access_routes'] if r['model_id']=='claude-sonnet-5-5'));route.update(model_id=third['model_id'],access_route_id='fixture-independent-route');catalog['access_routes'].append(route)
    catalog_path.write_bytes(canonical(catalog));entries=[]
    for model,provider,transport,routeid,roles,key in [
        ('gpt-6.1-sol','openai','openai-responses','ie-authoring-openai',['EVALUATOR_PRIMARY','REEVAL_PRIMARY'],'OPENAI_API_KEY'),
        ('claude-sonnet-5-5','anthropic','anthropic-messages','ie-authoring-anthropic',['AUTHOR','REFINER'],'ANTHROPIC_API_KEY'),
        ('fixture-independent-judge','anthropic','anthropic-messages','fixture-independent-route',['EVALUATOR_SECONDARY','REEVAL_SECONDARY'],'ANTHROPIC_API_KEY')]:
        endpoint='https://api.openai.com/v1/responses' if provider=='openai' else 'https://api.anthropic.com/v1/messages'
        price={'currency':'USD','state':'known','input_per_1k_usd':0.002,'output_per_1k_usd':0.01,'cache_read_per_1k_usd':0.0001,'cache_write_per_1k_usd':0.004}
        proof={'status':'APPROVED','model_id':model,'model_version':model,'provider_id':provider,'expires_at':int(time.time())+3600,'artifact_types':['product-vision'],'competence_verified':True,'privacy_terms_verified':True,'license_verified':True,'retention_verified':True,'independent_evidence_refs':['fixture-independent-controlled-evidence'],'roles':roles,'price_ref':'FIXTURE-VERSIONED-RATE-1','endpoint':endpoint,'secret_ref':key,'price':price,'workspace_ids':[ws],'data_classes':[workspace.DATA_CLASS]}
        rel='docs/validation/fixture-competence-'+model+'.json';path=root/rel;path.write_bytes(canonical(proof))
        entries.append({'model_id':model,'model_version':model,'provider_id':provider,'transport':transport,'access_route':routeid,'endpoint':endpoint,'roles':roles,'secret_ref':key,'price_ref':proof['price_ref'],'price':price,'context_tokens':200000,'max_input_tokens':128000,'max_output_tokens':64000,'authority_ref':rel,'authority_sha256':sha(path.read_bytes())})
    p['authoring_e_staging']['role_authorities']=entries;policy_path.write_bytes(canonical(p))
    return entries

def test_inverse_dynamic_models_dual_six_roles_and_mode_guards(workspace_runtime,monkeypatch):
    root,target,c,h=workspace_runtime;entries=authorities(root,target.name)
    from test_ie_int04_i01_focal_operations import operation
    authority={'model_id':'claude-sonnet-5-5','roles':['AUTHOR'],'reason':'Exact approved model competence fixture request.'}
    request=operation(c,h,'request_role_authority',authority);assert request.status_code==200,request.text
    requested=request.json()['data']['operation_result'];assert not requested['permissions_granted']
    confirmed=operation(c,h,'confirm_role_authority',{**authority,'request_sha256':requested['request_sha256'],'confirmed':True});assert confirmed.status_code==200,confirmed.text
    assert confirmed.json()['data']['operation_result']['receipt']['cycle_egress_consent'] is False
    denied={**authority,'roles':['EVALUATOR_SECONDARY']};requested=operation(c,h,'request_role_authority',denied).json()['data']['operation_result']
    assert operation(c,h,'confirm_role_authority',{**denied,'request_sha256':requested['request_sha256'],'confirmed':True}).status_code==409
    options=workspace.configuration_options(root);dynamic=[e for e in options['models'] if e.get('competence_evidence_sha256')]
    bymodel={e['model_id']:e for e in dynamic};assert len(dynamic)==3
    p=policy();p.update(mode='DUAL',author=bymodel['claude-sonnet-5-5']['id'],evaluator=bymodel['gpt-6.1-sol']['id'],secondary_evaluator=bymodel['fixture-independent-judge']['id'],refinement=True,cap_micro_usd=8000000)
    headings=workspace.profile_row(root)['required_headings'];raw='\n'.join('## '+v+'\nPropuesta documentada número '+str(i)+'.' for i,v in enumerate(headings));calls=[];packets=[]
    def spy(identity,body,key):
        wire=json.loads(body);user=wire['input'] if provider_kind(identity)=='openai-responses' else wire['messages'][0]['content'];packet=json.loads(user) if user.startswith('{') else {}
        if 'alias' in packet:
            changed='revisada' in packet['raw'];role=('REEVAL_' if changed else 'EVALUATOR_')+('SECONDARY' if wire['model']=='fixture-independent-judge' else 'PRIMARY');packets.append(packet)
            rows=[dict(slot=s,score=4,severity='NONE',kind='QUOTE',quote='Propuesta '+('revisada' if changed else 'documentada')+' número 0.',reason='Fixture only',finding='') for s in packet['rubric_slots']]
            if not changed:rows[0].update(score=3,severity='HIGH',finding='Fixture content issue')
            text=json.dumps({**{k:packet[k] for k in ('alias','commitment','rubric_version')},'intent':'AUTHORING_PASS','fidelity':'PASS','coverage':'PASS','authority':'PASS','structural':'PASS','rows':rows},ensure_ascii=False)
        elif 'targets' in packet:role='REFINER';text=json.dumps({'edits':[{'old':'Propuesta documentada número 0.','new':'Propuesta revisada número 0.'}]})
        else:role='AUTHOR';text=raw
        calls.append(role)
        if provider_kind(identity)=='openai-responses':return canonical({'id':'fixture-response-'+str(len(calls)),'model':wire['model'],'status':'completed','service_tier':'default','output':[{'type':'message','content':[{'type':'output_text','text':text}]}],'usage':{'input_tokens':100,'output_tokens':20,'input_tokens_details':{'cached_tokens':0,'cache_write_tokens':0}}})
        return canonical({'id':'fixture-response-'+str(len(calls)),'model':wire['model'],'stop_reason':'end_turn','content':[{'type':'text','text':text}],'usage':{'input_tokens':100,'output_tokens':20,'cache_read_input_tokens':0,'cache_creation_input_tokens':0}})
    monkeypatch.setattr(authoring_e,'_https_post',spy)
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':p});assert r.status_code==200,r.text
    projection=r.json()['data']['authoring_e'];assert projection['status']=='READY_E',projection.get('next_action')
    r=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':projection['binding_sha256']});assert r.status_code==200,r.text
    assert calls==['AUTHOR','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY','REFINER','REEVAL_PRIMARY','REEVAL_SECONDARY'],r.text
    assert all('score' not in packet and 'reports' not in packet and 'author' not in packet for packet in packets)
    assert c.post(ROUTE,headers=h,json={'mode':'IE_E','e_binding':projection['binding_sha256']}).status_code==200 and len(calls)==6
    from test_ie_int04_i01_focal_operations import operation
    from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
    from devpilot_core.application.historical_authoring_import import verify_export
    exported=operation(c,h,'export_result');assert exported.status_code==200,exported.text
    payload=exported.json()['data']['operation_result'];assert verify_export(payload)
    import pytest
    with pytest.raises(ValueError):verify_export({**payload,'result':{'raw':'tampered'}})
    act,db,result=workspace.paths(root,target.name);old_result=result.read_bytes();old_act=act.read_bytes()
    assert operation(c,h,'authorize_unblind',{'expected_binding':sha(old_act),'confirmed':True}).status_code==409
    from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
    from dataclasses import replace
    repo=WorkspaceEngineeringStateRepository(root,registry_path=workspace.legacy.REG);state=repo.load(target.name)
    source='fixture-independent-review';relative='docs/validation/'+source+'.json';path=target/relative;path.parent.mkdir(parents=True,exist_ok=True)
    record=json.loads(old_result)['result'];path.write_bytes(canonical({'binding':sha(old_act),'result_sha256':workspace.digest(record),'independent_reviewer':'independent-human-fixture','resolutions':[]}))
    row={**state.artifacts[0],'artifact_id':source,'artifact_type':'independent-review','source_ref':relative,'fingerprint':sha(path.read_bytes()),'authority_rank':80,'lifecycle':'FROZEN','namespace':'project'}
    repo.save(replace(state,sequence=state.sequence+1,artifacts=state.artifacts+(row,),source_fingerprints=state.source_fingerprints+({'source_ref':relative,'sha256':row['fingerprint']},)),expected_sequence=state.sequence)
    action={'expected_binding':sha(old_act),'confirmed':True,'evidence_source_id':source}
    resolved=operation(c,h,'resolve_discrepancy',action);assert resolved.status_code==200,resolved.text
    assert resolved.json()['data']['operation_result']['quality_status_unchanged']==record['status']
    unblind=operation(c,h,'authorize_unblind',action);assert unblind.status_code==200,unblind.text
    assert unblind.json()['data']['operation_result']['status']=='UNBLIND_AUTHORIZED' and result.read_bytes()==old_result and len(calls)==6
    spent=DurableAuthoringBudget(db,workspace=target.name,cap=8000000).view()['held_or_settled_micro_usd']
    successor={**p,'sources':{}}
    body={'confirmed':True,'expected_binding':projection['binding_sha256'],'reason':'Explicit fixture successor preserves prior costs.','policy':successor}
    assert operation(c,h,'new_cycle',{**body,'confirmed':False}).status_code==409
    assert operation(c,h,'new_cycle',{**body,'policy':{**successor,'cap_micro_usd':9000000}}).status_code==409
    response=operation(c,h,'new_cycle',body);assert response.status_code==200,response.text
    assert act.read_bytes()!=old_act and not result.exists()
    assert (act.parent/'history'/sha(old_act)/'result.json').read_bytes()==old_result
    assert DurableAuthoringBudget(db,workspace=target.name,cap=8000000).view()['held_or_settled_micro_usd']==spent and len(calls)==6
    high={'q2_scope_decisions':{target.name:{'risk':'high'}}};decision=mode_policy(root,target.name,'SINGLE_PILOT_UNCALIBRATED',high)
    assert not decision['allowed'] and decision['required']=='DUAL' and not decision['calibrated']
