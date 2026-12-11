"""Runtime Settings registration, canonical roles and exact 2/4-call fixtures.

Only the first two names come from the accredited live catalogue. Names with
fixture- prefixes, rates and competence documents are explicitly synthetic.
No model name, price, credential or authority is added to the industrial data.
"""
import json,time,os
from copy import deepcopy
from pathlib import Path
import pytest
from test_ie_int04_i01_workspace_e import workspace_runtime,ROUTE
from test_ie_int04_i01_focal_operations import policy,operation
from devpilot_core.application import authoring_workspace_e as workspace
from devpilot_core.modeling import authoring_e
from devpilot_core.modeling.authoring_role_binding import provider_kind,mode_policy
from devpilot_core.policy.authoring_budget import canonical,sha

SETTINGS='/api/v1/settings/model-gateway/external-catalogue'
ROLES=['AUTHOR','REFINER','EVALUATOR_PRIMARY','REEVAL_PRIMARY']

def configuration_fixture(root,ws):
    cat=json.loads((root/workspace.legacy.CATALOG).read_bytes());pilot=json.loads((root/workspace.legacy.POLICY).read_bytes())['authoring_e_staging']
    bundle={'models':[],'access_routes':[],'providers':[],'role_authorities':[]}
    accredited={provider:row['model'] for provider,row in pilot['providers'].items()}
    specs=[(mid,provider,mid,mid) for provider,mid in accredited.items()]
    specs += [('fixture-e-openai-distinct','openai','fixture-e-openai-distinct','fixture-v1'),('fixture-e-anthropic-distinct','anthropic','fixture-e-anthropic-distinct','fixture-v1'),('fixture-e-other-vendor','fixture-compatible-vendor','fixture-e-other-vendor','fixture-v1'),('fixture-gpt-alias','fixture-reseller',accredited['openai'],accredited['openai'])]
    for mid,provider,canonical_id,version in specs:
        template_provider='anthropic' if provider=='anthropic' else 'openai'
        template_mid=accredited[template_provider]
        model=deepcopy(next(m for m in cat['models'] if m['model_id']==template_mid));model.update(model_id=mid,provider_id=provider,canonical_model_id=canonical_id,model_version=version,model_family='fixture-family-'+canonical_id)
        price={'currency':'USD','state':'known','input_per_1k_usd':0.002,'output_per_1k_usd':0.01,'cache_read_per_1k_usd':0.0001,'cache_write_per_1k_usd':0.004}
        if mid.startswith('fixture-e-'):price.update(input_per_1k_usd=.003,output_per_1k_usd=.016,cache_write_per_1k_usd=.006)
        model['cost']=deepcopy(price);bundle['models'].append(model)
        route=deepcopy(next(r for r in cat['access_routes'] if r['model_id']==template_mid));route.update(model_id=mid,provider_id=provider,access_route_id='fixture-config-'+mid);bundle['access_routes'].append(route)
        if provider not in {r['provider_id'] for r in cat['providers']} and provider not in {r['provider_id'] for r in bundle['providers']}:
            bundle['providers'].append({'provider_id':provider,'provider_kind':'api','external_api':True,'runtime_enabled':False,'reason':'Synthetic offline compatible transport fixture'})
        transport='anthropic-messages' if template_provider=='anthropic' else 'openai-responses'
        endpoint='https://'+template_provider+'.fixture.invalid'+('/v1/messages' if template_provider=='anthropic' else '/v1/responses')
        secret_ref='ANTHROPIC_API_KEY' if template_provider=='anthropic' else 'OPENAI_API_KEY'
        proof={'status':'APPROVED','fixture_only':True,'model_id':mid,'canonical_model_id':canonical_id,'model_family':model['model_family'],'model_version':version,'provider_id':provider,'expires_at':int(time.time())+3600,'artifact_types':['product-vision'],'competence_verified':True,'privacy_terms_verified':True,'license_verified':True,'retention_verified':True,'independent_evidence_refs':['fixture-independent-evidence'],'roles':ROLES,'price_ref':'FIXTURE-PRICE-'+mid+'-'+version,'endpoint':endpoint,'secret_ref':secret_ref,'price':price,'workspace_ids':[ws],'data_classes':[workspace.DATA_CLASS]}
        ref='docs/validation/fixture-config-proof-'+mid+'-'+version+'.json';(root/ref).write_bytes(canonical(proof))
        bundle['role_authorities'].append({'model_id':mid,'model_version':version,'provider_id':provider,'transport':transport,'access_route':route['access_route_id'],'endpoint':endpoint,'roles':ROLES,'secret_ref':secret_ref,'price_ref':proof['price_ref'],'price':price,'context_tokens':200000,'max_input_tokens':128000,'max_output_tokens':64000,'authority_ref':ref,'authority_sha256':sha((root/ref).read_bytes())})
    return bundle,accredited

