"""Versioned Pre-code references, shared by the existing lifecycle readers.

The wizard row remains the authority. A successor never overwrites its frozen
predecessor; it becomes an upstream only after the ordinary exact-hash freeze.
"""
from pathlib import Path
import json,hashlib

STAGE_TYPES={'discovery':'discovery','business-case':'business-case','stakeholders':'stakeholders','product-vision':'product-vision','scope':'mvp-scope','requirements':'requirements-specification','architecture':'architecture-document'}
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()

def stage_path(state,stage_id,default):
    row=state.get('stages',{}).get(stage_id,{})
    value=row.get('effective_relative_path',default)
    p=Path(value)
    if p.is_absolute() or '..' in p.parts or '\\' in value or ':' in value or not value.startswith('docs/'):
        raise ValueError('PRE_CODE_SUCCESSOR_PATH_DENIED')
    return value

def source_binding(root,record):
    """Policy/graph/source identity; completion metadata cannot renew it."""
    from devpilot_core.application import authoring_runtime_e as runtime
    graph=Path(root)/runtime.DEPENDENCY
    return digest({'sources':record.get('current_authorized_sources',{}),
                   'graph':hashlib.sha256(graph.read_bytes()).hexdigest()})

def frozen_stage_path(root,workspace,stage_id,default):
    p=Path(root)/'outputs/pre_code_wizard/gsdlc_05_e'/workspace/'state.json'
    if not p.is_file():return default
    state=json.loads(p.read_bytes());row=state['stages'][stage_id]
    if row.get('status')!='FROZEN':raise ValueError('PRE_CODE_UPSTREAM_NOT_FROZEN')
    engineering=Path(root)/'outputs/workspaces'/workspace/'engineering_state.json'
    if engineering.is_file():
        record=json.loads(engineering.read_bytes()).get('revalidation',{})
        affected=record.get('impact',{}).get('affected_artifact_types',[])
        if (stage_id in affected or STAGE_TYPES.get(stage_id) in affected) and row.get('source_revalidation_binding')!=source_binding(root,record):raise ValueError('PRE_CODE_UPSTREAM_STALE')
    return stage_path(state,stage_id,default)


def validate_catalog_frozen_source(platform_root,workspace_id,source_id,workspace_root,*,catalogs=None):
    """Validate transitive successor-catalog authority without changing history.

    The source reader invokes this after authenticating the workspace. No
    source content or user-provided path is promoted into authority here.
    """
    from devpilot_core.validation.authoring_identity import require,strict_json,sha,_physical_d_path
    from .pre_code_catalog import PreCodeCatalog
    root=Path(platform_root)
    state_path=root/'outputs/pre_code_wizard/gsdlc_05_e'/workspace_id/'state.json'
    if not state_path.is_file():return
    _physical_d_path(state_path);state=strict_json(state_path.read_bytes())
    if 'catalog_selection' not in state:return
    require(state.get('workspace_id')==workspace_id,'SOURCE_BINDING_STALE')
    catalogs=catalogs or PreCodeCatalog(root);catalog=catalogs.effective(catalogs.for_state(state),workspace_id)
    if catalog['schema_id']=='devpilot.gsdlc05e.pre_code_wizard_catalog.v1':return
    matches=[s for s in catalog['stages'] if s['semantic_type']==source_id]
    if not matches:return  # Intake and explicit decision registers keep their own authority.
    require(len(matches)==1,'SOURCE_AUTHORITY_BLOCK')
    stages={s['stage_id']:s for s in catalog['stages']};visited=set()
    def visit(stage_id):
        if stage_id in visited:return
        stage=stages[stage_id];row=state['stages'][stage_id]
        require(stage['operative'] and row.get('status')=='FROZEN'
                and not row.get('upstream_revalidation_required') and row.get('review_id')
                and row.get('execution_id') and row.get('approval_id'),'SOURCE_AUTHORITY_BLOCK')
        rel=stage_path(state,stage_id,stage['relative_path']);path=workspace_root/rel
        require(path.resolve().is_relative_to(workspace_root.resolve()),'SOURCE_SCOPE_BLOCK')
        _physical_d_path(path)
        require(path.is_file() and sha(path.read_bytes())==row.get('approved_sha256'),'SOURCE_AUTHORITY_BLOCK')
        if stage.get('tranche')=='I02' or stage.get('dependency_contract_sha256'):
            require(row.get('authoring_binding')==catalogs.binding(stage,workspace_id),'SOURCE_BINDING_STALE')
        if stage.get('dependency_contract_sha256'):
            from .pre_code_blocks import verify_transfer_sources
            verify_transfer_sources(root,workspace_id,workspace_root,stage,row.get('derivation') or {})
        expected={}
        for parent in stage['depends_on']:
            visit(parent);up=state['stages'][parent]
            expected[parent]={'relative_path':stage_path(state,parent,stages[parent]['relative_path']),
                'physical_sha256':up['approved_sha256'],'review_id':up['review_id'],
                'execution_id':up['execution_id'],'approval_id':up['approval_id']}
        require(row.get('upstream_pins',{})==expected,'SOURCE_BINDING_STALE')
        visited.add(stage_id)
    visit(matches[0]['stage_id'])
