"""Declarative, hash-bound successor contracts. No model or approval authority."""
from copy import deepcopy
from pathlib import Path
from devpilot_core.validation.authoring_identity import require, sha, strict_json, _physical_d_path
from devpilot_core.policy.authoring_budget import digest

POLICY=Path('.devpilot/gsdlc/pre_code_block_i03_v1.json')
CAT=Path('.devpilot/gsdlc/pre_code_wizard_catalog_v2.json')
DEP=Path('docs/validation/product_definition_dependency_profiles.json')
PROFILE=Path('docs/validation/artifact_profiles.json')

def load(root, payload=None):
    root=Path(root); path=root/POLICY
    if not path.exists() and not path.is_symlink():return None
    _physical_d_path(path); data=strict_json(path.read_bytes())
    require(data['schema']=='IE-PRECODE-BLOCK/1' and data['version']=='1.0.0' and data['block']=='I03' and data['scope']=='E_LIMITED_PILOT','PRE_CODE_BLOCK_SCOPE_INVALID')
    for field,ref in [('catalog_lf_sha256',CAT),('dependency_lf_sha256',DEP),('profiles_lf_sha256',PROFILE)]:
        require(data[field]==sha((root/ref).read_bytes().replace(b'\r\n',b'\n')),'PRE_CODE_BLOCK_AUTHORITY_STALE')
    base=payload or strict_json((root/CAT).read_bytes()); stages={s['stage_id']:s for s in base['stages']}
    rows=data['stages']; ids=[s['stage_id'] for s in rows]
    require(ids==[s['stage_id'] for s in base['stages'] if s['tranche']==data['block']],'PRE_CODE_BLOCK_FAMILY_SET')
    for row in rows:
        stage=stages[row['stage_id']]; parents=row['depends_on']; dep=row['dependency']
        require(len(set(parents))==len(parents) and set(stage['depends_on'])<=set(parents) and all(p in stages and stages[p]['order']<stage['order'] for p in parents),'PRE_CODE_BLOCK_DAG')
        require(dep['artifact_type']==stage['semantic_type'] and dep['profile_version']==data['version'],'PRE_CODE_BLOCK_PROFILE')
        expected=[stages[p]['semantic_type'] for p in parents]+['owner-decision-register','owner-constraints']
        require([d['artifact_type'] for d in dep['required_upstream']]==expected and all(d['required_lifecycle']=='FROZEN' and d['namespace']=='project' and d['min_authority_rank']==(80 if d['artifact_type'].startswith('owner-') else 100) for d in dep['required_upstream']),'PRE_CODE_BLOCK_SOURCE_AUTHORITY')
        require(type(dep['max_context_tokens']) is int and 0<dep['max_context_tokens']<=65536,'PRE_CODE_BLOCK_CONTEXT_CAP')
    require(data['workspace_ids'] and len(set(data['workspace_ids']))==len(data['workspace_ids']) and all(type(w) is str for w in data['workspace_ids']),'PRE_CODE_BLOCK_WORKSPACES')
    require(data['future_candidate_bytes']==[16384,32768,49152],'PRE_CODE_BLOCK_FORECAST')
    return data

def effective(root,payload,workspace=None):
    if payload.get('version')!='2.0.0':return payload
    data=load(root,payload)
    if not data or workspace not in data['workspace_ids']:return payload
    out=deepcopy(payload); by={s['stage_id']:s for s in out['stages']}
    for row in data['stages']:
        stage=by[row['stage_id']]; dep=row['dependency']
        stage.update(operative=True,depends_on=row['depends_on'],dependency_profile_id=dep['profile_id'],dependency_profile_version=dep['profile_version'],dependency_contract_sha256=digest(dep),professional_status='E_LIMITED_PILOT',availability_reason='Bloque I03: piloto SINGLE provisional. Requiere autoridad de ciclo, preflight y consentimiento; sin calibración DUAL.')
        stage['allowed_modes']=list(dict.fromkeys(stage['allowed_modes']+['IE_D','IE_E','MANUAL','IMPORT']))
    out['block_capability']={'block':data['block'],'version':data['version'],'sha256':digest(data),'scope':data['scope']}
    return out

