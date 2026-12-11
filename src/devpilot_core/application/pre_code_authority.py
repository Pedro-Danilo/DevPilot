"""Versioned Pre-code references, shared by the existing lifecycle readers.

The wizard row remains the authority. A successor never overwrites its frozen
predecessor; it becomes an upstream only after the ordinary exact-hash freeze.
"""
from pathlib import Path
import json,hashlib

STAGE_TYPES={'product-vision':'product-vision','scope':'mvp-scope','requirements':'requirements-specification'}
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
