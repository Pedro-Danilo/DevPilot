"""Focal v10.1: provenance, exact legacy replay and occupied workspace. No network."""
import json,time,copy
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import pytest
from devpilot_core.application import authoring_quality_e as q,authoring_engine_e as engine,authoring_workspace_e as workspace
from devpilot_core.policy.authoring_budget import canonical,sha,digest
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from devpilot_core.modeling.authoring_e import EAuthorization,ERequest,request_fingerprint
from devpilot_core.rag.authoring_context import _plan
from test_ie_int02_i04_quality import integrated,sandbox
from test_ie_int04_i01_e import openai,claude,ROOT,H
from test_ie_int04_i01_token_scope_v9 import representative,install_equivalent_technical,configuration,ROUTE

def auth_for(ctx):
    t,p,e=q.context_parts(ctx)
    return EAuthorization(t['key']['workspace_id'],e['source_set_sha256'],H,(('AUTHOR','openai'),('EVALUATOR_PRIMARY','anthropic')),int(time.time())+300,'OWNER_AUTHORIZED_B_STAGING',True)

def altered(ctx,field,value):
    data=json.loads(ctx.common);data['EvidencePack']['sources'][0]['meta'][field]=value
    ss=digest([s['meta'] for s in data['EvidencePack']['sources']]);data['EvidencePack']['source_set_sha256']=ss;data['TaskBrief']['source_set_sha256']=ss
    nav=json.loads(ctx.q0);nav['source_set_sha256']=ss
    common=canonical(data);q0=canonical(nav)
    return replace(ctx,common=common,q0=q0,a0=_plan('A0',common,q0,ss,ctx.a0.budget),b0=_plan('B0-H',common,q0,ss,ctx.b0.budget),evidence_pack_sha256=sha(canonical(data['EvidencePack'])))

def test_q2_reeval_share_only_authorized_provenance(integrated):
    ctx,*_=integrated;auth=auth_for(ctx);_,_,ep=q.context_parts(ctx)
    packets=[]
    for role in ('EVALUATOR_PRIMARY','REEVAL_PRIMARY'):
        packet,req=q.evaluation_request(b'Literal candidate.',ctx,cycle='c',role=role,provider='anthropic',auth=auth)
        packets.append(packet)
        assert packet['evidence_projection_version']==2 and req.system==q.EVAL_SYSTEM_V2
        for source,original in zip(packet['sources'],ep['sources']):
            assert source=={'id':original['meta']['source_id'],'text':original['literal_source_data'],**{k:original['meta'][k] for k in ('locator','physical_sha256','version')}}
            assert not any(k in source for k in ('workspace_id','authority','root','credentials'))
    assert packets[0]['sources']==packets[1]['sources']
    assert packets[0]['commitment']!=packets[1]['commitment']
    loc=packets[0]['sources'][0]['locator']
    assert loc in ctx.a0.user and 'docs/invented-source.txt' not in [s['locator'] for s in packets[0]['sources']]
    assert 'invented-id' not in [s['id'] for s in packets[0]['sources']]

@pytest.mark.parametrize('field,value,code',[
 ('locator','C:/Users/private/source.txt','LOCATOR_UNSAFE'),
 ('locator','docs/../foreign/source.txt','LOCATOR_UNSAFE'),
 ('locator','docs/source.txt?api_key=secret','LOCATOR_UNSAFE'),
 ('locator','docs/sk-secret-value.txt','BLIND_IDENTITY_REVIEW'),
 ('workspace_id','another-workspace','WORKSPACE'),
 ('version','engineering-state:1 password=secret','METADATA_UNSAFE'),
])
def test_unsafe_metadata_fails_closed(integrated,field,value,code):
    ctx,*_=integrated;ctx=altered(ctx,field,value)
    with pytest.raises(ValueError,match=code):q.packet_e(b'Literal.',ctx,cycle='c',role='REEVAL_PRIMARY')

