"""Five profiles on PRODUCT's common D/E ports; E is simulated transport only.

Port coverage and the ordinary manual/import lifecycle are reported separately.
No professional credit, production E grant or GINT04 acceptance is inferred.
"""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json,os,time,shutil
import pytest
from devpilot_core.application.pre_code_wizard_service import PreCodeWizardApplicationService as Wizard
from devpilot_core.application import authoring_engine_e as engine_e,authoring_quality_e as quality_e
from devpilot_core.modeling.authoring_e import EAuthorization
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from devpilot_core.policy.authoring_budget import AuthoringDenied,sha,digest
from devpilot_core.validation.authoring_identity import IdentityBlock
from test_ie_int02_i02_context import sandbox,setup,build
import test_ie_int02_i04_quality as quality_fixture
from test_ie_int02_i04_quality import witnesses,reviewer_specs
from test_ie_int02_i05_engine import start,evaluate,proposal
from test_ie_int02_i01_identity import ROWS
from test_ie_int04_i01_e import openai,claude

FIVE=ROWS[:5]

@pytest.fixture(params=FIVE,ids=[r['semantic_type'] for r in FIVE])
def family_engine(request,sandbox,monkeypatch):
    # Reuse the existing integrated fixture and real ports, selecting only its
    # profile row before fixture construction; no new per-document runner.
    monkeypatch.setattr(quality_fixture,'ROWS',[request.param])
    return request.param,quality_fixture.integrated.__wrapped__(sandbox,monkeypatch)

def record(family,kind,payload,raw=None):
    directory=os.environ.get('I42B_TEST_EVIDENCE')
    if not directory:return
    folder=Path(directory)/'family_observations';folder.mkdir(parents=True,exist_ok=True)
    if raw is not None:
        (folder/(family+'-'+kind+'.raw')).write_bytes(raw)
        payload={**payload,'raw_sha256':sha(raw),'raw_bytes':len(raw)}
    (folder/(family+'-'+kind+'.json')).write_text(json.dumps(payload,ensure_ascii=False,indent=2,default=str),encoding='utf8')

def test_five_profiles_common_d_port(family_engine):
    row,data=family_engine;ctx=data[0];common=json.loads(ctx.common)
    assert common['TaskBrief']['artifact_type']==row['semantic_type']
    assert common['TaskBrief']['required_obligations']==row['obligations']
    assert common['profile']['rubric_slots']==row['rubric']['slots']
    source=common['EvidencePack']['sources'][0]
    assert source['meta']['physical_sha256']==sha(source['literal_source_data'].encode())
    rd=start(data);ev,w,cw,rs=evaluate(data,rd);review=proposal(data,rd,ev,w,cw,rs)
    assert rd.candidate.raw==rd.receipt['raw_bytes']
    assert ev['q1']['status']=='Q1_PASS_OBJECTIVE_ONLY'
    assert ev['q2']['d_status']=='D_RECONCILED_PHYSICAL_ONLY' and not ev['q2']['professional_verified']
    assert review['status']=='REVIEW_REQUIRED' and not review['source_write_allowed']
    assert review['freeze_proposal']['approval_id'] is None
    record(row['semantic_type'],'D',{'profile':row['profile_id'],'rubric':row['rubric']['version'],
        'source':source['meta'],'q1':ev['q1'],'q2':ev['q2'],'review_status':review['status'],
        'model_calls_real':0,'professional_credit':False},rd.candidate.raw)

