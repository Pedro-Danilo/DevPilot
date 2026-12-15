"""Real-size successor context and ordinary E continuation. No real model call."""
from pathlib import Path
import json,time,pytest
from devpilot_core.application import authoring_workspace_e as ws
from devpilot_core.policy.authoring_budget import sha,digest
from test_ie_int04_i01_e import openai

ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('external,successor,expected', [(True,True,65536),(False,True,24000),(True,False,24000)])
def test_profile_bound_and_legacy_preserved(monkeypatch,external,successor,expected):
    monkeypatch.setattr(ws,'selected_target',lambda *args: {'x':1} if successor else None)
    monkeypatch.setattr(ws,'dependencies',lambda root:{'max_context_tokens':16384})
    assert ws._upstream_byte_limit(ROOT,external=external)==expected
    ws._validate_upstream_budget(ROOT,{'a':b'a'*(expected-4),'b':b'b'*4},external=external)
    with pytest.raises(ValueError,match='E_UPSTREAM_BUDGET'):
        ws._validate_upstream_budget(ROOT,{'a':b'a'*(expected-4),'b':b'b'*5},external=external)


def test_token_rounding_independent_of_byte_budget(monkeypatch):
    monkeypatch.setattr(ws,'selected_target',lambda *args:{'x':1})
    monkeypatch.setattr(ws,'dependencies',lambda root:{'max_context_tokens':2})
    with pytest.raises(ValueError,match='E_UPSTREAM_BUDGET'):
        ws._validate_upstream_budget(ROOT,{'a':b'12345','b':b'1'},external=True)


