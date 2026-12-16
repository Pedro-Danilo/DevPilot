"""Verified limited SINGLE scope; no consent, credential or global permission grant."""
from pathlib import Path
from decimal import Decimal
from contextlib import closing
import json,sqlite3,time
from devpilot_core.policy.authoring_budget import require,sha


def load_limited_single(root,workspace,policy,*,artifact_key=None):
    from .authoring_role_binding import scope_decision,ARTIFACT_SCOPE
    scope=ARTIFACT_SCOPE.get()
    artifact_key=artifact_key or (scope['artifact_key'] if scope and scope['artifact_key']['workspace_id']==workspace else None)
    decision=scope_decision(policy,workspace,artifact_key,root=root)
    if not decision.get('single_scope_adjudication_ref'):return None
    ref=Path(decision['single_scope_adjudication_ref'])
    require(not ref.is_absolute() and '..' not in ref.parts and ref.parts[0] in ('docs','.devpilot'),'E_SINGLE_AUTHORITY_PATH')
    proof=Path(root)/ref
    for component in (proof,*proof.parents):
        if component==Path(root).parent:break
        require(not component.is_symlink() and not getattr(component,'is_junction',lambda:False)(),'E_SINGLE_AUTHORITY_PATH')
    raw=proof.read_bytes();digest=sha(raw)
    require(digest==decision.get('single_scope_adjudication_sha256'),'E_SINGLE_AUTHORITY_DRIFT')
    value=json.loads(raw)
    require(value.get('status')=='ACCEPTED_LIMITED_SCOPE' and value.get('workspace_id')==workspace and value.get('dual_deferred_explicitly') is True and value.get('calibration_accepted') is False,'E_SINGLE_AUTHORITY_SCOPE')
    from .authoring_continuation_scope import proof_valid
    require(type(value.get('expires_at')) is int and (time.time()<value['expires_at'] or proof_valid(digest,value.get('artifact_key'),value['expires_at'])),'E_SINGLE_AUTHORITY_EXPIRED')
    if artifact_key is not None:
        require(value.get('schema')=='IE-ARTIFACT-SINGLE-SCOPE/1' and value.get('artifact_key')==artifact_key,'E_SINGLE_ARTIFACT_SCOPE')
        require(value.get('artifact_binding')==decision.get('artifact_binding') and value.get('source_set_sha256')==decision.get('source_set_sha256') and value.get('cycle_revision')==decision.get('cycle_revision'),'E_SINGLE_CONTEXT_SCOPE')
        require(all(k in value for k in ('model_roles','source_ids','max_cycle_cost_usd','max_initial_candidates','max_refinements','max_external_dispatches')),'E_SINGLE_AUTHORITY_INCOMPLETE')
    return {'sha256':digest,'proof':value}


def enforce_limited_scope(root,act,ctx,auth,effective):
    """Bind the full v8 grant to exact document, sources, roles, cost and act."""
    grant=effective.get('limited_authority')
    if not grant or 'model_roles' not in grant['proof']:return None
    proof=grant['proof']
    if act.get('artifact_key') is not None:
        require(proof.get('schema')=='IE-ARTIFACT-SINGLE-SCOPE/1' and proof.get('artifact_key')==act['artifact_key'],'E_SINGLE_ARTIFACT_SCOPE')
        require(proof.get('artifact_binding')==act.get('artifact_binding_sha256') and proof.get('source_set_sha256')==auth.source_set_sha256 and proof.get('cycle_revision')==act.get('cycle_revision'),'E_SINGLE_CONTEXT_SCOPE')
    if 'role_binding_fingerprints' in proof:
        require(proof['role_binding_fingerprints']==act.get('role_binding_fingerprints'),'E_SINGLE_ROLE_BINDING_DRIFT')
    from devpilot_core.application.authoring_engine_e import quality
    from .authoring_e import MODELS
    task,_,_=quality.context_parts(ctx)
    require(auth.workspace==proof['workspace_id']==act['workspace_id'],'E_SINGLE_WORKSPACE_DENIED')
    require(act['mode']=='SINGLE_PILOT_UNCALIBRATED' and task['key']['semantic_type']==proof['artifact_type'],'E_SINGLE_ARTIFACT_OR_MODE_DENIED')
    require(act['strategy']==proof.get('strategy','A0'),'E_SINGLE_STRATEGY_DENIED')
    require(act['expires_at']<=proof['expires_at'],'E_SINGLE_CONSENT_EXPIRY_EXCEEDS_SCOPE')
    require(set(act['sources'])==set(proof['source_ids']),'E_SINGLE_SOURCE_SCOPE_DENIED')
    require(proof['max_initial_candidates']==1 and type(proof['max_refinements']) is int and 0<=int(act['refinement'])<=proof['max_refinements']<=1,'E_SINGLE_CANDIDATE_LIMIT')
    for role,route in auth.role_providers:
        require(proof['model_roles'].get(role)==MODELS[route][0],'E_SINGLE_MODEL_ROLE_DENIED')
    maximum=int(Decimal(str(proof['max_cycle_cost_usd']))*1000000)
    # Successor cap is aggregate per workspace; the grant bounds this cycle.
    # Both preflight_routes and DurableAuthoringBudget.reserve enforce the
    # sum of per-role reserves against maximum before any dispatch. Legacy
    # acts keep their original strict cap-to-grant relation.
    require(0<act['cap_micro_usd'] and maximum>0 and (act.get('artifact_key') is not None or act['cap_micro_usd']<=maximum),'E_SINGLE_COST_CAP_EXCEEDED')
    require(2<=len(auth.role_providers)<=proof['max_external_dispatches']<=4,'E_SINGLE_DISPATCH_LIMIT')
    require(act.get('limited_authority_sha256')==grant['sha256'],'E_SINGLE_AUTHORITY_RECONFIRM_REQUIRED')
    result={'sha256':grant['sha256'],'max_micro_usd':maximum,'max_dispatches':proof['max_external_dispatches']}
    from .authoring_token_scope import block_capacity,BLOCK_CAPACITY_CONTRACT,BLOCK_REQUEST_MAX
    if block_capacity(root,act.get('artifact_key')):
        require(proof.get('capacity_contract')==BLOCK_CAPACITY_CONTRACT and proof.get('request_cost_ceiling_micro_usd')==BLOCK_REQUEST_MAX and 0<maximum<=2_000_000,'E_BLOCK_CAPACITY_RECONFIRM_REQUIRED')
        result['conditional_phase_caps']=bool(act.get('phase_reservation_contract'))
        from .authoring_capacity_profile import extended,profile,profile_hash,ACCOUNTING
        if any(extended(p) for _,p in auth.role_providers):
            require(all(extended(p) for _,p in auth.role_providers) and proof.get('technical_capacity_sha256')==profile_hash(profile(root,act['artifact_key'])) and act.get('phase_reservation_contract'),'E_CAPACITY_PROFILE_RECONFIRM_REQUIRED')
            result['technical_accounting']=ACCOUNTING
    return result


def limited_scope_consumed(root,workspace,digest,*,artifact_key=None):
    """Read only; never initializes/migrates a real ledger during inspection."""
    path=Path(root)/'outputs/authoring_e'/workspace/'budget.sqlite'
    if not path.is_file():return False
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='limited_authority_cycles'").fetchone()
        if not exists:return False
        return db.execute('SELECT 1 FROM limited_authority_cycles WHERE authority=? AND workspace=?',(digest,workspace)).fetchone() is not None
