"""COR02-B: additive capabilities, ordinary local API, zero real calls."""
from pathlib import Path
from types import SimpleNamespace
import json
import shutil
import pytest
from devpilot_core.application.pre_code_catalog import PreCodeCatalog, LOCAL_CAPABILITY_POLICY, LOCAL_I02_STAGES
from devpilot_core.application import r02_07_semantic as local
from test_ie_int04_i02_b_chain import wizard_runtime
from test_ie_int04_i02_b_cont import status, post, freeze, BASE
from test_ie_int04_i02_cor01 import snapshot

ROOT=Path(__file__).resolve().parents[1]

def test_additive_capability_exact_catalog_pin_and_legacy():
    cat=PreCodeCatalog(ROOT);pin=cat.pin('2.0.0');base=cat.load(pin);effective=cat.effective(base)
    assert cat.pin('2.0.0')==pin and cat.load(pin)==base
    assert effective['local_capability']['version']=='1.0.0'
    for a,b in zip(base['stages'],effective['stages']):
        assert b==({**a,'allowed_modes':a['allowed_modes']+['LOCAL_MODEL']} if a['stage_id'] in LOCAL_I02_STAGES else a)
    legacy=cat.load();assert cat.effective(legacy)==legacy
    assert len(effective['stages'])==15 and len(legacy['stages'])==7

def test_profile_quality_not_empty_or_security_hold():
    assert not local.profile_local_findings('## Alcance\nContenido verificable.\n## Riesgos\nPendiente verificar.',['Alcance','Riesgos'])
    assert local.profile_local_findings('## Alcance\n## Riesgos\n',['Alcance','Riesgos'])
    assert local.profile_local_findings('## Alcance\n'+local.SECURITY_HOLD_MARKER,['Alcance'])

@pytest.mark.parametrize('stage',LOCAL_I02_STAGES)
def test_profile_binding_uses_registered_family(stage):
    cat=PreCodeCatalog(ROOT);s=next(x for x in cat.effective(cat.load(cat.pin('2.0.0')))['stages'] if x['stage_id']==stage)
    assert 'LOCAL_MODEL' in s['allowed_modes']
    from devpilot_core.application.authoring_workspace_e import _descriptor
    d=_descriptor(ROOT,'fixture',s,cat.pin('2.0.0'))
    assert d['stage_id']==stage and d['artifact_key']['semantic_type']==s['semantic_type']
    assert d['dependency_profile_id']==s['dependency_profile_id']


