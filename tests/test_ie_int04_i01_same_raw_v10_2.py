"""v10.2 only: one supplemental judge request; no real transport."""
import json,time,sqlite3
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import pytest
from devpilot_core.application import authoring_workspace_e as ws,authoring_same_raw_e as same
from devpilot_core.modeling import authoring_e
from devpilot_core.policy.authoring_budget import canonical,sha,digest
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from test_ie_int04_i01_token_scope_v9 import representative,install_equivalent_technical,configuration,ROUTE,REGISTRY
from test_ie_int04_i01_e import openai,claude
from test_ie_int02_i04_quality import integrated,sandbox

@pytest.fixture
def ready(representative,monkeypatch):
    root,target,c,h,parent,parent_path=representative
    install_equivalent_technical(root,parent,parent_path)
    configured=c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'configure','e_policy':configuration(True)})
    assert configured.status_code==200,configured.text
    e=configured.json()['data']['authoring_e'];binding=e['binding_sha256'];calls=[];state={'score':4,'timeout':False,'hold':None}
    raw='\n'.join('## '+v+'\nPropuesta documentada número '+str(i)+'.' for i,v in enumerate(ws.profile_row(root)['required_headings']))
    def spy(provider,body,key):
        wire=json.loads(body)
        if provider=='openai':calls.append('AUTHOR_SEED_ONLY');return openai(raw)
        packet=json.loads(wire['messages'][0]['content']);role='REEVAL_PRIMARY' if len(calls)>=2 else 'Q2_SEED_ONLY';calls.append(role)
        if role=='REEVAL_PRIMARY':
            if state['hold']:
                start,release=state['hold'];start.set();assert release.wait(20)
            if state['timeout']:raise TimeoutError('fixture uncertain')
        score=state['score'] if role=='REEVAL_PRIMARY' else 3
        rows=[{'slot':s,'score':score if s=='source_traceability' else 4,'severity':'MEDIUM' if s=='source_traceability' and score<4 else 'NONE','kind':'QUOTE','quote':'Propuesta documentada número 0.','reason':'Synthetic response at external boundary.','finding':'Physical reference needs review.' if s=='source_traceability' and score<4 else ''} for s in packet['rubric_slots']]
        report={k:packet[k] for k in ('alias','commitment','rubric_version')};report.update(intent='AUTHORING_PASS',fidelity='PASS' if score>=4 else 'REVIEW_REQUIRED',coverage='PASS',authority='PASS',structural='PASS',rows=rows)
        return claude(json.dumps(report,ensure_ascii=False))
    monkeypatch.setattr(authoring_e,'_https_post',spy)
    gen={'mode':'IE_E','e_binding':binding};response=c.post(ROUTE,headers=h,json=gen);assert response.status_code==200,response.text
    e=response.json()['data']['authoring_e'];assert e['status']=='REVIEW_REQUIRED' and calls==['AUTHOR_SEED_ONLY','Q2_SEED_ONLY']
    result=e['result'];act,db,path=ws.paths(root,target.name);a=json.loads(act.read_bytes());pins=sqlite3.connect(db).execute('select payload from job_pins').fetchone()[0];context_hash=json.loads(pins)['context_sha256']
    review=c.post(ROUTE,headers=h,json=gen|{'e_action':'review','e_expected_sha256':result['fidelity']['raw_sha256']});assert review.status_code==200,review.text
    # Identity-only equivalent of the actual focal Owner decision. Native
    # provider, monetary, privacy, token and ECO policies remain byte-identical.
    d=json.loads((Path(__file__).parents[1]/'docs/validation/DEC_IE_I41_SAME_RAW_Q2_20261210.json').read_bytes())
    d.update(workspace_id=target.name,cycle=result['cycle'],original_binding=binding,original_result_canonical_sha256=digest(result),raw_sha256=sha(raw.encode()),original_context_sha256=context_hash,source_snapshot_sha256=digest(a['source_snapshot']),parent_material_decision_sha256=a['limited_authority_sha256'],original_q2_packet_sha256=result['q2']['packet_sha256'],expires_at=a['expires_at'],already_settled_micro_usd=sum(x['cost_micro_usd'] or 0 for x in result['budget']['attempts']))
    # Get the exact context through authenticated existing preparation, without
    # replacing any authority/runtime seam. Recover it from the app service.
    from devpilot_core.interfaces.api.dependencies import get_application_service
    service=c.app.state.service if hasattr(c.app.state,'service') else None
    # Use a one-off authenticated configuration projection capture via the real
    # prepare method wrapper; this observes inputs, it never supplies an output.
    observed=[];original_prepare=ws.prepare
    def observe(*args,**kwargs):
        out=original_prepare(*args,**kwargs);observed.append(out);return out
    monkeypatch.setattr(ws,'prepare',observe);c.get('/api/v1/guided-sdlc/pre-code',headers=h);monkeypatch.setattr(ws,'prepare',original_prepare)
    _,_,ctx,auth=observed[-1]
    packet,req=ws.engine.quality.evaluation_request(raw.encode(),ctx,cycle=d['cycle'],role='REEVAL_PRIMARY',provider='anthropic',auth=auth)
    d.update(proposed_packet_sha256=sha(canonical(packet)),proposed_request_sha256_original_binding=authoring_e.request_fingerprint(req,auth))
    ref='docs/validation/fixture_same_raw.json';(root/ref).write_bytes(canonical(d));reg=json.loads((root/REGISTRY).read_bytes());reg['same_raw_evaluations']=[{'workspace_id':target.name,'decision_ref':ref,'decision_sha256':sha((root/ref).read_bytes())}];(root/REGISTRY).write_bytes(canonical(reg))
    original_bytes={p.name:p.read_bytes() for p in (act,path,path.with_name('owner_review.json'))}
    ro=sqlite3.connect(db);original_rows=ro.execute('select * from attempts order by role').fetchall();ro.close()
    op={'confirmed':True,'expected_binding':binding,'decision_sha256':sha((root/ref).read_bytes()),'raw_sha256':d['raw_sha256']}
    calls.clear()
    # Classify the one next transport by request alias/commitment, not seed count.
    def only_judge(provider,body,key):
        assert provider=='anthropic','No additional AUTHOR or REFINER'
        calls.extend(['SEED_CLASSIFIER','SEED_CLASSIFIER'])
        try:
            response=spy(provider,body,key)
            if state.get('overrun'):
                wire=json.loads(response);wire['usage']['output_tokens']=100000;response=canonical(wire)
            return response
        finally:calls[:]=[x for x in calls if x!='SEED_CLASSIFIER']
    monkeypatch.setattr(authoring_e,'_https_post',only_judge)
    return root,target,c,h,op,state,calls,d,original_bytes,original_rows,ctx,auth

