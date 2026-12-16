"""I04 contract tests; no external transport or live workspace mutations."""
import json
from pathlib import Path
import shutil
import pytest
from devpilot_core.application import pre_code_blocks as b
from devpilot_core.application.pre_code_catalog import PreCodeCatalog
from devpilot_core.application.authoring_workspace_e import _descriptor
from devpilot_core.application.architecture_block_contract import diagram_structure,proposal_index,proposal_companion_plan
from devpilot_core.validation.authoring_identity import IdentityBlock
from devpilot_core.policy.authoring_budget import digest
ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture
def isolated_catalog(tmp_path):
    # Copy only engineering authorities. Never copy outputs or mutate AC09 live.
    for rel in (Path('.devpilot/gsdlc'), Path('docs/schemas')):
        shutil.copytree(ROOT/rel, tmp_path/rel)
    for rel in (b.PROFILE, b.DEP, Path('docs/validation/IE_I44_OWNER_EQUIVALENCE.json')):
        dst=tmp_path/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,dst)
    # Historical professional profiles can reference payload schemas outside docs/schemas.
    for row in json.loads((ROOT/b.PROFILE).read_bytes()).get('profiles',[]):
        rel=row.get('payload_schema_ref')
        if rel and not (tmp_path/rel).exists():
            dst=tmp_path/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,dst)
    return tmp_path

@pytest.mark.parametrize('activated',[False,True],ids=['staging','ac09'])
def test_three_profiles_single_catalog_no_egress(isolated_catalog,activated):
    root=isolated_catalog
    contract=b.load(root,block='I04')
    if activated:
        receipt=root/b.I04_RECEIPT;receipt.parent.mkdir(parents=True)
        receipt.write_text(json.dumps(b.activation_payload(root,contract)),encoding='utf8')
    c=PreCodeCatalog(root);pin=c.pin('2.0.0');base=c.load(pin);other=c.effective(base,'other');active=c.effective(base,'i42-validacion')
    assert [r['block'] for r in active['block_capabilities']]==['I03','I04']
    assert active['stages'][:5]==other['stages'][:5] and active['stages'][12:]==other['stages'][12:]
    assert not other.get('block_capabilities') and other['stages'][9:12]==base['stages'][9:12] and c.pin('2.0.0')==pin
    assert active['block_capabilities'][1]['scope']==('E_LIMITED_PILOT' if activated else 'D_STAGING_ONLY')
    contract=b.load(root,block='I04')
    assert contract['egress_authorized'] is False and contract['source_write_authorized'] is False
    for s in active['stages'][9:12]:
        desc=_descriptor(root,'i42-validacion',s,pin);dep=b.dependency(root,desc)
        assert s['allowed_modes']==(['IE_D','IE_E'] if activated else [])
        assert s['professional_status']==('E_LIMITED_PILOT' if activated else 'I04_STAGING_ONLY')
        assert b.common_stage(s)==activated and b.scope_key(root,desc['artifact_key'])==activated
        assert not b.scope_key(root,dict(desc['artifact_key'],workspace_id='foreign'))
        assert dep['artifact_type']==s['semantic_type'] and digest(dep)==desc['dependency_contract_sha256']
    assert 'architecture' in active['stages'][10]['depends_on']
    assert 'technology-options' in active['stages'][11]['depends_on']

@pytest.mark.parametrize('field,value',[('contract_sha256','0'*64),('workspace_id','foreign'),('no_dispatch_grant',False),('no_spend_grant',False),('status','INVALID')])
def test_invalid_activation_receipt_denied(isolated_catalog,field,value):
    root=isolated_catalog;contract=b.load(root,block='I04')
    data=b.activation_payload(root,contract);data[field]=value
    receipt=root/b.I04_RECEIPT;receipt.parent.mkdir(parents=True)
    receipt.write_text(json.dumps(data),encoding='utf8')
    with pytest.raises(IdentityBlock,match='PRE_CODE_I04_ACTIVATION_DRIFT'):
        b.load(root,block='I04')

@pytest.mark.parametrize('activated',[False,True],ids=['staging','ac09'])
def test_preceding_block_unchanged(isolated_catalog,activated):
    root=isolated_catalog
    if activated:
        receipt=root/b.I04_RECEIPT;receipt.parent.mkdir(parents=True)
        receipt.write_text(json.dumps(b.activation_payload(root,b.load(root,block='I04'))),encoding='utf8')
    c=PreCodeCatalog(root);base=c.load(c.pin('2.0.0'));active=c.effective(base,'i42-validacion')
    from unittest.mock import patch
    orig=b.load_all
    with patch.object(b,'load_all',side_effect=lambda *a,**k:[x for x in orig(*a,**k) if x['block']=='I03']):
        prev=c.effective(base,'i42-validacion')
    assert prev['stages'][:9]==active['stages'][:9] and prev['block_capability']==active['block_capability']