def test_exact_legacy_fingerprint_new_dispatch_and_drift(integrated):
    ctx,*_=integrated;auth=auth_for(ctx);raw=b'Literal.'
    old=q.packet_e(raw,ctx,cycle='c',role='EVALUATOR_PRIMARY',projection_version=1)
    req=ERequest('EVALUATOR_PRIMARY','anthropic',q.EVAL_SYSTEM,canonical(old).decode(),engine.EVAL_CAP,auth.source_set_sha256)
    fingerprint=request_fingerprint(req,auth)
    packet,replay=q.evaluation_request(raw,ctx,cycle='c',role=req.role,provider=req.provider,auth=auth,stored_request=fingerprint)
    assert packet==old and replay==req and all(set(s)=={'id','text'} for s in packet['sources'])
    new,newreq=q.evaluation_request(raw,ctx,cycle='c',role=req.role,provider=req.provider,auth=auth)
    assert request_fingerprint(newreq,auth)!=fingerprint
    for changed in (b'Other RAW.',):
        with pytest.raises(ValueError,match='STORED_RECEIPT_DRIFT'):q.evaluation_request(changed,ctx,cycle='c',role=req.role,provider=req.provider,auth=auth,stored_request=fingerprint)

def test_engine_replays_legacy_without_transport(integrated,tmp_path,monkeypatch):
    ctx,*_=integrated;auth=auth_for(ctx);_,profile,_=q.context_parts(ctx)
    raw='\n'.join('## '+h+'\nPropuesta documentada número '+str(i)+'.' for i,h in enumerate(profile['required_headings']))
    calls=[]
    monkeypatch.setenv('OPENAI_API_KEY','spy-key-a');monkeypatch.setenv('ANTHROPIC_API_KEY','spy-key-b')
    def post(provider,body,key):
        calls.append(provider)
        if provider=='openai':return openai(raw)
        packet=json.loads(json.loads(body)['messages'][0]['content'])
        assert 'evidence_projection_version' not in packet
        response={k:packet[k] for k in ('alias','commitment','rubric_version')}
        response.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot=s,score=4,severity='NONE',kind='QUOTE',quote='Propuesta documentada número 0.',reason='Synthetic plumbing fixture.',finding='') for s in packet['rubric_slots']])
        return claude(json.dumps(response))
    ledger=DurableAuthoringBudget(tmp_path/'legacy.sqlite',workspace=auth.workspace,cap=3000000)
    original=q.evaluation_request
    def legacy(raw,ctx,**kw):
        packet=q.packet_e(raw,ctx,cycle=kw['cycle'],role=kw['role'],projection_version=1)
        return packet,ERequest(kw['role'],kw['provider'],q.EVAL_SYSTEM,canonical(packet).decode(),engine.EVAL_CAP,auth.source_set_sha256)
    monkeypatch.setattr(q,'evaluation_request',legacy)
    first=engine.run(ctx,ledger,auth,root=ROOT,post=post)
    assert calls==['openai','anthropic'] and first['adjudication']['thresholds_satisfied']
    monkeypatch.setattr(q,'evaluation_request',original)
    def forbidden(*a,**kw):raise AssertionError('Replay must not dispatch')
    again=engine.run(ctx,ledger,auth,root=ROOT,post=forbidden)
    assert again['q2']==first['q2'] and again['q2_receipt']==first['q2_receipt'] and calls==['openai','anthropic']

def test_busy_fence_is_authoritative_across_threads(tmp_path):
    from devpilot_core.workspace.runtime_fence import runtime_fence
    ws='fixture';name='authoring-'+sha(ws.encode())[:24]
    assert not workspace.operation_active(tmp_path,ws)
    with runtime_fence(tmp_path,exclusive=True,name=name):
        with ThreadPoolExecutor(1) as pool:assert pool.submit(workspace.operation_active,tmp_path,ws).result()
    assert not workspace.operation_active(tmp_path,ws)

