import json,time
from pathlib import Path
import pytest
from devpilot_core.application import authoring_engine_e as engine, authoring_quality_e as q, authoring_workspace_e as workspace
from devpilot_core.modeling.authoring_e import EAuthorization, MODELS, ERequest, request_fingerprint, dispatch_e
from devpilot_core.policy.authoring_budget_e import DurableAuthoringBudget
from devpilot_core.policy.authoring_budget import canonical,digest,sha,AuthoringDenied
from test_ie_int04_i01_e import openai,claude
from test_ie_int02_i04_quality import integrated,sandbox
ROOT=Path(__file__).resolve().parents[1]

def test_policy_not_widened(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY','test-key-secret-never-shown')
    opts=workspace.configuration_options(ROOT)
    eligible=[m for m in opts['models'] if m['author_eligible'] or m['evaluator_eligible'] or m.get('secondary_eligible')]
    assert {m['id'] for m in eligible}=={'gpt-6.1-sol','claude-sonnet-5-5'} and len(opts['evaluation_modes'])==3
    assert 'test-key-secret-never-shown' not in str(opts)
    assert workspace._role_providers(ROOT,MODELS['openai'][0],MODELS['anthropic'][0],True)[0]==('AUTHOR','openai')
    for pair in [(MODELS['anthropic'][0],MODELS['openai'][0]),(MODELS['openai'][0],MODELS['openai'][0])]:
        with pytest.raises(AuthoringDenied):workspace._role_providers(ROOT,*pair,False)
    assert not next(x for x in opts['evaluation_modes'] if x['id']=='DUAL')['eligible']

def test_reverse_roles_spy_and_resume(integrated,tmp_path,monkeypatch):
    ctx,root,*_=integrated;t,p,e=q.context_parts(ctx);ws=t['key']['workspace_id'];h='a'*64
    auth=EAuthorization(ws,e['source_set_sha256'],h,(('AUTHOR','anthropic'),('EVALUATOR_PRIMARY','openai')),int(time.time())+300,'OWNER_AUTHORIZED_WORKSPACE_STAGING',True)
    a={'strategy':'A0','refinement':False,'mode':'SINGLE_PILOT_UNCALIBRATED'};req,caps=engine.plan(ctx,author_provider='anthropic',evaluator_provider='openai');assert req.provider=='anthropic' and caps['EVALUATOR_PRIMARY']==(5*128000)//2+10*engine.EVAL_CAP
    l=DurableAuthoringBudget(tmp_path/'native.sqlite',workspace=ws,cap=3000000)
    cycle=digest({'authorization':h,'workspace':ws,'context':sha(ctx.common),'strategy':'A0','refinement':False,'caps':caps});l.reserve(cycle,h,caps)
    raw='\n'.join('## '+v+'\nPropuesta documentada número '+str(i)+'.' for i,v in enumerate(p['required_headings']))
    calls=[];monkeypatch.setenv('OPENAI_API_KEY','spy-key-a');monkeypatch.setenv('ANTHROPIC_API_KEY','spy-key-b')
    def author(provider,body,key):calls.append(provider);return claude(raw)
    dispatch_e(req,auth,l,cycle,root=root,post=author)
    prior={'status':'E_REVIEW_OR_RECONCILIATION_REQUIRED','cycle':cycle,'raw':raw,'fidelity':{'raw_sha256':sha(raw.encode())}}
    assert workspace.resumable_q2(root,a,ctx,auth,l,prior)==cycle
    assert len(workspace.bound_attempts(ctx,auth,a,l))==2
    with pytest.raises(AuthoringDenied):workspace.bound_attempts(ctx,auth,a|{'strategy':'B0-H'},l)
    with pytest.raises(AuthoringDenied):workspace.resumable_q2(root,a,ctx,auth,l,prior|{'raw':'modified'})
    def judge(provider,body,key):
        calls.append(provider);assert provider=='openai';packet=json.loads(json.loads(body)['input']);res={k:packet[k] for k in ('alias','commitment','rubric_version')};res.update(intent='AUTHORING_PASS',fidelity='PASS',coverage='PASS',authority='PASS',structural='PASS',rows=[dict(slot=s,score=4,severity='NONE',kind='QUOTE',quote='Propuesta documentada número 0.',reason='Fixture',finding='') for s in packet['rubric_slots']]);return openai(json.dumps(res,ensure_ascii=False))
    result=engine.run(ctx,l,auth,root=root,post=judge,reuse_author=True);assert result['status']=='TEST_ONLY_E_OPERATIONAL_PILOT_WITH_FINDINGS',result;assert calls==['anthropic','openai'];assert workspace.resumable_q2(root,a,ctx,auth,l,prior) is None