def test_five_profiles_material_negative_ports(family_engine):
    row,data=family_engine;ctx,root,kw,router,policy,ledger,mode=data
    broken=dict(kw,links=kw['links'][1:])
    with pytest.raises(IdentityBlock):build(root,broken)
    foreign=dict(kw,requests=(replace(kw['requests'][0],workspace_id='ws-b'),))
    with pytest.raises(IdentityBlock):build(root,foreign)
    rd=start(data);ev,w,cw,rs=evaluate(data,rd)
    with pytest.raises(AuthoringDenied):proposal(data,rd,ev,w,cw,rs,current_candidate_sha256='0'*64)
    assert not quality_fixture.fidelity(rd.candidate,rd.candidate.raw+b'changed',owner_edited=True)['previous_q2_reusable']
    packet=quality_e.packet_e(rd.candidate.raw,ctx,cycle='negative-cycle',role='EVALUATOR_PRIMARY')
    response={k:packet[k] for k in ('alias','commitment','rubric_version')}
    response.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[])
    with pytest.raises(AuthoringDenied):quality_e.validate_e(rd.candidate.raw,packet,json.dumps(response).encode())
    response['rows']=[{'slot':slot,'score':4,'severity':'NONE','kind':'QUOTE','quote':'Cita inventada que no existe.',
        'reason':'Negative fixture','finding':''} for slot in packet['rubric_slots']]
    with pytest.raises(AuthoringDenied,match='QUOTE_INVALID'):
        quality_e.validate_e(rd.candidate.raw,packet,json.dumps(response).encode())
    response['rows']=[dict(r,quote='Conservar el historial de cambios.') for r in response['rows']]
    ambiguous=quality_e.validate_e(rd.candidate.raw,packet,json.dumps(response).encode())
    admissibility=quality_e.q1_e(rd.candidate.raw,ctx,completed=True,root=Path(__file__).resolve().parents[1])
    verdict=quality_e.adjudicate_e(admissibility,{'EVALUATOR_PRIMARY':ambiguous},packet['rubric_slots'],
        mode='SINGLE_PILOT_UNCALIBRATED',material_slots=packet['rubric_slots'])
    assert not verdict['thresholds_satisfied'] and 'Q2_QUOTE_LOCATION_REVIEW_REQUIRED' in verdict['reasons']
    record(row['semantic_type'],'NEGATIVES',{'invented_quote':'DENIED','ambiguous_quote':'REVIEW_REQUIRED','missing_facet':'DENIED' ,'foreign_source':'DENIED',
        'wrong_hash':'DENIED','changed_raw_reuse':'DENIED','missing_slots':'DENIED','professional_credit':False})

def test_five_profiles_e_simulated_transport_and_default_deny(family_engine,tmp_path,monkeypatch):
    row,data=family_engine;ctx=data[0];parts=json.loads(ctx.common)
    auth=EAuthorization(parts['TaskBrief']['key']['workspace_id'],parts['EvidencePack']['source_set_sha256'],
        'a'*64,(('AUTHOR','openai'),('EVALUATOR_PRIMARY','anthropic')),int(time.time())+300,
        'OWNER_AUTHORIZED_B_STAGING',True)
    raw='\n'.join('## '+heading+'\nPropuesta documentada de fixture '+str(i)+'.' for i,heading in enumerate(row['required_headings']))
    calls=[]
    def transport(provider,body,key):
        calls.append(provider);payload=json.loads(body)
        if provider=='openai':return openai(raw)
        packet=json.loads(payload['messages'][0]['content'])
        answer={k:packet[k] for k in ('alias','commitment','rubric_version')}
        answer.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',
            rows=[{'slot':slot,'score':4,'severity':'NONE','kind':'QUOTE','quote':'Propuesta documentada de fixture 0.',
                'reason':'Simulación de transporte, sin crédito profesional','finding':''} for slot in packet['rubric_slots']])
        return claude(json.dumps(answer,ensure_ascii=False))
    denied=DurableAuthoringBudget(tmp_path/'denied.sqlite',workspace=auth.workspace,cap=3000000)
    with pytest.raises(AuthoringDenied):engine_e.run(ctx,denied,replace(auth,enabled=False),root=quality_fixture.ROOT if hasattr(quality_fixture,'ROOT') else Path(__file__).resolve().parents[1],post=transport)
    assert calls==[]
    monkeypatch.setenv('OPENAI_API_KEY','spy-key-a')
    monkeypatch.setenv('ANTHROPIC_API_KEY','spy-key-b')
    ledger=DurableAuthoringBudget(tmp_path/'simulated.sqlite',workspace=auth.workspace,cap=3000000)
    result=engine_e.run(ctx,ledger,auth,root=Path(__file__).resolve().parents[1],post=transport)
    assert calls==['openai','anthropic']
    assert result['raw']==raw and result['status']=='TEST_ONLY_E_OPERATIONAL_PILOT_WITH_FINDINGS'
    assert not result['adjudication']['professional_full_acceptance']
    # Reload and replay must reuse exact receipts; no additional transport.
    second=engine_e.run(ctx,DurableAuthoringBudget(tmp_path/'simulated.sqlite',workspace=auth.workspace,cap=3000000),auth,
        root=Path(__file__).resolve().parents[1],post=transport)
    assert calls==['openai','anthropic'] and second['raw']==raw
    record(row['semantic_type'],'E_SIMULATED',{'status':result['status'],'adjudication':result['adjudication'],
        'transport_calls_simulated':len(calls),'external_calls':0,'external_charge_usd':0,
        'source_set_sha256':auth.source_set_sha256,'professional_credit':False},raw.encode())


