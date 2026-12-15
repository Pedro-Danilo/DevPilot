from pathlib import Path
from copy import deepcopy
import json,shutil
import pytest
from devpilot_core.modeling import external_catalogue as ec
from devpilot_core.modeling.catalog import ModelCapabilityCatalog
from devpilot_core.modeling.authoring_role_binding import resolve_catalogue,ROUTES,NEXT_FAMILIES,role_fingerprint,mode_policy
from devpilot_core.policy.authoring_budget import sha
from devpilot_core.application.authoring_workspace_e import reusable_authoring_selection
from test_ie_int04_i02_c_flow import pilot,KEY
ROOT=Path(__file__).resolve().parents[1]
PREF={'author_route':'ie-authoring-openai','evaluator_route':'ie-authoring-anthropic','refiner_route':'ie-authoring-openai','strategy':'A0','refinement':True}
ROLES={'AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY'}
def keys():
    return [dict(workspace_id='i42-validacion',semantic_type=s,stage=v[0],artifact_id=v[1]) for s,v in NEXT_FAMILIES.items()]
def extend(root,b):
    b=deepcopy(b)
    for name in ('BASIS','OPENAI','ANTHROPIC'):
        rel='docs/validation/IE_I42_DEF_'+name+'.json';shutil.copyfile(ROOT/rel,root/rel)
    for row in b['role_authorities'][:2]:
        ref='docs/validation/IE_I42_DEF_'+row['provider_id'].upper()+'.json';raw=(root/ref).read_bytes();b['role_authorities'].append({**row,'authority_ref':ref,'authority_sha256':sha(raw),'roles':json.loads(raw)['roles']})
    b['workspace_preferences']={'i42-validacion':PREF};return b

def resolver(root,b,key):
    p=json.loads((root/'.devpilot/modeling/external_provider_enablement_policy.json').read_bytes())['authoring_e_staging']
    return resolve_catalogue(root,ModelCapabilityCatalog(root),{**p,'role_authorities':b['role_authorities']},include_configuration=False,artifact_key=key)

def test_three_families_and_preserve_historical_fingerprints(pilot):
    root,old=pilot;b=extend(root,old)
    assert ec.validate(root,b)['provisional_authorities']==4
    for k in (KEY,dict(workspace_id='i42-validacion',semantic_type='discovery',stage='PROBLEM_DISCOVERY',artifact_id='mip.artifact.phase01.01')):
        routes,_=resolver(root,old,k);before={i:role_fingerprint(i) for i in routes};routes,_=resolver(root,b,k);assert before=={i:role_fingerprint(i) for i in routes}
    for k in keys():
        routes,denied=resolver(root,b,k);assert not denied and len(routes)==2,(k,denied)
        assert {r for x in routes.values() for r in x['roles']}==ROLES and all(x['proof']['competence_verified'] is False for x in routes.values())
        models=[dict(id=i,access_route=x['access_route'],canonical_model_id=x['canonical_model_id'],**{f:role in x['roles'] for f,role in [('author_eligible','AUTHOR'),('evaluator_eligible','EVALUATOR_PRIMARY'),('refiner_eligible','REFINER'),('reeval_eligible','REEVAL_PRIMARY')]}) for i,x in routes.items()]
        selected=reusable_authoring_selection({'models':models,'workspace_preferences':PREF});assert selected['author']==selected['refiner'] and selected['evaluator']!=selected['author'] and selected['refinement'] and not selected['preference_needs_review']
        p=json.loads((root/'.devpilot/modeling/external_provider_enablement_policy.json').read_bytes())['authoring_e_staging']; assert not mode_policy(root,k['workspace_id'],'SINGLE_PILOT_UNCALIBRATED',p,artifact_key=k)['execution_authorized']
    ROUTES.set({})

def test_scope_drift_duplicate_and_no_fallback(pilot):
    root,old=pilot;b=extend(root,old)
    for k in keys():
        for delta in ({'workspace_id':'other'},{'artifact_id':'wrong'},{'stage':'WRONG'},{'semantic_type':'requirements'}):
            routes,_=resolver(root,b,{**k,**delta});assert not routes
    k=keys()[0];dupe=deepcopy(b);dupe['role_authorities'].append(dupe['role_authorities'][-1]);routes,denied=resolver(root,dupe,k);assert denied and not any('REEVAL_PRIMARY' in r['roles'] for r in routes.values())
    path=root/'docs/validation/IE_I42_DEF_BASIS.json';raw=path.read_bytes();path.write_bytes(raw+b' ');routes,denied=resolver(root,b,k);assert denied and not routes;path.write_bytes(raw)
    path=root/'docs/validation/IE_I42_ROLE_OPENAI.json';path.write_bytes(path.read_bytes()+b' ');routes,denied=resolver(root,b,k);assert denied and not any('AUTHOR' in r['roles'] for r in routes.values());ROUTES.set({})

def test_registry_preview_commit_no_scope_or_dispatch(pilot):
    root,old=pilot; b=extend(root,old);current=ec.load(root);payload={'bundle':b,'expected_revision':current['revision']}
    preview=ec.register(root,payload,'fixture-owner');assert ec.load(root)==current
    out=ec.register(root,{**payload,'confirmed':True,'expected_plan_sha256':preview['plan_sha256']},'fixture-owner');assert out['model_calls']==0
    saved=ec.load(root);assert saved['bundle']['role_authorities'][:4]==old['role_authorities'];assert not saved['bundle'].get('artifact_scope_refs');assert saved['bundle']['workspace_preferences']['i42-validacion']==PREF
    with pytest.raises(ValueError):ec.register(root,payload,'fixture-owner')
