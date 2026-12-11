"""Bounded read-only inspection of sealed authoring evidence, without ledger credit.

Manifest validity proves byte integrity, not the authority of a new project.
Promotion to a material lifecycle needs a separately governed source rebind.
"""
import base64,io,zipfile,stat,re,json
from pathlib import PurePosixPath
from devpilot_core.policy.authoring_budget import require,sha,digest
from devpilot_core.validation.authoring_identity import strict_json
from devpilot_core.policy import SecretGuard

ALLOWED={'MANIFEST.json','E_RESULT.json','BUDGET.json','OWNER_REVIEW.json','RECONCILIATION.json','REPORT.json','BROWSER_RECEIPT.json','UI_HTTP_TRACE.json','UI_TRACE.json','WIRE_DIAGNOSTIC.json','SOURCE_ACT.json','RAW.txt'}

def inspect_bundle(encoded,*,root,workspace_id,expected_workspace):
    require(workspace_id==expected_workspace,'E_IMPORT_WORKSPACE_DENIED')
    require(type(encoded) is str and len(encoded)<=2_800_000,'E_IMPORT_SIZE')
    try:raw=base64.b64decode(encoded,validate=True)
    except Exception:raise ValueError('E_IMPORT_ENCODING') from None
    require(0<len(raw)<=2_000_000,'E_IMPORT_SIZE')
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos=archive.infolist();require(1<=len(infos)<=32,'E_IMPORT_MEMBERS')
            names=set();total=0
            for info in infos:
                name=info.filename;p=PurePosixPath(name)
                require(name in ALLOWED and not p.is_absolute() and '\\' not in name and ':' not in name and '..' not in p.parts and name.casefold() not in names,'E_IMPORT_PATH_OR_MEMBER')
                names.add(name.casefold());mode=info.external_attr>>16
                require(not stat.S_ISLNK(mode) and (not stat.S_IFMT(mode) or stat.S_ISREG(mode)) and not info.flag_bits&1,'E_IMPORT_LINK_OR_ENCRYPTED')
                total+=info.file_size
                require(info.file_size<=2_000_000 and total<=4_000_000 and info.file_size<=max(1024,info.compress_size*100),'E_IMPORT_RATIO')
            require({'manifest.json','e_result.json','budget.json','owner_review.json'}<=names,'E_IMPORT_MISSING')
            manifest=strict_json(archive.read('MANIFEST.json'))
            require(type(manifest) is dict and set(manifest)=={i.filename for i in infos}-{'MANIFEST.json'},'E_IMPORT_MANIFEST_MEMBERS')
            for name,h in manifest.items():require(type(h) is str and re.fullmatch('[0-9a-f]{64}',h) and sha(archive.read(name))==h,'E_IMPORT_MANIFEST_HASH')
            result=strict_json(archive.read('E_RESULT.json'));r=result['result'];budget=strict_json(archive.read('BUDGET.json'));review=strict_json(archive.read('OWNER_REVIEW.json'))
    except (zipfile.BadZipFile,KeyError,UnicodeError):raise ValueError('E_IMPORT_INVALID') from None
    require(result['result_sha256']==digest(r) and type(r['raw']) is str,'E_IMPORT_RESULT_HASH')
    candidate=r['raw'].encode('utf-8');h=sha(candidate)
    require(SecretGuard(root).scan_text(candidate.decode()).effect.value=='allow','E_IMPORT_CONTENT_BLOCK')
    require(review['binding']==result['binding'] and review['candidate_sha256']==h and review['result_sha256']==digest(r) and review['status']=='REVIEW_OBSERVED_NOT_APPROVED','E_IMPORT_REVIEW_BINDING')
    require(r.get('owner_approved') is False and r.get('source_write_allowed') is False and r.get('mode')=='SINGLE_PILOT_UNCALIBRATED','E_IMPORT_SCOPE')
    attempts=budget['attempts'];require(type(attempts) is list and len({a['role'] for a in attempts})==len(attempts),'E_IMPORT_BUDGET')
    for key,role in [('author_receipt','AUTHOR'),('q2_receipt','EVALUATOR_PRIMARY')]:
        receipt=r[key];a=next((x for x in attempts if x['role']==role),None)
        require(a and a['status']=='SETTLED' and a['cycle']==r['cycle'] and type(a['cost_micro_usd']) is int and a['cost_micro_usd']>=0 and a['cost_micro_usd']==receipt['cost_micro_usd'] and a['receipt_sha256']==digest(receipt) and a['request_sha256']==receipt['request_sha256'],'E_IMPORT_RECEIPT_BINDING')
    cost=sum(a['cost_micro_usd'] for a in attempts if a['status']=='SETTLED')
    require(cost==budget['held_or_settled_micro_usd'] and all(a['status'] in ('SETTLED','RELEASED') for a in attempts),'E_IMPORT_COST')
    receipt={'schema':'IE-E-HISTORICAL-INSPECTION/1','workspace_id':workspace_id,'origin_sha256':sha(raw),'candidate_sha256':h,'candidate_bytes':len(candidate),'result_sha256':digest(r),'cycle':r['cycle'],'binding':result['binding'],'manifest':manifest,'cost_micro_usd':cost,'cost_usd':f'{cost/1_000_000:.6f}','cost_provenance':'HISTORICAL_NOT_LIVE_LEDGER','mode':r['mode'],'status':'READ_ONLY_AUTHORITY_REBIND_REQUIRED','reason':'El manifiesto acredita identidad del expediente. Faltan binding de fuentes auténticas, proyecto B y acto de rebind; no se transfiere autoridad al workspace actual.','owner_approved':False,'new_model_calls':0,'new_cost_micro_usd':0,'source_write':False,'ledger_write':False}
    payload={'receipt':receipt,'raw':r['raw'],'q1':r['q1'],'q2':r['q2'],'owner_review':{'status':review['status']},
        'owner_review_original_ref':{'member':'OWNER_REVIEW.json','sha256':manifest['OWNER_REVIEW.json']},
        'inspection_context':{'workspace_id':workspace_id,'is_origin_authority':False},
        'receipt_sha256':digest(receipt),'export_sha256':digest(receipt),'legacy_export_sha256_scope':'receipt-only; deprecated alias'}
    payload['export_integrity']=export_integrity(payload)
    return payload