@pytest.fixture
def wizard_runtime(tmp_path,monkeypatch,request):
    """Authenticated fresh intake on the real API, with a bounded config fixture."""
    from fastapi.testclient import TestClient
    from devpilot_core.application.auth_service import AuthApplicationService
    from devpilot_core.interfaces.api.app import create_app
    from devpilot_core.workspace.runtime_project_context import bind_persisted_project_runtime
    from test_devpl_gsdlc_13_c_01_pre_code_derived_authoring_corrective import _intake,PASSWORD
    root=tmp_path/'s';parent=tmp_path/'w';parent.mkdir();target=parent/getattr(request,'param','i42b-new-intake')
    original=Path(__file__).resolve().parents[1]
    # The boundary catalog inspects source AST. Read the official source in
    # place instead of copying src/ui into the disposable runtime fixture.
    from devpilot_core.application.report import ApplicationServiceBoundaryReportBuilder
    from devpilot_core.cli_registry.builders import StaticCliInventoryExtractor
    report_init=ApplicationServiceBoundaryReportBuilder.__init__
    cli_init=StaticCliInventoryExtractor.__init__
    def report_sources(instance,fixture_root,options=None):
        report_init(instance,fixture_root,options)
        if Path(fixture_root).resolve().is_relative_to(tmp_path.resolve()):
            instance.application_dir=original/'src/devpilot_core/application'
            instance.api_router_dir=original/'src/devpilot_core/interfaces/api/routers'
            instance.ui_dir=original/'ui'
            instance.cli_path=original/'src/devpilot_core/cli.py'
    def cli_source(instance,fixture_root,options=None):
        cli_init(instance,fixture_root,options)
        if Path(fixture_root).resolve().is_relative_to(tmp_path.resolve()):
            instance.cli_source=original/'src/devpilot_core/cli.py'
    monkeypatch.setattr(ApplicationServiceBoundaryReportBuilder,'__init__',report_sources)
    monkeypatch.setattr(StaticCliInventoryExtractor,'__init__',cli_source)
    for rel in ('.devpilot','docs'):
        shutil.copytree(original/rel,root/rel,ignore=shutil.ignore_patterns('*.db','*.db-*','outputs','__pycache__','*.pyc'))
    for name in ('pyproject.toml','requirements.txt'):
        if (original/name).is_file():shutil.copyfile(original/name,root/name)
    monkeypatch.setenv('DEVPILOT_ALLOWED_WORKSPACE_ROOTS',str(parent))
    monkeypatch.setenv('DEVPILOT_UOC005_CONTROL_ROOT',str(tmp_path/'control'))
    for name in ('DEVPILOT_IE_INT04_I01_E_ACT_SHA256','DEVPILOT_IE_AUTHORING_D_ACT_SHA256',
                 'DEVPILOT_UI_ACTIVE_WORKSPACE_ROOT','DEVPILOT_UI_WORKSPACE_REGISTRY_PATH',
                 'DEVPILOT_GUIDED_SDLC_WORKSPACE_REGISTRY_PATH'):
        monkeypatch.delenv(name,raising=False)
    need='Un taller registra pedidos.\nRequisito: conservar el historial.\nEl cliente escribe "urgente" y rutas C:\\datos.\nModel policy es una etiqueta legítima del dominio.'
    # Select one installed Git in this process only; preserve discovery's
    # ambiguity guard instead of replacing the probe or fabricating a version.
    chosen_git=Path(shutil.which('git')).resolve().parent
    path_parts=os.environ.get('PATH','').split(os.pathsep)
    isolated_path=[part for part in path_parts if part and
        (not any((Path(part)/name).is_file() for name in ('git','git.exe','git.cmd'))
         or Path(part).resolve()==chosen_git)]
    monkeypatch.setenv('PATH',os.pathsep.join(isolated_path))
    auth=AuthApplicationService(root);client=TestClient(create_app(root,api_token='fixture-only-token',auth_service=auth))
    origin='http://127.0.0.1:5173'
    answer=client.post('/api/v1/auth/bootstrap/owner',json={'username':'fixture.owner','display_name':'Fixture Owner','password':PASSWORD},headers={'origin':origin})
    assert answer.status_code==201,answer.text
    headers={'origin':origin,'X-DevPilot-CSRF':client.cookies.get('devpilot_csrf')}
    intake=_intake(target);intake.update(project_id=target.name,project_name='Taller de prueba B',business_need=need)
    intake['model_policy']={'baseline':'mock-no-api','local_model':'optional-opt-in','external_api':'approval-provenance-only'}
    dry=client.post('/api/v1/project-entry/dry-run',json={'intake':intake},headers=headers)
    assert dry.status_code==200,dry.text
    planned=dry.json()['data']['dry_run'];exact={'intake':intake,'expected_plan_hash':planned['plan_hash'],'expected_preimage_hash':planned['preimage_hash']}
    approval=client.post('/api/v1/project-entry/execution-approval-request',json={**exact,'reason':'Crear sólo fixture sintética B','ttl_minutes':30},headers=headers)
    assert approval.status_code==200,approval.text
    aid=approval.json()['data']['approval']['approval_id']
    assert client.post('/api/v1/approvals/'+aid+'/approve',json={'reason':'Autorizar bootstrap exacto de fixture'},headers=headers).status_code==200
    execution=client.post('/api/v1/project-entry/execute',json={**exact,'approval_id':aid,'dependency_mode':'defer-network'},headers=headers)
    assert execution.status_code==200,execution.text
    assert bind_persisted_project_runtime(root).applied
    client=TestClient(create_app(root,api_token='fixture-only-token',auth_service=auth))
    login=client.post('/api/v1/auth/login',json={'username':'fixture.owner','password':PASSWORD},headers={'origin':origin})
    assert login.status_code==200,login.text
    headers={'origin':origin,'X-DevPilot-CSRF':client.cookies.get('devpilot_csrf')}
    return root,target,client,headers,need,auth