def dependency(root,target):
    data=load(root)
    require(data is not None,'PRE_CODE_BLOCK_MISSING')
    matches=[r['dependency'] for r in data['stages'] if r['stage_id']==target['stage_id']]
    require(len(matches)==1 and digest(matches[0])==target.get('dependency_contract_sha256') and matches[0]['profile_id']==target['dependency_profile_id'] and matches[0]['profile_version']==target['dependency_profile_version'],'PRE_CODE_BLOCK_DEPENDENCY_STALE')
    return matches[0]

def common_stage(stage):
    return bool(stage and stage.get('operative') and 'IE_D' in stage.get('allowed_modes',[]) and stage.get('dependency_profile_id'))

def plan(root,catalog,state,workspace,workspace_root,engineering_rows):
    """Read-only exact known sizes and hypothetical future ranges; no egress."""
    from .pre_code_authority import validate_catalog_frozen_source
    from .pre_code_catalog import PreCodeCatalog
    data=load(root)
    if not data or not catalog.get('block_capability'):return None
    stages={s['stage_id']:s for s in catalog['stages']}; bytype={s['semantic_type']:s for s in stages.values()}
    result=[]
    for row in data['stages']:
        stage=stages[row['stage_id']]; dep=row['dependency']; binding=PreCodeCatalog(root).binding(stage,workspace); known=0; future=0; sources=[]
        for req in dep['required_upstream']:
            sid=req['artifact_type']; matches=[a for a in engineering_rows if a.get('artifact_id')==sid]; info={'source_id':sid}
            if not matches:
                status='FUTURE' if sid in bytype and bytype[sid]['tranche']==data['block'] and state['stages'][bytype[sid]['stage_id']].get('status')!='FROZEN' else 'MISSING'
                if status=='FUTURE':future+=1
                info['status']=status
            else:
                try:
                    require(len(matches)==1,'SOURCE_AMBIGUOUS'); a=matches[0]; p=workspace_root/a['source_ref']; _physical_d_path(p)
                    require(p.resolve().is_relative_to(workspace_root.resolve()) and a['lifecycle']=='FROZEN' and a['namespace']=='project' and a['authority_rank']>=req['min_authority_rank'],'SOURCE_AUTHORITY')
                    raw=p.read_bytes();require(sha(raw)==a['fingerprint'],'SOURCE_HASH_STALE');raw.decode('utf8')
                    validate_catalog_frozen_source(root,workspace,sid,workspace_root)
                    known+=len(raw);info.update(status='VERIFIED',bytes=len(raw),sha256=sha(raw))
                except (ValueError,OSError,KeyError,TypeError):info['status']='STALE_OR_DENIED'
            sources.append(info)
        estimates=[known+future*n for n in data['future_candidate_bytes']]
        from devpilot_core.modeling.authoring_capacity_profile import profile
        cap_profile=profile(root,{'workspace_id':workspace,'semantic_type':stage['semantic_type'],'stage':stage['mip_stage'],'artifact_id':(stage['mip_artifact_ids'] or ['precode.'+stage['stage_id']])[0]})
        wire_limit=cap_profile['routes']['anthropic']['max_input'] if cap_profile else 128000
        wire_scenarios=[{'future_document_bytes':n,'source_bytes':volume,'source_plus_candidate_bytes':volume+n,'wire_limit':wire_limit,'status':'EXCEEDS_WIRE_LOWER_BOUND' if volume+n>wire_limit else 'NEEDS_SERIALIZER_CHECK'} for n,volume in ((n,known+future*n) for n in sorted(set(data['future_candidate_bytes']+[21504])))]
        bad=any(s['status'] in ('MISSING','STALE_OR_DENIED') for s in sources)
        result.append({'stage_id':stage['stage_id'],'label':stage['label'],'profile':binding['profile_id'],'rubric_version':binding['rubric_version'],'obligations':binding['obligations'],'sources':sources,'known_bytes':known,'future_sources':future,'estimated_source_bytes':estimates,'wire_scenarios':wire_scenarios,'source_byte_ceiling':min(200000,dep['max_context_tokens']*4),'status':'BLOCK_SOURCE' if bad else 'WAIT_UPSTREAM' if future else 'SOURCE_READY' if known<=min(200000,dep['max_context_tokens']*4) else 'BLOCK_CAPACITY','professional_execution':'REQUIRES_EXACT_CYCLE_AUTHORITY','forecast_kind':'SOURCE_VOLUME_ONLY_NOT_WIRE_OR_COST'})
    return {'block':data['block'],'scope':data['scope'],'families':result,'model_calls':0,'budget_authorized':False,'note':'Previsión de fuentes, no de costo ni garantía de capacidad de proveedor. Se recalcula al consultar; los documentos futuros no son fuentes autorizadas.'}