def project(c,h):
    response=c.get('/api/v1/guided-sdlc/pre-code',headers=h);assert response.status_code==200,response.text
    return response.json()['data']['pre_code']['authoring_e']
def evaluate(c,h,op):return c.post(ROUTE,headers=h,json={'mode':'IE_E','e_action':'reevaluate_same_raw','e_binding':op['expected_binding'],'e_operation':op})

def test_one_judge_preserves_history_and_common_draft(ready):
    root,target,c,h,op,state,calls,d,original_bytes,original_rows,ctx,auth=ready
    e=project(c,h);assert e['same_raw_evaluation']['allowed'],e
    response=evaluate(c,h,op);assert response.status_code==200,response.text
    assert calls==['REEVAL_PRIMARY']
    e=project(c,h);assert e['status']=='E_OPERATIONAL_PILOT_WITH_FINDINGS',e
    assert 'transfer' not in e['allowed_actions'] and e['owner_review'] is None
    assert e['result']['raw']==next(iter([json.loads(original_bytes['result.json'])['result']['raw']]))
    assert e['result']['historical_evaluation']['q2']['fidelity']=='REVIEW_REQUIRED'
    assert not e['same_raw_evaluation']['allowed']
    # A stale review of identical bytes cannot review the new report.
    review={'mode':'IE_E','e_binding':op['expected_binding'],'e_action':'review','e_expected_sha256':d['raw_sha256']}
    assert c.post(ROUTE,headers=h,json=review).status_code==409
    review['e_operation']={'expected_result_sha256':e['result_sha256']}
    r=c.post(ROUTE,headers=h,json=review);assert r.status_code==200,r.text
    assert r.json()['data']['authoring_e']['owner_review']['status']=='REVIEW_OBSERVED_NOT_APPROVED'
    r=c.post(ROUTE,headers=h,json=review|{'e_action':'transfer'});assert r.status_code==200,r.text
    stage=c.get('/api/v1/guided-sdlc/pre-code',headers=h).json()['data']['pre_code']['stages'][0]
    assert stage['status']=='DRAFT' and stage['derivation']['candidate_sha256']==d['raw_sha256']
    assert evaluate(c,h,op).status_code==200 and calls==['REEVAL_PRIMARY']
    act,db,path=ws.paths(root,target.name)
    for name,raw in original_bytes.items():assert path.with_name(name).read_bytes()==raw
    ro=sqlite3.connect(db);assert ro.execute('select * from attempts where cycle=? order by role',(d['cycle'],)).fetchall()==original_rows;ro.close()
    ledger=DurableAuthoringBudget(db,workspace=target.name,cap=2000000)
    assert ledger.view()['held_or_settled_micro_usd']==d['already_settled_micro_usd']+1400