def export_integrity(payload):
    from devpilot_core.policy.authoring_budget import canonical
    content={k:v for k,v in payload.items() if k!='export_integrity'}
    return {'schema':'IE-E-EXPORT-INTEGRITY/2','canonicalization':'JSON-SORTED-UTF8-v1',
        'payload_sha256':digest(content),'members':{k:{'sha256':sha(v.encode('utf-8') if k=='raw' else canonical(v)),
        'bytes':len(v.encode('utf-8') if k=='raw' else canonical(v))} for k,v in content.items()}}

def verify_export(payload):
    require(type(payload) is dict and payload.get('export_integrity')==export_integrity(payload),'E_EXPORT_INTEGRITY_DRIFT')
    return True

def rebind_history(service,principal,session,body,*,confirm=False):
    """Human-governed historical transfer; never transfers egress authorization."""
    from . import authoring_workspace_e as workspace,authoring_runtime_e as runtime
    from devpilot_core.workspace.runtime_project_context import workspace_authority_binding
    from devpilot_core.workspace.manager import parse_project_yaml_metadata
    from devpilot_core.policy.authoring_budget import canonical
    from devpilot_core.guided_sdlc.repository import WorkspaceEngineeringStateRepository
    from devpilot_core.validation.authoring_identity import _physical_d_path
    from dataclasses import replace
    from datetime import datetime,timezone
    root,ws,target,rr,_,_=workspace.scope(service,principal,session)
    require(body.get('workspace_id')==ws,'E_IMPORT_WORKSPACE_DENIED')
    inspection=inspect_bundle(body.get('archive_base64'),root=root,workspace_id=ws,expected_workspace=ws)
    try:actraw=base64.b64decode(body.get('source_act_base64',''),validate=True)
    except Exception:raise ValueError('E_IMPORT_ORIGIN_ACT_REQUIRED') from None
    require(0<len(actraw)<=65536 and sha(actraw)==inspection['receipt']['binding'],'E_IMPORT_ORIGIN_ACT_HASH')
    act=strict_json(actraw);require(act.get('schema')=='IE-I41-E-STAGING/1' and act.get('mode')==inspection['receipt']['mode'] and act.get('source_write') is False,'E_IMPORT_ORIGIN_SCOPE')
    require(body.get('origin_workspace_id')==act.get('workspace_id'),'E_IMPORT_DOMAIN_CONFIRMATION')
    require(act.get('authority_pins',{}).get(runtime.PROFILE)==sha(runtime.read(root/runtime.PROFILE)) and act.get('authority_pins',{}).get(runtime.DEPENDENCY)==sha(runtime.read(root/runtime.DEPENDENCY)),'E_IMPORT_PROFILE_REBIND_REQUIRED')
    supplied=body.get('sources');require(type(supplied) is dict and set(supplied)==set(act['sources']),'E_IMPORT_ORIGINAL_SOURCES_REQUIRED')
    for sid,entry in act['sources'].items():
        require(type(supplied[sid]) is str and sha(supplied[sid].encode())==entry['sha256'],'E_IMPORT_SOURCE_DRIFT')
        require(SecretGuard(root).scan_text(supplied[sid]).effect.value=='allow','E_IMPORT_CONTENT_BLOCK')
    need=parse_project_yaml_metadata(target/'.devpilot/project.yaml').get('business_need')
    if not isinstance(need,str) or sha(need.encode())!=act['sources']['business-need']['sha256']:
        # Native bootstrap writes JSON-quoted YAML scalars. The historical
        # bounded metadata reader preserves escapes; decode this exact scalar
        # solely for identity comparison, without changing project/source bytes.
        scalars=[line.split(':',1)[1].strip() for line in (target/'.devpilot/project.yaml').read_text(encoding='utf-8').splitlines() if line.startswith('business_need:')]
        try:need=json.loads(scalars[0]) if len(scalars)==1 else None
        except (ValueError,IndexError):need=None
    require(type(need) is str and sha(need.encode())==act['sources']['business-need']['sha256']==act['business_need_sha256'],'E_IMPORT_FOREIGN_DOMAIN')
    repo=WorkspaceEngineeringStateRepository(root,registry_path=runtime.REG);state=repo.load(ws)
    for row in state.artifacts:
        if row.get('artifact_id') in supplied:
            require(row.get('fingerprint')==act['sources'][row['artifact_id']]['sha256'] and sha(runtime.read(target/row['source_ref']))==row['fingerprint'],'E_IMPORT_SOURCE_DRIFT')
    raw=inspection['raw'];rawhash=sha(raw.encode())
    require(not raw.startswith(('---\n','---\r\n')),'E_IMPORT_FRONTMATTER_REVIEW_REQUIRED')
    date=datetime.fromtimestamp(act['created_at'],timezone.utc).date().isoformat()
    prefix='---\ntitle: "Product Vision"\ndoc_id: "PV-'+rawhash[:20].upper()+'"\nstatus: "draft"\nversion: "1.0.0"\nowner: "'+principal.actor_id+'"\nupdated: "'+date+'"\n---\n'
    content=prefix+raw;draftsha=sha(content.encode())
    plan={'schema':'IE-E-HISTORICAL-REBIND/1','workspace_id':ws,'origin_workspace_id':act['workspace_id'],
        'origin_archive_sha256':inspection['receipt']['origin_sha256'],'origin_act_sha256':sha(actraw),
        'candidate_sha256':rawhash,'result_sha256':inspection['receipt']['result_sha256'],'mode':act['mode'],
        'workspace_binding':workspace_authority_binding(root,target,ws,rr),'state_sequence':state.sequence,
        'source_hashes':{sid:entry['sha256'] for sid,entry in act['sources'].items()},'actor_id':principal.actor_id,
        'historical_cost_micro_usd':inspection['receipt']['cost_micro_usd'],'new_cost_micro_usd':0,
        'draft_sha256':draftsha,'metadata_prefix_sha256':sha(prefix.encode()),'metadata_prefix_bytes':len(prefix.encode()),
        'origin_review':'REVIEW_OBSERVED_NOT_APPROVED','owner_approved':False,'egress_granted':False,'ledger_credit':False}
    planhash=digest(plan);record=root/'outputs/historical_authoring'/ws/(rawhash+'-'+inspection['receipt']['origin_sha256']+'.json')
    if record.is_file():
        saved=strict_json(runtime.read(record,65536))
        require(saved['plan']['candidate_sha256']==rawhash and saved['plan']['draft_sha256']==draftsha and saved['plan']['workspace_binding']==plan['workspace_binding'],'E_IMPORT_PRIOR_DRIFT')
        stage=service.pre_code_wizard._stage_state(service.pre_code_wizard._load_state(ws),'product-vision')
        require(stage.get('content_sha256')==draftsha,'E_IMPORT_PRIOR_DRAFT_DRIFT')
        return {'status':'ALREADY_IMPORTED','receipt':saved,'model_calls':0,'cost_duplicated':False}
    stage=service.pre_code_wizard._stage_state(service.pre_code_wizard._load_state(ws),'product-vision')
    prior_transfer=stage.get('derivation') or {};prior_plan=prior_transfer.get('historical_rebind')
    if prior_plan:
        require(stage.get('content_sha256')==draftsha and prior_plan['origin_archive_sha256']==plan['origin_archive_sha256'] and prior_plan['source_hashes']==plan['source_hashes'] and prior_plan['workspace_binding']==plan['workspace_binding'] and prior_plan['actor_id']==principal.actor_id,'E_IMPORT_PRIOR_DRAFT_DRIFT')
        prior_hash=digest(prior_plan)
        if not confirm:return {'status':'REBIND_RECEIPT_RECOVERY_REQUIRED','plan':prior_plan,'plan_sha256':prior_hash,'draft_preview':content,'model_calls':0}
        require(body.get('confirmed') is True and body.get('expected_plan_sha256')==prior_hash and type(body.get('reason')) is str and len(body['reason'].strip())>=10,'E_IMPORT_REBIND_CONFIRM_REQUIRED')
        receipt={'plan':prior_plan,'plan_sha256':prior_hash,'reason':body['reason'],'transfer':prior_transfer,'status':'DRAFT_IMPORTED_NOT_APPROVED','model_calls':0,'receipt_recovered_without_reimport':True}
        runtime._write_new(record,canonical(receipt));return {'status':'ALREADY_IMPORTED','receipt':receipt,'model_calls':0,'cost_duplicated':False}
    if not confirm:return {'status':'REBIND_REVIEW_REQUIRED','plan':plan,'plan_sha256':planhash,'draft_preview':content,'raw':raw,'model_calls':0}
    require(body.get('confirmed') is True and body.get('expected_plan_sha256')==planhash and type(body.get('reason')) is str and len(body['reason'].strip())>=10,'E_IMPORT_REBIND_CONFIRM_REQUIRED')
    require(SecretGuard(root).scan_text(body['reason']).effect.value=='allow','E_IMPORT_CONTENT_BLOCK')
    pending=record.with_name(record.stem+'-pending-'+planhash+'.json')
    if not pending.exists():runtime._write_new(pending,canonical({'plan':plan,'plan_sha256':planhash,'reason':body['reason'],'state':'OWNER_CONFIRMED_IMPORT_INTENT','egress':False}))
    lifecycle=service.pre_code_wizard;prior=lifecycle._load_state(ws);stage=lifecycle._stage_state(prior,'product-vision')
    require(stage['status']=='MISSING','E_IMPORT_EXISTING_ARTIFACT_NO_REPLACE')
    # Register only the exact original inputs asserted in this explicit rebind.
    # No old auth DB, permit, active E act or live ledger is copied.
    rows=[];fps=[]
    for sid,text in supplied.items():
        if any(r.get('artifact_id')==sid for r in state.artifacts):continue
        rel='docs/00_intake/versions/'+sid+'-'+sha(text.encode())+'.txt';path=target/rel
        path.parent.mkdir(parents=True,exist_ok=True);_physical_d_path(path.parent)
        if path.exists():require(runtime.read(path)==text.encode(),'E_IMPORT_SOURCE_DRIFT')
        else:runtime._write_new(path,text.encode())
        rows.append({'artifact_id':sid,'artifact_type':sid,'lifecycle':'FROZEN','source_ref':rel,'fingerprint':sha(text.encode()),'authority_rank':80,'namespace':'project','evidence_refs':['OWNER_HISTORICAL_REBIND:'+planhash]});fps.append({'source_ref':rel,'sha256':sha(text.encode())})
    if rows:repo.save(replace(state,sequence=state.sequence+1,artifacts=state.artifacts+tuple(rows),source_fingerprints=state.source_fingerprints+tuple(fps)),expected_sequence=state.sequence)
    transfer={'schema':'IE-E-TRANSFER/1','binding':planhash,'result_sha256':plan['result_sha256'],'candidate_sha256':rawhash,
        'draft_sha256':draftsha,'metadata_prefix_sha256':plan['metadata_prefix_sha256'],'metadata_prefix_bytes':len(prefix.encode()),
        'quality_scope':'E_OPERATIONAL_PILOT_WITH_FINDINGS','source_set_sha256':digest(plan['source_hashes']),'owner_approved':False,
        'historical_rebind':plan,'historical_cost_micro_usd':plan['historical_cost_micro_usd'],'cost_provenance':'HISTORICAL_NOT_LIVE_LEDGER'}
    roles=list(service.rbac.canonical_roles(principal))
    result=lifecycle.save_draft(stage_id='product-vision',content=content,mode='IMPORT',actor=principal.actor_id,actor_role=roles[0],session_principal=principal.actor_id,effective_roles=roles,workspace_scopes=list(principal.workspace_scopes),e_import_receipt=transfer)
    require(result.ok,'E_IMPORT_LIFECYCLE_DENIED')
    receipt={'plan':plan,'plan_sha256':planhash,'reason':body['reason'],'transfer':transfer,'status':'DRAFT_IMPORTED_NOT_APPROVED','model_calls':0}
    runtime._write_new(record,canonical(receipt))
    return {'status':'DRAFT_IMPORTED_NOT_APPROVED','receipt':receipt,'model_calls':0,'cost_duplicated':False}