def register(c,h,bundle,revision):
    body={'bundle':bundle,'expected_revision':revision}
    r=c.post(SETTINGS,json=body,headers=h);assert r.status_code==200,r.text
    plan=r.json()['data'];assert plan['status']=='CONFIG_REVIEW_REQUIRED'
    r=c.post(SETTINGS,json={**body,'confirmed':True,'expected_plan_sha256':plan['plan_sha256']},headers=h);assert r.status_code==200,r.text
    assert r.json()['data']['status']=='CONFIG_REGISTERED_NOT_GRANTED' and r.json()['data']['restart_required'] is False
    return r.json()['data']['revision']

def spy_fixture(root,calls,state):
    raw='\n'.join('## '+v+'\nPropuesta documentada número '+str(i)+'.' for i,v in enumerate(workspace.profile_row(root)['required_headings']))
    def spy(identity,body,key):
        wire=json.loads(body);user=wire['input'] if provider_kind(identity)=='openai-responses' else wire['messages'][0]['content'];packet=json.loads(user) if user.startswith('{') else {}
        if 'alias' in packet:
            child='revisada' in packet['raw'];role='REEVAL_PRIMARY' if child else 'EVALUATOR_PRIMARY'
            rows=[dict(slot=s,score=4,severity='NONE',kind='QUOTE',quote='Propuesta '+('revisada' if child else 'documentada')+' número 0.',reason='Controlled offline fixture',finding='') for s in packet['rubric_slots']]
            if state.get('refine') and not child:rows[0].update(score=3,severity='HIGH',finding='Fixture focal content defect')
            text=json.dumps({**{k:packet[k] for k in ('alias','commitment','rubric_version')},'intent':'AUTHORING_PASS','fidelity':'PASS','coverage':'PASS','authority':'PASS','structural':'PASS','rows':rows},ensure_ascii=False)
        elif 'targets' in packet:role='REFINER';text=json.dumps({'edits':[{'old':'Propuesta documentada número 0.','new':'Propuesta revisada número 0.'}]})
        else:role='AUTHOR';text=raw
        calls.append({'role':role,'model_id':wire['model'],'route':identity})
        if provider_kind(identity)=='openai-responses':return canonical({'id':'fixture-response-'+str(len(calls)),'model':wire['model'],'status':'completed','service_tier':'default','output':[{'type':'message','content':[{'type':'output_text','text':text}]}],'usage':{'input_tokens':100,'output_tokens':20,'input_tokens_details':{'cached_tokens':0,'cache_write_tokens':0}}})
        return canonical({'id':'fixture-response-'+str(len(calls)),'model':wire['model'],'stop_reason':'end_turn','content':[{'type':'text','text':text}],'usage':{'input_tokens':100,'output_tokens':20,'cache_read_input_tokens':0,'cache_creation_input_tokens':0}})
    return spy