def test_real_reasons_remain_review_without_content_recovery(integrated):
    # Reproduce the real score/severity/flags and exact finding, not a new
    # evaluator verdict. This fixture cannot promote the historical candidate.
    ctx,*_=integrated;_,p,_=q.context_parts(ctx);raw=b'docs/00_intake/business-need.txt'
    report={'raw_sha256':sha(raw),'intent':'AUTHORING_PASS','fidelity':'REVIEW_REQUIRED','coverage':'PASS','authority':'PASS','structural':'PASS','rows':[
        {'slot':s,'score':3 if s=='source_traceability' else 4,'severity':'MEDIUM' if s=='source_traceability' else 'NONE','kind':'QUOTE','quote':raw.decode(),'byte_start':0,'finding':'Las rutas físicas de los archivos no figuran en las fuentes suministradas, que solo traen id y texto. Esas rutas podrían ser una procedencia inventada; hay que verificarlas. Las citas por id sí son correctas.' if s=='source_traceability' else ''}
        for s in p['rubric_slots']]}
    assert 'source_traceability' in p['rubric_slots'] and len(p['rubric_slots'])==10
    verdict=q.adjudicate_e({'raw_sha256':sha(raw),'status':'REVIEW_REQUIRED','findings':[]},{'EVALUATOR_PRIMARY':report},p['rubric_slots'],mode=engine.SINGLE,material_slots=p['rubric_slots'])
    assert not verdict['thresholds_satisfied']
    assert set(verdict['reasons'])=={'FIDELITY_REVIEW_REQUIRED','MEAN_BELOW_4','MATERIAL_BELOW_4','MEDIUM_REVIEW_REQUIRED'}
    assert len(q.refinement_targets(report))==1
    # The engine's allowlist excludes FIDELITY_REVIEW_REQUIRED.
    assert 'FIDELITY_REVIEW_REQUIRED' in verdict['reasons']

def test_busy_reload_rejects_mutations_and_keeps_read_query(representative,monkeypatch):
    from threading import Event
    from devpilot_core.modeling import authoring_e
    root,target,client,headers,parent,proof=representative
    install_equivalent_technical(root,parent,proof)
    policy=configuration(False)
    response=client.post(ROUTE,json={'mode':'IE_E','e_action':'configure','e_policy':policy},headers=headers)
    assert response.status_code==200,response.text
    binding=response.json()['data']['authoring_e']['binding_sha256'];started=Event();release=Event();calls=[]
    def blocked(provider,body,key):
        calls.append(provider);started.set();assert release.wait(20)
        raise TimeoutError('fixture response uncertain')
    monkeypatch.setattr(authoring_e,'_https_post',blocked)
    with ThreadPoolExecutor(1) as pool:
        pending=pool.submit(client.post,ROUTE,json={'mode':'IE_E','e_binding':binding},headers=headers)
        try:
            assert started.wait(15)
            for _ in range(2):
                response=client.get('/api/v1/guided-sdlc/pre-code',headers=headers)
                assert response.status_code==200,response.text
                e=response.json()['data']['pre_code']['authoring_e']
                assert e['status']=='E_CYCLE_RUNNING' and e['configuration_read_only'] and not e['allowed_actions']
            for body in ({'mode':'IE_E','e_binding':binding},{'mode':'IE_E','e_action':'reconfigure','e_binding':binding,'e_policy':policy}):
                assert client.post(ROUTE,json=body,headers=headers).status_code==409
        finally:release.set()
        pending.result()
    assert calls==['openai']
    e=client.get('/api/v1/guided-sdlc/pre-code',headers=headers).json()['data']['pre_code']['authoring_e']
    assert 'generate' not in e['allowed_actions'] and e['configuration_read_only']

def test_optional_released_and_uncertain_roles_never_reopened(tmp_path):
    ledger=DurableAuthoringBudget(tmp_path/'optional.sqlite',workspace='w',cap=1000)
    ledger.reserve('c'*64,H,{'AUTHOR':100,'EVALUATOR_PRIMARY':100,'REFINER':100,'REEVAL_PRIMARY':100})
    ledger.claim('c'*64,'REFINER','d'*64,100,binding=H)
    ledger.release_unused('c'*64)
    assert ledger.read_attempt('c'*64,'REFINER')['status']=='INTENT'
    assert ledger.read_attempt('c'*64,'REEVAL_PRIMARY')['status']=='RELEASED'
    for role in ('REFINER','REEVAL_PRIMARY'):
        with pytest.raises(ValueError):ledger.claim('c'*64,role,'d'*64,100,binding=H)

def test_fabricated_source_id_is_still_blocked(integrated):
    ctx,root,*_=integrated
    report=q.q1_e(b'[[invented-id:L1]]',ctx,completed=True,root=root)
    assert any(f['code']=='FORGED_CITATION' for f in report['findings'])
    assert not report['eligible_for_q2']