def test_insufficient_and_uncertain_never_retry(ready):
    root,target,c,h,op,state,calls,d,*_=ready
    state['score']=2;response=evaluate(c,h,op);assert response.status_code==200,response.text
    e=project(c,h);assert e['status']=='REVIEW_REQUIRED' and 'transfer' not in e['allowed_actions']
    assert e['result']['adjudication']['thresholds_satisfied'] is False
    assert sum(r['score'] for r in e['result']['q2']['rows'])/10==3.8
    assert sum(r['score'] for r in e['result']['historical_evaluation']['q2']['rows'])/10==3.9
    assert evaluate(c,h,op).status_code==200 and calls==['REEVAL_PRIMARY']

def test_concurrent_uncertain_retains_hold_without_reopening(ready):
    root,target,c,h,op,state,calls,d,*_=ready;started=Event();release=Event();state.update(timeout=True,hold=(started,release))
    with ThreadPoolExecutor(1) as pool:
        future=pool.submit(evaluate,c,h,op)
        try:
            assert started.wait(15)
            assert project(c,h)['status']=='E_CYCLE_RUNNING'
            assert evaluate(c,h,op).status_code==409
        finally:release.set()
        assert future.result().status_code==200
    e=project(c,h);assert not e['same_raw_evaluation']['allowed'] and 'transfer' not in e['allowed_actions']
    assert evaluate(c,h,op).status_code==200 and calls==['REEVAL_PRIMARY']
    ledger=DurableAuthoringBudget(ws.paths(root,target.name)[1],workspace=target.name,cap=2000000)
    assert ledger.view()['held_or_settled_micro_usd']>d['already_settled_micro_usd']
    with pytest.raises(ValueError):ledger.claim(d['cycle'],'REEVAL_PRIMARY','a'*64,1,binding=d['original_binding'])

def test_exact_decision_negatives_no_transport(ready):
    root,target,c,h,op,state,calls,d,*_=ready
    reg_path=root/REGISTRY;original_reg=reg_path.read_bytes();ref=root/'docs/validation/fixture_same_raw.json';original=ref.read_bytes()
    for field,value in [('raw_sha256','0'*64),('original_context_sha256','0'*64),('source_snapshot_sha256','0'*64),('proposed_packet_sha256','0'*64),('expires_at',1),('max_additional_cost_micro_usd',1),('proposed_request_sha256_original_binding','0'*64)]:
        changed=json.loads(original);changed[field]=value;ref.write_bytes(canonical(changed));reg=json.loads(original_reg);reg['same_raw_evaluations'][0]['decision_sha256']=sha(ref.read_bytes());reg_path.write_bytes(canonical(reg))
        attempt=op|{'decision_sha256':sha(ref.read_bytes())}
        assert evaluate(c,h,attempt).status_code==409,(field,project(c,h))
        assert calls==[]
    ref.write_bytes(original);reg_path.write_bytes(original_reg)
    # A live authority pin drift is rejected before reservation/transport.
    pin=root/ws.legacy.DEPENDENCY;old=pin.read_bytes();pin.write_bytes(old+b' ')
    assert evaluate(c,h,op).status_code==409 and calls==[];pin.write_bytes(old)

def test_invented_path_with_valid_id_is_not_projected_as_verified(integrated):
    ctx,root,*_=integrated;q=ws.engine.quality;task,p,e=q.context_parts(ctx)
    sid=e['sources'][0]['meta']['source_id'];false_path='docs/invented-valid-id.txt'
    raw=('Referencia [['+sid+':L1]]: '+false_path).encode()
    packet=q.packet_e(raw,ctx,cycle='fixture',role='REEVAL_PRIMARY')
    assert sid in [s['id'] for s in packet['sources']]
    assert false_path not in [s['locator'] for s in packet['sources']]
    assert 'verified' not in packet and all('verified' not in s for s in packet['sources'])
    # Q1 still validates the valid ID/line, not a new path regex. Path fidelity
    # remains the independent judge's task; the supplied locator is authoritative.
    q1=q.q1_e(raw,ctx,completed=True,root=root)
    assert not any(f['code']=='FORGED_CITATION' for f in q1['findings'])