def test_new_intake_five_stage_d_chain_and_common_writer(wizard_runtime,monkeypatch):
    from devpilot_core.application.pre_code_catalog import PreCodeCatalog
    from devpilot_core.validation.authoring_identity import (ArtifactKey,AuthoringIntent,AuthoringAuthorityReader,SourceRequest)
    from devpilot_core.validation.artifact_profile_registry import ArtifactProfileRegistry
    from devpilot_core.generation.dependencies import select_product_definition_dependency_profile
    from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
    from devpilot_core.rag.authoring_context import (TaskBrief,Facet,EvidenceLink,ContextBudgetPlan,ProfileBinding)
    from devpilot_core.rag.context_pack_v2 import ContextPackV2Builder
    from devpilot_core.modeling.mock_adapter import MockModelAdapter
    from devpilot_core.modeling.authoring_d import AuthoringRequestD
    from devpilot_core.modeling.catalog import ModelCapabilityCatalog
    from devpilot_core.modeling.model_router_v2 import ModelRouterV2
    from devpilot_core.modeling.budget import TokenBudgetPolicy,BudgetScopeLimit,BUDGET_SCOPES
    from devpilot_core.policy.cost_guard import CostGuard
    from devpilot_core.policy.authoring_budget import DeferredSlotD
    from devpilot_core.workspace.manager import parse_project_yaml_metadata
    from devpilot_core.identity.auth_models import SESSION_COOKIE_NAME
    root,target,client,headers,need,auth=wizard_runtime;ws=target.name
    service=client.app.state.application_service;wizard=service.pre_code_wizard
    principal=auth.resolve(client.cookies.get(SESSION_COOKIE_NAME),touch=False).principal
    actor=principal.actor_id
    metadata=parse_project_yaml_metadata(target/'.devpilot/project.yaml')
    assert metadata['business_need']==need and metadata['model_policy']['external_api']=='approval-provenance-only'
    assert metadata['business_need'].count('Model policy')==1
    catalogs=PreCodeCatalog(root);pin=catalogs.pin('2.0.0');catalog=catalogs.load(pin)
    wizard._write_state(ws,wizard._initial_state(ws,catalog_selection=pin))
    repo=WorkspaceEngineeringStateRepository(root,registry_path='outputs/runtime/active_workspace_registry.json')
    def frontmatter(identifier):
        return '---\ndoc_id: "FIXTURE-'+identifier.upper()+'"\ntitle: "Documento de fixture"\nstatus: "draft"\nversion: "1.0.0"\nowner: "Fixture Owner"\nupdated: "2026-12-11"\napproval: "pending"\n---\n'
    def approve_plan(plan):
        requested=wizard.executions.request_apply_approval(plan_id=plan['plan_id'],plan_hash=plan['plan_hash'],
            actor=actor,reason='Aprobación explícita de fixture; ninguna decisión de negocio real',ttl_minutes=30)
        assert requested.ok,requested.to_dict()
        aid=requested.data['approval']['approval_id']
        answer=client.post('/api/v1/approvals/'+aid+'/approve',json={'reason':'Aprobar sólo bytes de fixture'},headers=headers)
        assert answer.status_code==200,answer.text
        applied=wizard.executions.apply(plan_id=plan['plan_id'],plan_hash=plan['plan_hash'],approval_id=aid,actor=actor)
        assert applied.ok,applied.to_dict()
        return aid,applied.data['execution']['execution_id']
    def frozen_input(source_id,text):
        # Genesis inputs/decisions go through the same ordinary writer and an
        # explicit approval; no empty register or preapproved generated document.
        rel='docs/00_intake/'+source_id+'.md';content=frontmatter(source_id)+'# '+source_id+'\n'+text+'\n'
        made=wizard.lifecycle.create_draft(artifact_id='fixture-'+source_id,relative_path=rel,content=content,
            source_type='IMPORT',base_commit=wizard._base_commit(target),actor=actor,actor_role='owner',
            session_principal=actor,reviewer=actor,reviewer_role='owner',source_label='Typed fixture input',source_reference='fixture:'+source_id)
        assert made.ok,made.to_dict()
        reviewed=wizard.reviews.start_runtime_draft(source_kind='IMPORT',source_ref='fixture:'+source_id,
            artifact=made.data['artifact'],relative_path=rel,content=content,base_sha='0'*64,
            actor=actor,actor_role='owner',session_principal=actor)
        assert reviewed.ok,reviewed.to_dict()
        review=reviewed.data['review'];aid,execution_id=approve_plan(review['plan'])
        frozen=wizard.reviews.freeze(review_id=review['review_id'],execution_id=execution_id,
            actor=actor,actor_role='owner',session_principal=actor)
        assert frozen.ok,frozen.to_dict()
        actual=target/rel;assert actual.read_bytes()==content.encode()
        state=repo.load(ws)
        row={'artifact_id':source_id,'artifact_type':source_id,'lifecycle':'FROZEN','source_ref':rel,
            'fingerprint':sha(actual.read_bytes()),'authority_rank':80,'namespace':'project',
            'evidence_refs':['APPROVAL:'+aid,'EXECUTION:'+execution_id,'REVIEW:'+review['review_id']]}
        repo.save(replace(state,sequence=state.sequence+1,artifacts=state.artifacts+(row,),
            source_fingerprints=state.source_fingerprints+({'source_ref':rel,'sha256':row['fingerprint']},)),expected_sequence=state.sequence)
        return content
    (target/'docs/00_intake').mkdir()
    imported=frozen_input('business-need',need)
    assert need.encode() in imported.encode() and 'approval-provenance-only' not in imported
    frozen_input('project-context','Un taller de prueba; el Owner revisa los documentos. Requisito: conservar el historial.')
    frozen_input('owner-constraints','No ejecutar servicios externos. Requisito: conservar el historial.')
    catalog_payload=deepcopy(ModelCapabilityCatalog(root).payload)
    for model in catalog_payload['models']:
        if model['model_id']=='mock-deterministic-v1':model['context_window']['tokens']=65536
    router=ModelRouterV2(ModelCapabilityCatalog(root,payload=catalog_payload))
    policy=TokenBudgetPolicy({s:BudgetScopeLimit(1000000,10.0) for s in BUDGET_SCOPES},policy_id='I42B-CHAIN-FIXTURE')
    ledger=CostGuard().authoring_reservation_d(policy,workspace_id=ws,clock=lambda:100)
    original_generate=MockModelAdapter.generate;transport_calls=[]
    def synthetic(adapter,request):
        frame=json.loads(request.prompt);user=frame['user'];transport_calls.append('D/mock')
        if user.startswith('<TASK_AND_LITERAL_SOURCES_JSON>'):
            literal=user.split('\n',1)[1].split('\n</TASK_AND_LITERAL_SOURCES_JSON>',1)[0]
            common=json.loads(literal)
            text='\n'.join('## '+h+'\nConservar el historial de cambios. Requisito: conservar el historial.' for h in common['profile']['required_headings'])
        else:
            packet=json.loads(user);quote='Conservar el historial de cambios.';start=packet['raw'].encode().index(quote.encode())
            text=json.dumps({'alias':packet['alias'],'commitment':packet['commitment'],'rubric_version':packet['rubric_version'],
                'rows':[{'slot':s,'score':4,'severity':'NONE','evidence_quote':quote,'evidence_start':start,
                         'evidence_end':start+len(quote.encode()),'reason':'Test fixture only'} for s in packet['rubric_slots']]})
        return replace(original_generate(adapter,request),content=text,metadata={'finish_reason':'MOCK_COMPLETE'})
    monkeypatch.setattr(MockModelAdapter,'generate',synthetic)
    skipped=client.post('/api/v1/guided-sdlc/pre-code/stages/scope/draft',json={'mode':'IMPORT','content':'skip'},headers=headers)
    assert not skipped.json()['ok']
    generated={}
    for stage in catalog['stages'][:5]:
        if stage['semantic_type']=='mvp-scope':
            frozen_input('owner-decision-register','DEC-TEST-001: el Owner de esta fixture prioriza el historial; decisión exclusivamente sintética. Requisito: conservar el historial.')
        current=repo.load(ws);deps=select_product_definition_dependency_profile(root,stage['semantic_type'],
            profile_id=stage['dependency_profile_id'],profile_version=stage['dependency_profile_version'])
        requests=tuple(SourceRequest(ws,d.artifact_type,next(a['fingerprint'] for a in current.artifacts if a['artifact_id']==d.artifact_type),current.sequence) for d in deps.required_upstream)
        registry=root/'outputs/runtime/active_workspace_registry.json'
        pins={rel:sha((root/rel).read_bytes()) for rel in ('.devpilot/docs_governance/source_registry.json',
            '.devpilot/docs_governance/documentation_authority_graph.json','.devpilot/workspaces/workspace_registry.json','.devpilot/identity/server_rbac_policy_catalog.json')}
        authority=AuthoringAuthorityReader(root,authority_pins=pins,enabled=True,
            runtime_registry_sha256=sha(registry.read_bytes()),runtime_workspace_root=target)
        meta,sources=authority._authorize_sources_snapshot(principal,ws,requests,max_total_bytes=100000)
        row=next(r for r in FIVE if r['semantic_type']==stage['semantic_type'])
        key=ArtifactKey(ws,row['semantic_type'],row['stage'],stage['mip_artifact_ids'][0])
        profile=ArtifactProfileRegistry(root).resolve_authoring(key,catalog_sha256=sha((root/'docs/validation/artifact_profiles.json').read_bytes()),profile_version=row['profile_version'],rubric_version=row['rubric']['version'],enabled=True)
        source_id=requests[0].source_id;quote='Requisito: conservar el historial.';offset=sources[source_id].index(quote.encode())
        facets=tuple(Facet(o,'primary') for o in profile.obligations)
        links=tuple(EvidenceLink(o,'primary',source_id,offset,offset+len(quote.encode()),quote,'FACT') for o in profile.obligations)
        brief=TaskBrief('chain-'+stage['stage_id'],AuthoringIntent(row['semantic_type'],'CREATE_NEW_DOCUMENT',profile.obligations,
            ('No inventar decisiones ni aprobaciones.',),profile.profile_version),'Documento de fixture de cadena','Owner',
            ('Fixture de puertos; sin crédito profesional.',),tuple(r.source_id for r in requests),facets,('OWNER-DECISIONS-PENDING',))
        ctx=ContextPackV2Builder(root).build_authoring(authority=authority,principal=principal,key=key,
            binding=ProfileBinding(profile.catalog_sha256,profile.profile_version,profile.rubric_version),brief=brief,
            requests=requests,links=links,budget=ContextBudgetPlan(100000,40000,2000,'a'*64),enabled=True)
        common=json.loads(ctx.common)
        assert {s['meta']['source_id'] for s in common['EvidencePack']['sources']}==set(sources)
        for upstream in stage['depends_on']:
            semantic=next(s['semantic_type'] for s in catalog['stages'] if s['stage_id']==upstream)
            assert sources[semantic]==generated[upstream]
        request=AuthoringRequestD.from_prompt_plan(ctx.a0,workspace_id=ws,principal_ref=actor,role='AUTHOR',
            artifact_id=key.artifact_id,profile_version=profile.profile_version,attempt_id=stage['stage_id']+'-author')
        slots=tuple(DeferredSlotD(stage['stage_id']+'-'+str(i),role,ws,actor,key.artifact_id,profile.profile_version,
            request.source_set_sha256,request.request_sha256,request.role,40000,2000,'0') for i,role in enumerate(('EVALUATOR_PRIMARY','EVALUATOR_SECONDARY')))
        rd=Wizard.begin_authoring_round_d(ctx,router,ledger,policy,request,slots,key='chain-'+stage['stage_id'],expires_at=200,author_ref='author-fixture',enabled=True)
        intent,coverage=witnesses(ctx,rd.candidate)
        quality=Wizard.evaluate_authoring_round_d(ctx,rd,router,ledger,policy,intent=intent,coverage=coverage,reviewers=reviewer_specs(),enabled=True)
        assert quality['q1']['status']=='Q1_PASS_OBJECTIVE_ONLY' and quality['q2']['d_status']=='D_RECONCILED_PHYSICAL_ONLY'
        content=frontmatter(stage['stage_id'])+rd.candidate.raw.decode()
        route='/api/v1/guided-sdlc/pre-code/stages/'+stage['stage_id']
        drafted=client.post(route+'/draft',json={'mode':'IMPORT','content':content},headers=headers)
        assert drafted.status_code==200 and drafted.json()['ok'],drafted.text
        assert not (target/stage['relative_path']).exists()
        reviewed=client.post(route+'/review',headers=headers)
        assert reviewed.status_code==200 and reviewed.json()['ok'],reviewed.text
        requested=client.post(route+'/approval-request',json={'reason':'Aprobar explícitamente documento D/mock de fixture'},headers=headers)
        assert requested.status_code==200,requested.text
        aid=requested.json()['data']['pre_code']['approval_id']
        assert client.post('/api/v1/approvals/'+aid+'/approve',json={'reason':'Aprobar exclusivamente fixture'},headers=headers).status_code==200
        applied=client.post(route+'/apply',headers=headers);assert applied.status_code==200 and applied.json()['ok'],applied.text
        receipt=applied.json()['data']['pre_code']
        frozen=client.post(route+'/freeze',json={'review_id':receipt['review_id'],'execution_id':receipt['execution_id']},headers=headers)
        assert frozen.status_code==200 and frozen.json()['ok'],frozen.text
        raw=(target/stage['relative_path']).read_bytes();assert raw[len(frontmatter(stage['stage_id']).encode()):]==rd.candidate.raw
        generated[stage['stage_id']]=raw
        source_row=next(a for a in repo.load(ws).artifacts if a['artifact_id']==stage['semantic_type'])
        assert source_row['fingerprint']==sha(raw) and source_row['lifecycle']=='FROZEN'
        record(stage['semantic_type'],'CHAIN_D',{'workspace_id':ws,'artifact_type':row['semantic_type'],
            'TaskBrief':common['TaskBrief'],'source_metadata':meta,'Q1':quality['q1'],'Q2':quality['q2'],
            'draft_sha256':sha(raw),'source_ids':list(sources),'source_hashes':{k:sha(v) for k,v in sources.items()},
            'frozen_source_row':source_row,'external_calls':0,'professional_credit':False},rd.candidate.raw)
    assert len(transport_calls)==15
    status=client.get('/api/v1/guided-sdlc/pre-code',headers=headers).json()['data']['pre_code']
    assert status['current_stage_id']=='requirements' and status['readiness']['mandatory_stages_frozen']==5
    assert not status['readiness']['pre_code_ready']
    for stage in catalog['stages'][:5]:
        denied=client.post('/api/v1/guided-sdlc/pre-code/stages/'+stage['stage_id']+'/draft',json={'mode':'IE_E','e_action':'generate','e_binding':'a'*64},headers=headers)
        assert denied.status_code==409
    # Tamper a fixture ancestor: actual reader and wizard both block transitively;
    # no historical row or source is repaired/replaced by a GET.
    state_path=wizard._state_path(ws);before=state_path.read_bytes()
    (target/catalog['stages'][1]['relative_path']).write_bytes(generated['business-case']+b'changed')
    projection=client.get('/api/v1/guided-sdlc/pre-code',headers=headers).json()['data']['pre_code']
    assert all(next(s for s in projection['stages'] if s['stage_id']==sid)['upstream_revalidation_required'] for sid in ('business-case','stakeholders','product-vision','scope'))
    assert state_path.read_bytes()==before
    current=repo.load(ws);source=next(a for a in current.artifacts if a['artifact_id']=='mvp-scope')
    with pytest.raises(IdentityBlock):authority.authorize_sources(principal,ws,(SourceRequest(ws,'mvp-scope',source['fingerprint'],current.sequence),))