def sized_document(headings,size):
    # Unique literal witness; no secrets, fake approvals or copied business data.
    text='\n'.join('## '+h+'\nPropuesta controlada '+str(i)+'.' for i,h in enumerate(headings))+'\n'
    # Keep physical byte count predictable and text syntactically valid.
    suffix='\nParrafo de prueba para dimensionar contexto. No acredita hechos reales.\n'
    text+=suffix*((size-len(text.encode()))//len(suffix))
    remaining=size-len(text.encode())
    if remaining: text+= ' '*(remaining-1)+'\n'
    assert len(text.encode())==size
    return text

from dataclasses import replace
from test_ie_int02_i02_context import sandbox
from test_ie_int02_i01_identity import ROWS,resolved
from test_ie_int04_i02_def import pilot,extend,resolver,keys
from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
from devpilot_core.validation.authoring_identity import SourceRequest,IdentityBlock,AuthoringIntent
from devpilot_core.rag.authoring_context import TaskBrief,ProfileBinding,ContextBudgetPlan
from devpilot_core.rag.context_pack_v2 import ContextPackV2Builder
from devpilot_core.application import authoring_engine_e as engine,authoring_quality_e as quality
from devpilot_core.modeling.authoring_role_binding import ARTIFACT_SCOPE,ROUTES
from devpilot_core.modeling.authoring_token_scope import successor_refinement_input_upper

@pytest.mark.parametrize('family,sizes',[('product-vision',(15202,15055,65)),('mvp-scope',(30322,4096,65))])
def test_real_reader_context_and_wire(sandbox,pilot,family,sizes,monkeypatch):
    root,reader,principal,_=sandbox
    p=next(x for x in json.loads((root/'docs/validation/product_definition_dependency_profiles.json').read_bytes())['variants'] if x['artifact_type']==family)
    descriptor={'root':str(root.resolve()),'artifact_key':{'semantic_type':family},'dependency_profile_id':p['profile_id'],'dependency_profile_version':p['profile_version']}
    tok=ws._TARGET.set(descriptor)
    try:
        state_repo=WorkspaceEngineeringStateRepository(root);state=state_repo.load('ws-a');art=[];fps=[];req=[];expected={}
        for dep,size in zip(p['required_upstream'],sizes):
            sid=dep['artifact_type'];rel='docs/'+sid+'.md';raw=sized_document(['Fuente '+sid],size).encode();(root/'ws/a'/rel).write_bytes(raw);h=sha(raw);expected[sid]=raw
            art.append({'artifact_id':sid,'lifecycle':'FROZEN','source_ref':rel,'fingerprint':h});fps.append({'source_ref':rel,'sha256':h});req.append(SourceRequest('ws-a',sid,h,state.sequence+1))
        state_repo.save(replace(state,sequence=state.sequence+1,artifacts=tuple(art),source_fingerprints=tuple(fps)),expected_sequence=state.sequence)
        with pytest.raises(IdentityBlock,match='CONTEXT_INSUFFICIENT: BUDGET'):reader._authorize_sources_snapshot(principal,'ws-a',tuple(req),max_total_bytes=24000)
        meta,raws=reader._authorize_sources_snapshot(principal,'ws-a',tuple(req),max_total_bytes=ws._upstream_byte_limit(root,external=True));assert raws==expected
        ws._validate_upstream_budget(root,raws,external=True)
        row=next(x for x in ROWS if x['semantic_type']==family);pr=resolved(row);links,facets=ws.navigation_links([],pr.obligations,raws,strategy='A0')
        brief=TaskBrief('real-size-test',AuthoringIntent(family,'CREATE_NEW_DOCUMENT',pr.obligations,('No inventar hechos',),pr.profile_version),'Redactar '+family,'Owner',('Distinguir hechos y propuestas',),tuple(raws),facets,())
        ctx=ContextPackV2Builder(root).build_authoring(authority=reader,principal=principal,key=pr.key,binding=ProfileBinding(pr.catalog_sha256,pr.profile_version,pr.rubric_version),brief=brief,requests=tuple(req),links=links,budget=ContextBudgetPlan(100000,50000,engine.AUTHOR_CAP,'a'*64),enabled=True)
        assert {s['meta']['source_id']:s['literal_source_data'].encode() for s in json.loads(ctx.common)['EvidencePack']['sources']}==expected
        route_root,old=pilot;b=extend(route_root,old);key=next(k for k in keys() if k['semantic_type']==family);routes,denied=resolver(route_root,b,key);assert not denied
        auth=next(k for k,r in routes.items() if 'AUTHOR' in r['roles']);judge=next(k for k,r in routes.items() if 'EVALUATOR_PRIMARY' in r['roles'])
        import shutil
        dest=route_root/'.devpilot/modeling/token_budget_policy.json';shutil.copyfile(ROOT/'.devpilot/modeling/token_budget_policy.json',dest)
        role_scope=ARTIFACT_SCOPE.set({"artifact_key":pr.key.__dict__,"binding_sha256":"a"*64,"stage_id":family})
        try:
            author,caps=engine.plan(ctx,root=route_root,refinement=True,author_provider=auth,evaluator_provider=judge,refiner_provider=auth)
            future=successor_refinement_input_upper(route_root,author,{'EVALUATOR_PRIMARY':(judge,engine.EVAL_CAP),'REFINER':(auth,engine.REFINE_CAP),'REEVAL_PRIMARY':(judge,engine.EVAL_CAP)})
            candidate=sized_document(row['required_headings'],14905).encode();_,q=quality.evaluation_request(candidate,ctx,cycle='fixture',role='EVALUATOR_PRIMARY',provider=judge,auth=None)
            print(f'{family}: sources={sum(sizes)} author={author.upper()} q2={q.upper()} future={future} reserve={sum(caps.values())}')
            from devpilot_core.modeling.authoring_token_scope import check_successor_q2_capacity,ERoutePreflightDenied
            assert q.upper()>future and sum(caps.values())<=2000000
            with pytest.raises(ERoutePreflightDenied,match='E_Q2_CAPACITY_FORECAST'):
                check_successor_q2_capacity(ctx,(('EVALUATOR_PRIMARY',judge),),{'roles':{'EVALUATOR_PRIMARY':{'input_upper':future}}})
            author2,caps2=engine.plan(ctx,root=route_root,refinement=False,author_provider=auth,evaluator_provider=judge)
            future2=successor_refinement_input_upper(route_root,author2,{'EVALUATOR_PRIMARY':(judge,engine.EVAL_CAP)})
            assert q.upper()<=future2 and sum(caps2.values())<=2000000 and max(caps2.values())<=500000
            check_successor_q2_capacity(ctx,(('EVALUATOR_PRIMARY',judge),),{'roles':{'EVALUATOR_PRIMARY':{'input_upper':future2}}})
            from devpilot_core.modeling.authoring_token_scope import evaluation_capacity_scenarios, evaluation_capacity_forecast
            forecast_plan={'roles':{'EVALUATOR_PRIMARY':{'input_upper':future2,'output_upper':engine.EVAL_CAP,'cost_reserve_micro_usd':caps2['EVALUATOR_PRIMARY']}}}
            reports=evaluation_capacity_scenarios(ctx,(('EVALUATOR_PRIMARY',judge),),forecast_plan)
            assert [x['raw_bytes'] for x in reports]==[16384,21504,32768,49152]
            assert reports[0]['roles'][0]['allowed'] is True
            assert all(x['roles'][0]['model_calls']==0 for x in reports)
            actual=evaluation_capacity_forecast(candidate,ctx,(('EVALUATOR_PRIMARY',judge),),forecast_plan)[0]
            assert actual['input_upper']==q.upper() and actual['allowed']
            reduced={'roles':{'EVALUATOR_PRIMARY':{'input_upper':future2,'cost_reserve_micro_usd':1}}}
            assert evaluation_capacity_forecast(candidate,ctx,(('EVALUATOR_PRIMARY',judge),),reduced)[0]['reason']=='E_PHASE_COST_RESERVE'

            print(f'{family} two-role: Q2={q.upper()} future={future2} reserve={sum(caps2.values())}')
            # Exercise actual durable AUTHOR/Q2, including no duplicate dispatch.
            from devpilot_core.modeling.authoring_e import EAuthorization
            from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
            from test_ie_int04_i01_e import claude
            roles=(('AUTHOR',auth),('EVALUATOR_PRIMARY',judge));token=EAuthorization('ws-a',meta['source_set_sha256'],'a'*64,roles,int(time.time())+300,'OWNER_AUTHORIZED_WORKSPACE_STAGING',True)
            ledger=DurableAuthoringBudget(root/'test-ledger.sqlite',workspace='ws-a',cap=2000000)
            monkeypatch.setenv('OPENAI_API_KEY','fixture-spy-a');monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-spy-b');calls=[]
            def spy(identity,body,credential):
                calls.append(identity)
                if identity==auth:return openai(candidate.decode())
                packet=json.loads(json.loads(body)['messages'][0]['content']);ans={k:packet[k] for k in ('alias','commitment','rubric_version')}
                ans.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot=x,score=4,severity='NONE',kind='QUOTE',quote='Propuesta controlada 0.',reason='Fixture sin credito profesional',finding='') for x in packet['rubric_slots']]);return claude(json.dumps(ans))
            result=engine.run(ctx,ledger,token,root=ROOT,post=spy);assert result['status']=='TEST_ONLY_E_OPERATIONAL_PILOT_WITH_FINDINGS',result
            assert calls==[auth,judge] and result['raw'].encode()==candidate
            assert engine.run(ctx,ledger,token,root=ROOT,post=spy)['raw']==result['raw'] and len(calls)==2

        finally:ARTIFACT_SCOPE.reset(role_scope);ROUTES.set({})
        (root/'ws/a'/art[0]['source_ref']).write_bytes(b'changed')
        with pytest.raises(IdentityBlock,match='SOURCE_AUTHORITY_BLOCK'):reader._authorize_sources_snapshot(principal,'ws-a',tuple(req),max_total_bytes=65536)
    finally:ws._TARGET.reset(tok)