def test_focal_openapi_action_matches_runtime():
    from devpilot_core.interfaces.api.routers.guided_sdlc import PreCodeDraftBody
    from devpilot_core.interfaces.api.contract_drift import ApiContractDriftGuard
    root=Path(__file__).parents[1];schema=json.loads((root/'docs/07_interfaces/openapi_v1.json').read_bytes())['components']['schemas']['PreCodeDraftBody']
    assert schema==PreCodeDraftBody.model_json_schema()
    assert PreCodeDraftBody(mode='IE_E',e_action='reevaluate_same_raw').e_action=='reevaluate_same_raw'
    assert ApiContractDriftGuard(root).run().ok

def test_supplemental_reservation_atomic_consumption_and_parent_cancel(tmp_path):
    from devpilot_core.policy.authoring_budget import AuthoringDenied
    ledger=DurableAuthoringBudget(tmp_path/'ledger.sqlite',workspace='fixture',cap=2000000);parent='b'*64;binding='a'*64
    ledger.reserve(parent,binding,{'AUTHOR':1000,'EVALUATOR_PRIMARY':1000,'REFINER':1000,'REEVAL_PRIMARY':1000})
    ledger.pin_job(parent,{'context_sha256':'c'*64,'authorization_sha256':binding})
    for role in ('AUTHOR','EVALUATOR_PRIMARY'):
        ledger.claim(parent,role,'d'*64,1000,binding=binding);ledger.record(parent,role,'d'*64,cost=100,raw=b'fixture',receipt=b'fixture')
    ledger.release_unused(parent);before=[ledger.read_attempt(parent,r) for r in ('AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY')]
    d={'cycle':parent,'original_binding':binding,'workspace_id':'fixture','max_additional_dispatches':1,'role':'REEVAL_PRIMARY','author_calls_additional':0,'refiner_calls_additional':0,'expires_at':int(time.time())+60,'max_additional_cost_micro_usd':203052,'original_cycle_cap_micro_usd':2000000,'already_settled_micro_usd':200,'original_context_sha256':'c'*64,'raw_sha256':'e'*64}
    with ThreadPoolExecutor(2) as pool:
        children=list(pool.map(lambda _:ledger.reserve_same_raw_evaluation(d,'f'*64,'d'*64,1000),range(2)))
    assert children[0]==children[1] and len(ledger.view()['attempts'])==5
    assert [ledger.read_attempt(parent,r) for r in ('AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY')]==before
    with pytest.raises(AuthoringDenied):ledger.reserve_same_raw_evaluation(d,'0'*64,'d'*64,1000)
    ledger.cancel(parent,actor='fixture-owner',reason='Cancel pending supplemental dispatch.')
    with pytest.raises(AuthoringDenied):ledger.claim(children[0],'REEVAL_PRIMARY','d'*64,1000,binding=binding)
    with pytest.raises(AuthoringDenied):ledger.claim(parent,'REEVAL_PRIMARY','d'*64,1000,binding=binding)

def test_paid_overrun_cannot_promote_even_with_good_rows(ready):
    root,target,c,h,op,state,calls,d,*_=ready;state['overrun']=True
    response=evaluate(c,h,op);assert response.status_code==200,response.text
    e=project(c,h);assert e['status']=='E_BILLING_RECONCILIATION_REQUIRED' and 'transfer' not in e['allowed_actions']
    assert 'q2' not in e['result'] and calls==['REEVAL_PRIMARY']