def scope_key(root,key):
    if not isinstance(key,dict):return False
    data=load(root)
    if not data or key.get('workspace_id') not in data['workspace_ids']:return False
    base=strict_json((Path(root)/CAT).read_bytes());stages={s['stage_id']:s for s in base['stages']}
    for row in data['stages']:
        stage=stages[row['stage_id']]
        expected={'workspace_id':key['workspace_id'],'semantic_type':stage['semantic_type'],'stage':stage['mip_stage'],'artifact_id':(stage['mip_artifact_ids'] or ['precode.'+stage['stage_id']])[0]}
        if key==expected:return True
    return False


def verify_transfer_sources(root,workspace,workspace_root,stage,derivation):
    """Recheck all sources for a transferred E candidate, including intake."""
    if derivation.get('schema')!='IE-E-TRANSFER/1':return
    require(derivation.get('dependency_contract_sha256')==stage['dependency_contract_sha256'],'PRE_CODE_BLOCK_TRANSFER_CONTRACT_STALE')
    from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
    data=load(root);dep=next(r['dependency'] for r in data['stages'] if r['stage_id']==stage['stage_id'])
    pins=derivation.get('source_pins',{});require(set(pins)=={s['artifact_type'] for s in dep['required_upstream']},'PRE_CODE_BLOCK_TRANSFER_SOURCE_SET')
    repo=WorkspaceEngineeringStateRepository(root,registry_path='outputs/runtime/active_workspace_registry.json')
    es=repo.load(workspace);require(repo.binding(workspace).root==workspace_root.resolve(),'PRE_CODE_BLOCK_TRANSFER_WORKSPACE')
    for req in dep['required_upstream']:
        sid=req['artifact_type'];pin=pins[sid];rows=[a for a in es.artifacts if a.get('artifact_id')==sid]
        require(len(rows)==1,'PRE_CODE_BLOCK_TRANSFER_SOURCE_MISSING');a=rows[0]
        require(a.get('source_ref')==pin['source_ref'] and a.get('fingerprint')==pin['sha256'] and a.get('lifecycle')=='FROZEN' and a.get('namespace')=='project' and a.get('authority_rank',0)>=req['min_authority_rank'],'PRE_CODE_BLOCK_TRANSFER_SOURCE_STALE')
        p=workspace_root/pin['source_ref'];_physical_d_path(p);require(p.resolve().is_relative_to(workspace_root.resolve()) and sha(p.read_bytes())==pin['sha256'],'PRE_CODE_BLOCK_TRANSFER_SOURCE_STALE')


def rnf_present(raw):
    from devpilot_core.validators.artifact import normalize_heading
    import re
    try:text=raw.decode('utf8')
    except UnicodeError:return False
    headings=list(re.finditer(r'(?m)^\s{0,3}#{1,6}\s+([^\n]+)',text))
    for i,h in enumerate(headings):
        name=normalize_heading(h.group(1).strip().rstrip('#').strip())
        if 'requerimientos no funcionales' in name or 'requisitos no funcionales' in name or re.search(r'\brnf\b',name):
            end=headings[i+1].start() if i+1<len(headings) else len(text)
            if re.search(r'[A-Za-zÁÉÍÓÚáéíóúñÑ0-9]',text[h.end():end]):return True
    return False