def test_authenticated_local_profile_discovery(wizard_runtime,monkeypatch):
    root,target,c,h,need,_=wizard_runtime
    from devpilot_core.modeling import local_text_capability, authoring_e
    def deny(*a,**k):raise AssertionError('No external dispatch')
    monkeypatch.setattr(authoring_e,'_https_post',deny)
    calls=[]
    profile=json.loads((root/'docs/validation/artifact_profiles.json').read_text())
    row=next(x for x in profile['authoring_bindings']['bindings'] if x['semantic_type']=='discovery')
    text='\n'.join('## '+heading+'\nEl taller registra pedidos. Se requiere conservar el historial. Las decisiones pendientes requieren revisión del Owner.' for heading in row['required_headings'])
    class Fake:
        def __init__(self,*a,**k):pass
        def health(self):return SimpleNamespace(ok=True,data={'models':['fixture-local']})
        def _post_json(self,path,body,**kw):
            calls.append(body);assert path=='/api/generate';return SimpleNamespace(ok=True,metadata={'response':text,'done_reason':'stop'})
    monkeypatch.setattr(local,'OllamaAdapter',Fake)
    monkeypatch.setattr(local_text_capability,'require_text_capability',lambda *a,**k:None)
    before=snapshot(root,target);p=status(c,h);assert snapshot(root,target)==before
    assert p['authoring_local']['required_sources']==['owner-constraints'],p['authoring_local']
    assert p['authoring_local']['status']=='CONFIGURE_LOCAL'
    pin=p['catalog_selection'];assert 'LOCAL_MODEL' in p['stages'][0]['allowed_modes']
    r=c.post(BASE+'/stages/discovery/draft',headers=h,json={'mode':'LOCAL_MODEL','content':'','model':'fixture-local'});assert not r.json()['ok'],r.text
    assert calls==[]
    post(c,h,'discovery',{'mode':'LOCAL_MODEL','e_action':'configure','e_policy':{'sources':{'owner-constraints':'Sin restricciones empresariales adicionales definidas.'}}})
    assert calls==[]
    assert (target/'docs/00_intake/business-need.txt').read_text()==need
    p=status(c,h);assert p['authoring_local']['status']=='READY_LOCAL',p['authoring_local'];assert p['catalog_selection']==pin
    result=post(c,h,'discovery',{'mode':'LOCAL_MODEL','model':'fixture-local'});assert result['ok'],result
    assert len(calls)==1 and 'fixture' in calls[0]['model'] and need.splitlines()[0] in calls[0]['prompt']
    p=status(c,h);s=p['stages'][0];assert s['status']=='DRAFT',s
    assert not (target/'docs/00_product/problem_statement.md').exists()
    # Candidate and immutable provenance on ordinary route; no Q2 credit.
    receipts=list((root/'outputs/mp132_r02_07'/target.name/'discovery').glob('*.json'));assert len(receipts)==1,receipts
    saved=json.loads(receipts[0].read_bytes());prov=saved['provenance'];assert prov['external_api_used'] is False and prov['professional_verified'] is False
    assert len(prov['profile_local_binding']['sources'])==3
    assert not prov['quality_findings'],prov['quality_findings']
    assert p['catalog_selection']==pin
    freeze(c,h,'discovery')
    p=status(c,h);assert p['current_stage_id']=='business-case',p
    assert p['catalog_selection']==pin and p['authoring_local']['status']=='READY_LOCAL',p.get('authoring_local')
    assert len(calls)==1


def test_policy_rejects_wrong_base_and_unknown_stage(tmp_path):
    base=PreCodeCatalog(ROOT).load(PreCodeCatalog(ROOT).pin('2.0.0'))
    for rel in (LOCAL_CAPABILITY_POLICY,Path('.devpilot/gsdlc/pre_code_wizard_catalog_v2.json')):
        path=tmp_path/rel;path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,path)
    file=tmp_path/LOCAL_CAPABILITY_POLICY;policy=json.loads(file.read_text());policy['stages'].append('domain-rules');file.write_text(json.dumps(policy))
    with pytest.raises(ValueError,match='PRE_CODE_LOCAL_CAPABILITY_INVALID'):PreCodeCatalog(tmp_path).effective(base)
    policy['stages'].pop();policy['catalog_lf_sha256']='0'*64;file.write_text(json.dumps(policy))
    with pytest.raises(ValueError,match='PRE_CODE_LOCAL_CAPABILITY_INVALID'):PreCodeCatalog(tmp_path).effective(base)


def test_profile_context_budget_blocks_before_transport(tmp_path,monkeypatch):
    monkeypatch.setattr(local,'_require_document_scope',lambda *a,**k:None)
    def deny(*a,**k):raise AssertionError('No transport or provider config before bound')
    monkeypatch.setattr(local.ProviderRegistry,'load',deny)
    ctx={'artifact_key':{'workspace_id':'fixture'},'sources':{'business-need':{'text':'context '*5000,'sha256':'a'*64,'source_ref':'fixture'}},'headings':['Alcance'],'obligations':['scope'],'label':'Discovery','max_context_tokens':4096}
    with pytest.raises(ValueError,match='LOCAL_PROFILE_CONTEXT_BUDGET_EXCEEDED'):
        local.generate_profile_local(tmp_path,workspace_id='fixture',workspace_root=tmp_path/'w',stage_id='discovery',model='fixture-local',profile_context=ctx,capability={'version':'1.0.0'})
    assert not (tmp_path/'outputs').exists()