def test_browser_one_contextual_action_new_review_and_draft(ready):
    import subprocess,os,urllib.request,urllib.parse
    from playwright.sync_api import sync_playwright
    root,target,c,h,op,state,calls,d,*_=ready
    repo=Path(__file__).parents[1];out=repo/'outputs/i41_v10_2';base='http://127.0.0.1:5188'
    # Only OS process plumbing reaches Vite and the isolated headless browser.
    allow={'SYSTEMROOT','WINDIR','TEMP','TMP','PATH','PATHEXT','COMSPEC','USERPROFILE','APPDATA','LOCALAPPDATA','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMDATA','OS','HOMEDRIVE','HOMEPATH'}
    env={k:v for k,v in os.environ.items() if k.upper() in allow}
    log=(out/'browser_vite.log').open('w',encoding='utf-8')
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5188','--strictPort'],cwd=repo/'ui/web',env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(100):
            try:urllib.request.urlopen(base,timeout=1).close();break
            except OSError:time.sleep(.1)
        else:pytest.fail('Local fixture Vite unavailable')
        html="""<!doctype html><html lang='es'><meta charset='utf-8'><body><script type='module'>import '/src/styles.css';import {renderPreCodeWizardView} from '/src/pages/PreCodeWizardView.ts';document.body.append(renderPreCodeWizardView(()=>null,{}));</script></body></html>"""
        with sync_playwright() as p:
            browser=p.chromium.launch(channel='chrome',headless=True,env=env);context=browser.new_context(viewport={'width':1280,'height':900});external=[];posts=[]
            def bridge(route):
                url=route.request.url
                if url==base+'/__v10_2.html':return route.fulfill(body=html,content_type='text/html')
                if '/api/v1/' in url:
                    if route.request.method=='OPTIONS':return route.fulfill(status=204,headers={'access-control-allow-origin':base,'access-control-allow-credentials':'true','access-control-allow-methods':'GET,POST,OPTIONS','access-control-allow-headers':'content-type,x-devpilot-csrf,authorization'})
                    path=urllib.parse.urlsplit(url);response=c.request(route.request.method,path.path+('?' + path.query if path.query else ''),content=route.request.post_data,headers={**h,'content-type':'application/json'})
                    if route.request.method=='POST':posts.append({'path':path.path,'status':response.status_code,'action':json.loads(route.request.post_data or '{}').get('e_action')})
                    return route.fulfill(status=response.status_code,body=response.content,headers={'content-type':'application/json','access-control-allow-origin':base,'access-control-allow-credentials':'true'})
                if url.startswith(base):return route.continue_()
                external.append(url);return route.abort()
            context.route('**/*',bridge);page=context.new_page();dialogs=[];page.on('dialog',lambda dialog:(dialogs.append(dialog.message),dialog.accept()))
            page.goto(base+'/__v10_2.html');page.get_by_label('Modo de autoría',exact=True).select_option('IE_E');action=page.get_by_role('button',name='Reevaluar una vez el mismo RAW con evidencia v2',exact=True);action.wait_for();assert action.count()==1
            action.click();page.wait_for_selector('[data-historical-evaluation]')
            assert calls==['REEVAL_PRIMARY'] and '3.90/5' in page.locator('[data-historical-evaluation]').text_content()
            assert 'pendiente de configurar' not in page.locator('[data-same-raw-evaluation]').text_content()
            assert 'Costo adicional máximo' in dialogs[0] and 'sin AUTHOR ni REFINER' in dialogs[0]
            assert page.get_by_role('button',name='Crear DRAFT gobernado',exact=False).count()==0
            second=context.new_page();second.goto(base+'/__v10_2.html');second.get_by_label('Modo de autoría',exact=True).select_option('IE_E');second.wait_for_selector('[data-historical-evaluation]');assert second.get_by_role('button',name='Reevaluar una vez el mismo RAW con evidencia v2',exact=True).count()==0;second.close()
            page.reload();page.wait_for_selector('[data-historical-evaluation]');assert page.get_by_role('button',name='Reevaluar una vez el mismo RAW con evidencia v2',exact=True).count()==0
            page.get_by_role('button',name='Registrar revisión del candidato (sin aprobar)',exact=True).click()
            page.get_by_role('button',name='Crear DRAFT gobernado: RAW intacto + metadatos (sin aprobar)',exact=True).wait_for()
            assert page.get_by_text('Revisión registrada; no implica aprobación ni escritura documental.').count()==1
            page.screenshot(path=str(out/'ui_same_raw_fixture.png'),full_page=True)
            page.get_by_role('button',name='Crear DRAFT gobernado: RAW intacto + metadatos (sin aprobar)',exact=True).click()
            page.wait_for_selector('[data-stage-status="DRAFT"]')
            assert calls==['REEVAL_PRIMARY'] and not external
            (out/'UI_RESULT.json').write_text(json.dumps({'status':'PASS_FIXTURE_ONLY','backend':'real TestClient, representative policies; only provider HTTPS replaced','checks':['single contextual action and explicit cost confirmation','one Claude request, zero additional AUTHOR/REFINER','3.90 historical score retained','reload and second tab show no second dispatch','new review by result hash before common DRAFT','review observed != approval'],'posts':posts,'external_requests':external,'real_inferences':0},indent=2),encoding='utf-8')
            browser.close()
    finally:server.terminate();server.wait(timeout=15);log.close()