def test_settings_hot_registration_roles_refiner_sources_and_budget(workspace_runtime,monkeypatch):
    root,target,c,h=workspace_runtime;bundle,ids=configuration_fixture(root,target.name);before=(root/workspace.legacy.CATALOG).read_bytes();app_id=id(c.app);calls=[];state={}
    monkeypatch.setattr(authoring_e,'_https_post',spy_fixture(root,calls,state))
    assert c.post(SETTINGS,json={'bundle':bundle,'expected_revision':0},headers={'origin':h['origin']}).status_code==403
    bad=deepcopy(bundle);bad['api_key']='fixture-never-a-real-key';assert c.post(SETTINGS,json={'bundle':bad,'expected_revision':0},headers=h).status_code==409
    revision=register(c,h,bundle,0);assert revision==1 and id(c.app)==app_id and (root/workspace.legacy.CATALOG).read_bytes()==before and calls==[]
    bad_price=deepcopy(bundle);bad_price['models'][0]['cost']['state']='unknown'
    assert c.post(SETTINGS,json={'bundle':bad_price,'expected_revision':revision},headers=h).status_code==409
    bad_role=deepcopy(bundle);bad_role['role_authorities'][0]['roles'].append('UNAPPROVED_ROLE')
    assert c.post(SETTINGS,json={'bundle':bad_role,'expected_revision':revision},headers=h).status_code==409
    assert calls==[]
    options=workspace.configuration_options(root)['models'];models={m.get('model_id',m['id']):m for m in options if m['author_eligible'] and m['evaluator_eligible']}
    assert set(m['model_id'] for m in bundle['models'])<=set(models)
    assert all(m.get('provider_id',m['provider']) not in ('ollama','devpilot-local','lmstudio','consumer-web') for m in options)
    for a,j,r in [(ids['openai'],ids['openai'],None),(ids['openai'],'fixture-gpt-alias',None),(ids['openai'],ids['anthropic'],ids['anthropic'])]:
        p={**policy(),'author':models[a]['id'],'evaluator':models[j]['id'],'refinement':r is not None,**({'refiner':models[r]['id']} if r else {})}
        assert c.post(ROUTE,json={'mode':'IE_E','e_action':'configure','e_policy':p},headers=h).status_code==409
    assert calls==[]
    scenarios=[(ids['openai'],ids['anthropic'],None,'A0'),(ids['anthropic'],ids['openai'],None,'B0-H'),(ids['openai'],ids['anthropic'],ids['openai'],'A0'),(ids['anthropic'],ids['openai'],'fixture-e-anthropic-distinct','B0-H'),(ids['openai'],'fixture-e-openai-distinct',None,'A0'),('fixture-e-other-vendor',ids['anthropic'],None,'A0')]
    evidence=[];binding=None
    for a,j,r,strategy in scenarios:
        p=policy();p.pop('cap_micro_usd');p.update(author=models[a]['id'],evaluator=models[j]['id'],strategy=strategy,refinement=r is not None)
        if r:p['refiner']=models[r]['id']
        if binding:
            p['sources']={};response=operation(c,h,'new_cycle',{'confirmed':True,'expected_binding':binding,'reason':'Explicit offline fixture cycle for role matrix.','policy':p});d=response.json()['data']['operation_result'] if response.status_code==200 else {}
        else:
            response=c.post(ROUTE,json={'mode':'IE_E','e_action':'configure','e_policy':p},headers=h);d=response.json()['data']['authoring_e'] if response.status_code==200 else {}
        assert response.status_code==200,response.text;assert d['status']=='READY_E',d
        binding=d['binding_sha256'];assert d['budget_advisory'] is True and d['refinement']==bool(r)
        assert d['reserve_micro_usd']>=d['base_estimate_micro_usd']>0
        start=len(calls);state['refine']=bool(r)
        if not evidence:
            prior_key=os.environ.get('ANTHROPIC_API_KEY');monkeypatch.delenv('ANTHROPIC_API_KEY',raising=False)
            blocked=c.post(ROUTE,json={'mode':'IE_E','e_binding':binding},headers=h)
            assert blocked.status_code==409 and calls==[],blocked.text
            if prior_key is not None:monkeypatch.setenv('ANTHROPIC_API_KEY',prior_key)
        response=c.post(ROUTE,json={'mode':'IE_E','e_binding':binding},headers=h);assert response.status_code==200,response.text
        result=response.json()['data']['authoring_e'];expected=['AUTHOR','EVALUATOR_PRIMARY']+(['REFINER','REEVAL_PRIMARY'] if r else [])
        actual=calls[start:];assert [x['role'] for x in actual]==expected,(actual,response.text)
        assert actual[0]['model_id']==a and actual[1]['model_id']==j
        if r:assert actual[2]['model_id']==r and actual[3]['model_id']==j
        assert result['result']['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',result
        assert c.post(ROUTE,json={'mode':'IE_E','e_binding':binding},headers=h).status_code==200 and len(calls)==start+len(expected)
        evidence.append({'author':a,'evaluator':j,'refiner':r,'strategy':strategy,'calls':actual,'base':d['base_estimate_micro_usd'],'maximum':d['reserve_micro_usd'],'result':result['result']['status']})
    act,_,_=workspace.paths(root,target.name);act_bytes=act.read_bytes()
    # A harmless registration revision cannot silently renew consent or erase
    # an existing result; selected semantic role pins remain identical.
    revision=register(c,h,bundle,revision);assert act.read_bytes()==act_bytes
    observed=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['authoring_e'];assert observed['binding_sha256']==binding and observed['result']
    no_material=mode_policy(root,'no-material-fixture','SINGLE_PILOT_UNCALIBRATED',{})
    assert no_material['allowed'] and not no_material['execution_authorized'] and no_material['prospective_amendment']
    high=mode_policy(root,target.name,'SINGLE_PILOT_UNCALIBRATED',{'q2_scope_decisions':{target.name:{'risk':'high'}}});assert not high['allowed']
    assert (root/workspace.legacy.CATALOG).read_bytes()==before
    if os.environ.get('I41_TEST_EVIDENCE_DIR'):
        out=Path(os.environ['I41_TEST_EVIDENCE_DIR']);(out/'C_ROLE_FIXTURE.json').write_text(json.dumps({'root':str(root),'target':str(target),'app_identity_unchanged':id(c.app)==app_id,'registration_revision':revision,'scenarios':evidence,'calls_total':len(calls),'external_posts':0,'real_cost_micro_usd':0,'base_catalogue_unchanged':True,'mode_without_material':no_material,'high_risk':high},ensure_ascii=False,indent=2),encoding='utf-8')