def test_contract_tamper_and_fail_closed(tmp_path):
    for rel in (*b.POLICIES.values(),b.CAT,b.DEP,b.PROFILE,Path("docs/validation/IE_I44_OWNER_EQUIVALENCE.json")):
        dst=tmp_path/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,dst)
    p=tmp_path/b.POLICIES['I04'];value=json.loads(p.read_bytes());value['stages'][0]['instructions'].append('change');p.write_text(json.dumps(value),encoding='utf8')
    with pytest.raises(IdentityBlock,match='INSTRUCTIONS_DRIFT'):b.load(tmp_path,block='I04')
    value=json.loads((ROOT/b.POLICIES['I04']).read_bytes());value['egress_authorized']=True;p.write_text(json.dumps(value),encoding='utf8')
    with pytest.raises(IdentityBlock,match='NO_IMPLICIT_GRANT'):b.load(tmp_path,block='I04')

DIAGRAM=b'## C1 Contexto\n```mermaid\nflowchart TB\nA-->B\n```\n## C2 Contenedores\n```mermaid\nflowchart LR\nB-->C\n```\n'
@pytest.mark.parametrize('raw,code',[(DIAGRAM,None),(DIAGRAM[:-4], 'MERMAID_UNCLOSED'),(DIAGRAM.replace(b'B-->C',b'A-->B').replace(b'flowchart LR',b'flowchart TB'),'MERMAID_DUPLICATE_BODY'),(DIAGRAM.replace(b'A-->B',b'click A "https://example.com"'),'MERMAID_UNSAFE_DIRECTIVE'),(b'## Texto\nNada\n','ARCHITECTURE_C1_C2_MISSING'),(DIAGRAM.replace(b'B-->C',b'' ).replace(b'flowchart LR\n',b''),'MERMAID_EMPTY')])
def test_diagrams(raw,code):
    p=diagram_structure(raw);assert not p['grammar_verified'] and not p['render_verified']
    assert (code in p['findings']) if code else p['status']=='STRUCTURE_ONLY_PASS'

ADR='''# Índice
### ADR-001 — Propuesta de persistencia
**Estado:** propuesta pendiente de Owner
**Contexto:** requisito pendiente.
**Drivers:** integridad.
**Alternativas:** A y B.
**Propuesta:** comparar A y B.
**Consecuencias adversas:** costo de operación.
**Reversibilidad:** exportar datos.
**Verificación:** prueba de migración.
'''.encode()

def test_proposal_plan_is_not_decision():
    p=proposal_companion_plan(ADR,architecture_sha256='a'*64,technology_sha256='b'*64,index_approval_id='APPROVAL-123')
    assert not p['decision_approved'] and not p['source_write'] and p['requires_separate_apply_approval']
    x=p['changes'][0];assert x['relative_path']=='docs/02_architecture/adrs/ADR-001-proposal.md' and ADR[x['byte_start']:x['byte_end']] in x['content'].encode()
    assert p==proposal_companion_plan(ADR,architecture_sha256='a'*64,technology_sha256='b'*64,index_approval_id='APPROVAL-123')

@pytest.mark.parametrize('raw,code',[(ADR.replace(b'propuesta pendiente de Owner',b'ACEPTADA'),'DECISION_STATE'),(ADR+ADR,'DUPLICATE'),(ADR.replace(b'**Drivers:**',b'**otro:**'),'FIELD_MISSING'),(ADR+b'```text\n','UNCLOSED_FENCE')])
def test_invalid_proposals(raw,code):
    with pytest.raises(ValueError,match=code):proposal_index(raw)

@pytest.mark.parametrize('name,extra',[('start_review',{}),('request_approval',{'reason':'test'}),('apply',{}),('freeze',{'review_id':'old','execution_id':'old','workspace_scopes':['i42-validacion']}),('architecture_adrs_prepare',{}),('architecture_adrs_request_approval',{'reason':'test'}),('architecture_adrs_apply',{})])
def test_staging_rejects_direct_mutation_before_state_load(name,extra,tmp_path):
    from devpilot_core.application.pre_code_wizard_service import PreCodeWizardApplicationService
    from unittest.mock import Mock
    class StagingService(PreCodeWizardApplicationService):
        @property
        def _stage_by_id(self):return {'architecture':{'professional_status':'I04_STAGING_ONLY'}}
    service=object.__new__(StagingService)
    service.root=tmp_path
    service._context=Mock(return_value=('i42-validacion',ROOT))
    service._identity=Mock(return_value=None)
    service._load_state=Mock(side_effect=AssertionError('must block before state load'))
    service._block=Mock(return_value='BLOCK')
    args={'actor':'owner','actor_role':'owner','session_principal':'owner','effective_roles':['owner'],**extra}
    if not name.startswith('architecture_adrs'):args['stage_id']='architecture'
    assert getattr(service,name)(**args)=='BLOCK'
    assert service._block.call_args.args[1]=='I04_STAGING_ONLY'
    service._load_state.assert_not_called()


def test_phase_capacity_not_misclassified_as_retry():
    from devpilot_core.application.authoring_workspace_e import resumable_job, PHASE_CAPACITY_BLOCKS
    for code in PHASE_CAPACITY_BLOCKS:
        assert resumable_job(None, {'phase_reservation_contract': True}, None, None, object(), {'status':'E_REVIEW_OR_RECONCILIATION_REQUIRED','diagnostic':code}) is None
