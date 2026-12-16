"""I04 proposal companion preparation on the existing governed multi-file writer.
Not activated in staging. A future admitted I04 operation must pass exact catalog
source checks, the ordinary policy/RBAC and a separate proposal-publication approval.
No technology choice or ADR decision approval is inferred.
"""
from pathlib import Path
import re
from .pre_code_adr_bundle_service import ArchitectureAdrBundleService, ADR_ROOT
from .architecture_block_contract import proposal_companion_plan
from .pre_code_authority import validate_catalog_frozen_source, stage_path
from devpilot_core.validation.authoring_identity import _physical_d_path, strict_json, sha, require

SOURCES = ('architecture','technology-options','adr-index')

class I04ProposalBundleService(ArchitectureAdrBundleService):
    def _eligible(self,state):
        return all((state.get('stages') or {}).get(s,{}).get('status')=='FROZEN' for s in SOURCES)

    def _receipt_path(self,workspace_id):
        require(workspace_id=='i42-validacion','I04_ADR_WORKSPACE_SCOPE')
        return self.root/'outputs/pre_code_wizard/ie_i04'/workspace_id/'proposal_bundle_execution.json'

    def _expected_from_frozen(self,*,workspace_root,workspace_id,arch,state=None):
        command='guided pre-code I04 proposal bundle'
        try:
            from .pre_code_catalog import PreCodeCatalog
            from .pre_code_blocks import load
            require(workspace_id=='i42-validacion' and state and state.get('workspace_id')==workspace_id and self._eligible(state),'I04_ADR_FROZEN_REQUIRED')
            # The caller must present the exact persisted state. No client-supplied approvals.
            state_path=self.root/'outputs/pre_code_wizard/gsdlc_05_e'/workspace_id/'state.json'
            _physical_d_path(state_path); persisted=strict_json(state_path.read_bytes())
            require(all(persisted['stages'][s]==state['stages'][s] for s in SOURCES),'I04_ADR_WIZARD_DRIFT')
            c=PreCodeCatalog(self.root);cat=c.effective(c.for_state(persisted),workspace_id);by={r['stage_id']:r for r in cat['stages']}
            spec=load(self.root,block='I04');require(spec is not None,'I04_ADR_CONTRACT_MISSING')
            blobs={}; pins={}; approvals={}
            for sid in SOURCES:
                stage=by[sid];row=state['stages'][sid]
                require(stage['tranche']=='I04' and row.get('authoring_binding')==c.binding(stage,workspace_id),'I04_ADR_BINDING_DRIFT')
                require(not row.get('upstream_revalidation_required') and row.get('review_id') and row.get('execution_id') and re.fullmatch(r'APPROVAL-[A-Z0-9]+',str(row.get('approval_id') or '')),'I04_ADR_RECEIPT_MISSING')
                require((row.get('derivation') or {}).get('schema')=='IE-E-TRANSFER/1','I04_ADR_PROFESSIONAL_LINEAGE_REQUIRED')
                p=Path(workspace_root)/stage_path(state,sid,stage['relative_path']);_physical_d_path(p)
                require(p.resolve().is_relative_to(Path(workspace_root).resolve()),'I04_ADR_SOURCE_SCOPE')
                raw=p.read_bytes();require(sha(raw)==row.get('approved_sha256'),'I04_ADR_SOURCE_DRIFT')
                validate_catalog_frozen_source(self.root,workspace_id,stage['semantic_type'],Path(workspace_root),catalogs=c)
                blobs[sid]=raw;pins[sid]=sha(raw);approvals[sid]=row['approval_id']
            parent=Path(workspace_root)/ADR_ROOT;_physical_d_path(parent);require(parent.is_dir(),'I04_ADR_PARENT_REQUIRED')
            plan=proposal_companion_plan(blobs['adr-index'],architecture_sha256=pins['architecture'],technology_sha256=pins['technology-options'],index_approval_id=approvals['adr-index'])
            rows=[]
            for row in plan['changes']:
                p=Path(workspace_root)/row['relative_path']
                require(p.parent==parent,'I04_ADR_PATH_SCOPE')
                if p.exists() or p.is_symlink():_physical_d_path(p)
                content=row['content']+f"- Aprobaciones documentales upstream: `{approvals['architecture']}`, `{approvals['technology-options']}` (no aprueban decisiones).\n"
                rows.append({**row,'content':content,'proposed_sha256':sha(content.encode())})
            return {'workspace_id':workspace_id,'architecture_sha256':pins['architecture'],'architecture_approval_id':approvals['architecture'],'adrs':rows,'decision_approved':False}
        except (ValueError,OSError,KeyError,TypeError,UnicodeError) as exc:
            return self._block(command,'I04_ADR_SOURCE_BINDING_BLOCK',str(exc)[:180])

    def prepare(self,*,workspace_root,workspace_id,state,actor,actor_role):
        if workspace_id!='i42-validacion':return self._block('I04 proposal prepare','I04_ADR_WORKSPACE_SCOPE','Workspace no autorizado.')
        return super().prepare(workspace_root=workspace_root,workspace_id=workspace_id,state=state,actor=actor,actor_role=actor_role)
