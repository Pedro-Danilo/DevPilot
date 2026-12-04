from __future__ import annotations

import base64
import time
from contextlib import contextmanager
import hashlib
import json
import os
import re
import stat
import secrets
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .governed_job_capability_registry import GovernedJobCapabilityContract, GovernedJobCapabilityRegistry


JOB_SCHEMA_ID = 'SCHEMA-DEVPL-UI-GOVERNED-JOB-V2'
JOB_SCHEMA_VERSION = '2.0'
TERMINAL_STATUSES = {'cancelled', 'rolled-back', 'expired'}
COMPLETION_STATUSES = {'pass', 'pass-with-gaps', 'block', 'error'}
ALLOWED_STATUSES = {
    'planned', 'pending-approval', 'approved', 'queued', 'running', 'pass',
    'pass-with-gaps', 'block', 'error', 'cancel-requested', 'cancelled',
    'rollback-running', 'rolled-back', 'expired',
}
TRANSITIONS = {
    'planned': {'pending-approval', 'approved', 'queued', 'block', 'error', 'expired'},
    'pending-approval': {'approved', 'block', 'error', 'expired'},
    'approved': {'queued', 'block', 'error', 'expired'},
    'queued': {'running', 'cancel-requested', 'block', 'error', 'expired'},
    'running': {'pass', 'pass-with-gaps', 'block', 'error', 'cancel-requested', 'rollback-running'},
    'pass': {'rollback-running'},
    'pass-with-gaps': {'rollback-running'},
    'block': {'rollback-running'},
    'error': {'rollback-running'},
    'cancel-requested': {'cancelled', 'error'},
    'rollback-running': {'rolled-back', 'error'},
    'cancelled': set(),
    'rolled-back': set(),
    'expired': set(),
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _canonical_hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _secret_hash(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


class GovernedJobError(RuntimeError):
    pass


class GovernedJobConflict(GovernedJobError):
    pass


class GovernedJobPolicyBlock(GovernedJobError):
    pass


@dataclass(frozen=True)
class GovernedJobHandle:
    record: dict[str, Any]
    cancel_token: str | None
    idempotent_replay: bool = False


@contextmanager
def governed_file_lock(path: Path, *, timeout_seconds: float = 3.0):
    """Kernel-released lock; never delete a live lock by wall-clock age.

    NTFS/local POSIX only. Trusted local writers must use this authority.
    The persistent lock inode is not a lease and must never be unlinked.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    for part in (path, *path.parents):
        try: st = part.lstat()
        except FileNotFoundError: continue
        if stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400:
            raise GovernedJobPolicyBlock('Unsafe governed job lock path.')
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    acquired = False
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise GovernedJobPolicyBlock('Unsafe governed job lock file.')
        deadline = time.monotonic() + max(0.1, timeout_seconds)
        while True:
            try:
                if os.name == 'nt':
                    import msvcrt
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise GovernedJobConflict('Governed job writer is busy.') from None
                time.sleep(0.025)
        yield
    finally:
        try:
            if acquired:
                if os.name == 'nt':
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


COORDINATED_D = 'AUTHORING_D_V1'


class GovernedJobStore:
    """Atomic local JSON store for UOC-007 job state.

    UOC-007 intentionally supports one local process as the authoritative writer.
    Multi-process locking, orphan reconciliation and streaming logs are deferred to
    UOC-008; the file format and atomic replace behavior are designed for that
    evolution.
    """

    def __init__(self, root: Path, runtime_root: Path | str = 'outputs/runtime/governed_jobs') -> None:
        self.root = Path(root).resolve()
        runtime = Path(runtime_root)
        self.runtime_root = runtime if runtime.is_absolute() else self.root / runtime
        self.jobs_root = self.runtime_root / 'jobs'
        self.idempotency_path = self.runtime_root / 'idempotency_index.json'

    def _ensure(self) -> None:
        self.jobs_root.mkdir(parents=True, exist_ok=True)

    def _atomic_write_json(self, path: Path, payload: dict[str, Any]) -> None:
        self._ensure()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=str(path.parent))
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as handle:
                json.dump(payload, handle, indent=2, ensure_ascii=False, sort_keys=True)
                handle.write('\n')
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
            if os.name != "nt":
                dir_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                try: os.fsync(dir_fd)
                finally: os.close(dir_fd)
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)

    def _job_path(self, job_id: str) -> Path:
        # Same canonical identifier as the v2 schema and UOC-008 log store.
        # Never allow caller-controlled path components, including Windows ADS.
        if not isinstance(job_id, str) or not re.fullmatch(r'job_[a-f0-9]{32}', job_id):
            raise KeyError('Invalid governed job id.')
        path = self.jobs_root / f'{job_id}.json'
        # Reject existing symlinks/junctions, including ancestors. This does
        # not replace OS ACLs or protect against a concurrent filesystem writer.
        for part in (path, *path.parents):
            try:
                st = part.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(st.st_mode) or (getattr(st, 'st_file_attributes', 0) & 0x400):
                raise GovernedJobPolicyBlock('Unsafe governed job path.')
        return path

    def writer(self):
        return governed_file_lock(self.runtime_root / '.job-records-v2.lock')

    def save(self, record: dict[str, Any]) -> None:
        path = self._job_path(record['job_id'])
        with self.writer():
            if 'coordination' in record or (path.exists() and 'coordination' in self.load(record['job_id'])):
                raise GovernedJobPolicyBlock('Coordinated authoring requires its fenced writer.')
            self._atomic_write_json(path, record)

    def _save_coordinated(self, record):
        # Internal only: caller owns writer lock and has checked revision/fence.
        if record['coordination']['contract'] != COORDINATED_D:
            raise GovernedJobPolicyBlock('Invalid coordinated contract.')
        self._atomic_write_json(self._job_path(record['job_id']), record)

    def coordinated_public(self, record):
        """Never expose private checkpoint bytes, request or worker credential."""
        c = record['coordination']
        checkpoint = c.get('checkpoint')
        if checkpoint is not None:
            if _canonical_hash(checkpoint) != c.get('checkpoint_sha256'):
                raise GovernedJobConflict('Checkpoint integrity mismatch.')
            try: raw = base64.b64decode(checkpoint['raw_b64'], validate=True) if checkpoint['raw_b64'] is not None else None
            except (ValueError, TypeError): raise GovernedJobConflict('Checkpoint encoding mismatch.') from None
            if (None if raw is None else hashlib.sha256(raw).hexdigest()) != checkpoint['raw_sha256']:
                raise GovernedJobConflict('Checkpoint RAW integrity mismatch.')
        return {'job_id':record['job_id'], 'workspace_id':record['workspace_id'], 'status':record['status'],
                'revision':c['revision'], 'phase':c['phase'], 'correlation_id':record['correlation_id'],
                'raw_sha256':None if checkpoint is None else checkpoint['raw_sha256'],
                'capture_status':None if checkpoint is None else checkpoint['capture_status'],
                'allowed_actions':['inspect','cancel'] if record['status'] in ('queued','running') else ['inspect'],
                'retry_allowed':False, 'professional_verified':False, 'source_write_allowed':False}


    def load(self, job_id: str) -> dict[str, Any]:
        path = self._job_path(job_id)
        if not path.is_file():
            raise KeyError('Unknown governed job.')
        record = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(record, dict) or record.get('job_id') != job_id:
            raise GovernedJobConflict('Persisted governed job identity mismatch.')
        return record

    def list(self) -> list[dict[str, Any]]:
        if not self.jobs_root.exists():
            return []
        return [self.load(path.stem) for path in sorted(self.jobs_root.glob('job_*.json'))]

    def _idempotency_index(self) -> dict[str, str]:
        if not self.idempotency_path.exists():
            return {}
        payload = json.loads(self.idempotency_path.read_text(encoding='utf-8'))
        return {str(k): str(v) for k, v in payload.get('keys', {}).items()}

    def lookup_idempotency(self, idempotency_key_hash: str) -> str | None:
        existing = self._idempotency_index().get(idempotency_key_hash)
        if existing is not None: return existing
        matches = [r['job_id'] for r in self.list() if r.get('idempotency_key_hash') == idempotency_key_hash]
        if len(matches) > 1: raise GovernedJobConflict('Duplicate persisted idempotency identity.')
        return matches[0] if matches else None

    def bind_idempotency(self, idempotency_key_hash: str, job_id: str) -> None:
        index = self._idempotency_index()
        current = index.get(idempotency_key_hash)
        if current and current != job_id:
            raise GovernedJobConflict('Idempotency key is already bound to another job.')
        index[idempotency_key_hash] = job_id
        self._atomic_write_json(
            self.idempotency_path,
            {'schema_id': 'devpilot.uoc007.governed_job_idempotency_index.v1', 'keys': dict(sorted(index.items()))},
        )


class GovernedJobFramework:
    """Typed, no-shell governed job lifecycle for UOC-007.

    The framework creates and persists job state but does not discover commands,
    construct shell text or bypass policy/approval. Runtime execution requires an
    explicitly bound typed adapter in the capability registry and an executor
    callable supplied by trusted application code.
    """

    def __init__(
        self,
        root: Path,
        *,
        registry: GovernedJobCapabilityRegistry | None = None,
        store: GovernedJobStore | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self.registry = registry or GovernedJobCapabilityRegistry(self.root)
        self.store = store or GovernedJobStore(self.root)

    def plan(
        self,
        *,
        capability_id: str,
        workspace_id: str,
        parameters: dict[str, Any] | None,
        idempotency_key: str,
        dry_run: bool = True,
        correlation_id: str | None = None,
        timeout_seconds: int | None = None,
        retry_limit: int | None = None,
        approval_binding_id: str | None = None,
        artifact_refs: list[str] | None = None,
        evidence_refs: list[str] | None = None,
    ) -> GovernedJobHandle:
        contract = self.registry.require(capability_id)
        if contract.risk_class == 'forbidden' or not contract.planning_enabled:
            raise GovernedJobPolicyBlock(f'Capability is not eligible for governed-job planning: {capability_id}')
        if not idempotency_key or len(idempotency_key) > 256:
            raise ValueError('idempotency_key must contain 1..256 characters')
        if not workspace_id or len(workspace_id) > 256:
            raise ValueError('workspace_id must contain 1..256 characters')
        parameters = dict(parameters or {})
        effective_timeout = int(timeout_seconds or contract.budgets['timeout_seconds'])
        effective_retry = int(retry_limit if retry_limit is not None else contract.budgets['retry_limit'])
        if effective_timeout < 1 or effective_timeout > int(contract.budgets['timeout_seconds']):
            raise GovernedJobPolicyBlock('Requested timeout exceeds the registered capability budget.')
        if effective_retry < 0 or effective_retry > int(contract.budgets['retry_limit']):
            raise GovernedJobPolicyBlock('Requested retry limit exceeds the registered capability budget.')
        if contract.controls.get('dry_run_required') and not dry_run and not approval_binding_id:
            raise GovernedJobPolicyBlock('Non-dry-run planning requires an approval binding for this capability.')
        if contract.risk_class == 'sensitive' and not dry_run and not approval_binding_id:
            raise GovernedJobPolicyBlock('Sensitive capability requires approval for non-dry-run planning.')

        request_fingerprint = _canonical_hash({
            'capability_id': capability_id,
            'workspace_id': workspace_id,
            'parameters': parameters,
            'dry_run': bool(dry_run),
        })
        idempotency_key_hash = _secret_hash(idempotency_key)
        existing_id = self.store.lookup_idempotency(idempotency_key_hash)
        if existing_id:
            existing = self.store.load(existing_id)
            if existing.get('request_fingerprint') != request_fingerprint:
                raise GovernedJobConflict('Idempotency key was reused with a different governed-job request.')
            return GovernedJobHandle(record=existing, cancel_token=None, idempotent_replay=True)

        now = _utc_now()
        job_id = f'job_{uuid.uuid4().hex}'
        correlation = correlation_id or f'corr_{uuid.uuid4().hex}'
        if not str(correlation).startswith('corr_'):
            raise ValueError('correlation_id must start with corr_')
        cancel_token = f'ct_{secrets.token_urlsafe(32)}' if contract.supports_cancel else None
        status = 'pending-approval' if contract.requires_approval and not approval_binding_id else 'planned'
        if contract.requires_approval and approval_binding_id:
            status = 'approved'
        record = {
            'schema_version': JOB_SCHEMA_VERSION,
            'schema_id': JOB_SCHEMA_ID,
            'job_id': job_id,
            'capability_id': capability_id,
            'workspace_id': workspace_id,
            'status': status,
            'risk_class': contract.risk_class,
            'dry_run': bool(dry_run),
            'timeout_seconds': effective_timeout,
            'retry_limit': effective_retry,
            'retry_count': 0,
            'heartbeat_interval_seconds': int(contract.budgets['heartbeat_interval_seconds']),
            'heartbeat_sequence': 0,
            'created_at': now,
            'updated_at': now,
            'last_heartbeat_at': None,
            'approval_binding_id': approval_binding_id,
            'supports_cancel': contract.supports_cancel,
            'supports_rollback': contract.supports_rollback,
            'cancel_token_hash': _secret_hash(cancel_token) if cancel_token else None,
            'idempotency_key_hash': idempotency_key_hash,
            'correlation_id': correlation,
            'request_fingerprint': request_fingerprint,
            'parameter_keys': sorted(str(key) for key in parameters.keys()),
            'artifact_refs': sorted(set(artifact_refs or [])),
            'evidence_refs': sorted(set(evidence_refs or [])),
            'runtime_adapter_id': contract.runtime.get('adapter_id'),
            'errors': [],
            'result_summary': {},
        }
        self.store.save(record)
        self.store.bind_idempotency(idempotency_key_hash, job_id)
        return GovernedJobHandle(record=record, cancel_token=cancel_token)

    def approve(self, job_id: str, *, approval_binding_id: str) -> dict[str, Any]:
        if not approval_binding_id:
            raise ValueError('approval_binding_id is required')
        record = self.store.load(job_id)
        record['approval_binding_id'] = approval_binding_id
        return self._transition_record(record, 'approved')

    def queue(self, job_id: str) -> dict[str, Any]:
        record = self.store.load(job_id)
        contract = self.registry.require(str(record['capability_id']))
        if contract.requires_approval and not record.get('approval_binding_id'):
            raise GovernedJobPolicyBlock('Approval-bound capability cannot be queued without approval.')
        return self._transition_record(record, 'queued')

    def start(self, job_id: str) -> dict[str, Any]:
        record = self.store.load(job_id)
        contract = self.registry.require(str(record['capability_id']))
        if not contract.execution_enabled or not contract.adapter_bound:
            raise GovernedJobPolicyBlock('Runtime adapter is not enabled/bound for this capability.')
        return self._transition_record(record, 'running', heartbeat=True)

    def heartbeat(self, job_id: str, *, artifact_refs: list[str] | None = None, evidence_refs: list[str] | None = None) -> dict[str, Any]:
        record = self.store.load(job_id)
        if record['status'] not in {'running', 'cancel-requested', 'rollback-running'}:
            raise GovernedJobConflict(f'Heartbeat is invalid from state {record["status"]}.')
        record['heartbeat_sequence'] = int(record.get('heartbeat_sequence', 0)) + 1
        record['last_heartbeat_at'] = _utc_now()
        record['updated_at'] = record['last_heartbeat_at']
        record['artifact_refs'] = sorted(set(record.get('artifact_refs', []) + list(artifact_refs or [])))
        record['evidence_refs'] = sorted(set(record.get('evidence_refs', []) + list(evidence_refs or [])))
        self.store.save(record)
        return record

    def request_cancel(self, job_id: str, *, cancel_token: str) -> dict[str, Any]:
        record = self.store.load(job_id)
        if not record.get('supports_cancel'):
            raise GovernedJobPolicyBlock('Capability does not support cancellation.')
        expected = record.get('cancel_token_hash')
        if not expected or not secrets.compare_digest(str(expected), _secret_hash(cancel_token)):
            raise GovernedJobPolicyBlock('Cancel token is invalid.')
        return self._transition_record(record, 'cancel-requested')

    def mark_cancelled(self, job_id: str) -> dict[str, Any]:
        return self._transition(job_id, 'cancelled')

    def complete(
        self,
        job_id: str,
        *,
        status: str,
        result_summary: dict[str, Any] | None = None,
        artifact_refs: list[str] | None = None,
        evidence_refs: list[str] | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        if status not in COMPLETION_STATUSES:
            raise ValueError(f'Unsupported completion status: {status}')
        record = self.store.load(job_id)
        record['result_summary'] = dict(result_summary or {})
        record['artifact_refs'] = sorted(set(record.get('artifact_refs', []) + list(artifact_refs or [])))
        record['evidence_refs'] = sorted(set(record.get('evidence_refs', []) + list(evidence_refs or [])))
        if error:
            record.setdefault('errors', []).append(str(error))
        return self._transition_record(record, status)

    def begin_rollback(self, job_id: str) -> dict[str, Any]:
        record = self.store.load(job_id)
        if not record.get('supports_rollback'):
            raise GovernedJobPolicyBlock('Capability does not support rollback.')
        return self._transition_record(record, 'rollback-running', heartbeat=True)

    def mark_rolled_back(self, job_id: str, *, evidence_refs: list[str] | None = None) -> dict[str, Any]:
        record = self.store.load(job_id)
        record['evidence_refs'] = sorted(set(record.get('evidence_refs', []) + list(evidence_refs or [])))
        return self._transition_record(record, 'rolled-back')

    def expire(self, job_id: str) -> dict[str, Any]:
        return self._transition(job_id, 'expired')

    def execute_with(
        self,
        job_id: str,
        *,
        parameters: dict[str, Any],
        executor: Callable[[dict[str, Any]], Any],
    ) -> dict[str, Any]:
        """Execute through a trusted typed callable; arbitrary shell text is never accepted."""
        record = self.store.load(job_id)
        contract = self.registry.require(str(record['capability_id']))
        if not contract.execution_enabled or not contract.adapter_bound:
            raise GovernedJobPolicyBlock('Capability has no enabled typed runtime adapter.')
        fingerprint = _canonical_hash({
            'capability_id': record['capability_id'],
            'workspace_id': record['workspace_id'],
            'parameters': dict(parameters),
            'dry_run': bool(record['dry_run']),
        })
        if not secrets.compare_digest(str(record['request_fingerprint']), fingerprint):
            raise GovernedJobConflict('Execution parameters do not match the immutable planned request.')
        if record['status'] == 'planned':
            record = self.queue(job_id)
        record = self.start(job_id)
        try:
            result = executor(dict(parameters))
        except Exception as exc:  # noqa: BLE001 - converted to governed error state
            return self.complete(job_id, status='error', error=f'{type(exc).__name__}: {exc}')
        if hasattr(result, 'to_dict'):
            payload = result.to_dict()
        elif isinstance(result, dict):
            payload = dict(result)
        else:
            payload = {'value': result}
        ok = bool(payload.get('ok', True))
        exit_code = int(payload.get('exit_code', 0 if ok else 1))
        status = 'pass' if ok and exit_code == 0 else ('block' if exit_code == 2 else 'error' if exit_code == 3 else 'block')
        return self.complete(job_id, status=status, result_summary=payload)

    def _transition(self, job_id: str, target: str) -> dict[str, Any]:
        return self._transition_record(self.store.load(job_id), target)

    def _transition_record(self, record: dict[str, Any], target: str, *, heartbeat: bool = False) -> dict[str, Any]:
        if 'coordination' in record:
            raise GovernedJobPolicyBlock('Coordinated authoring requires its fenced writer.')
        current = str(record['status'])
        if target not in ALLOWED_STATUSES:
            raise ValueError(f'Unknown governed job state: {target}')
        if target == current:
            return record
        if target not in TRANSITIONS.get(current, set()):
            raise GovernedJobConflict(f'Invalid governed job transition: {current} -> {target}')
        record['status'] = target
        now = _utc_now()
        record['updated_at'] = now
        if heartbeat:
            record['heartbeat_sequence'] = int(record.get('heartbeat_sequence', 0)) + 1
            record['last_heartbeat_at'] = now
        self.store.save(record)
        return record

    def plan_authoring_d(self, *, workspace_id, actor_id, act_sha256, request_sha256, idempotency_key, enabled=False):
        """Internal D-only job; canonical job file is also the idempotency index.

        No reservation or runtime authority from the caller's payload. The caller
        must be the authenticated application boundary with a checked act.
        The existing generic registry remains registry-only for cli.model.generate.
        """
        if enabled is not True or not all(isinstance(x,str) and 0<len(x)<=256 for x in (workspace_id,actor_id,idempotency_key)) or not all(isinstance(x,str) and re.fullmatch(r'[a-f0-9]{64}',x) for x in (act_sha256,request_sha256)):
            raise GovernedJobPolicyBlock('D authorization required.')
        contract=self.registry.require('cli.model.generate')
        if not contract.planning_enabled or contract.risk_class=='forbidden': raise GovernedJobPolicyBlock('D planning denied.')
        idem=_canonical_hash({'namespace':COORDINATED_D,'workspace':workspace_id,'actor':actor_id,'key':idempotency_key})
        fingerprint=_canonical_hash({'workspace':workspace_id,'actor':actor_id,'act':act_sha256,'request':request_sha256})
        with self.store.writer():
            existing=self.store.lookup_idempotency(idem)
            if existing:
                record=self.store.load(existing)
                if record.get('request_fingerprint')!=fingerprint or record.get('coordination',{}).get('contract')!=COORDINATED_D: raise GovernedJobConflict('D idempotency conflict.')
                return self.store.coordinated_public(record)
            # Bound single vertical: one in-flight/terminal-uncertain attempt per
            # workspace+act. No fresh key can reset a held/uncertain reservation.
            for old in self.store.list():
                c=old.get('coordination',{})
                if old.get('workspace_id')==workspace_id and c.get('act_sha256')==act_sha256:
                    raise GovernedJobConflict('D act already consumed by another job.')
            now=_utc_now(); jid='job_'+uuid.uuid4().hex
            record={'schema_version':JOB_SCHEMA_VERSION,'schema_id':JOB_SCHEMA_ID,'job_id':jid,'capability_id':'cli.model.generate','workspace_id':workspace_id,'status':'queued','risk_class':'read-only','dry_run':True,'timeout_seconds':int(contract.budgets['timeout_seconds']),'retry_limit':0,'retry_count':0,'heartbeat_interval_seconds':int(contract.budgets['heartbeat_interval_seconds']),'heartbeat_sequence':0,'created_at':now,'updated_at':now,'last_heartbeat_at':None,'approval_binding_id':None,'supports_cancel':True,'supports_rollback':False,'cancel_token_hash':None,'idempotency_key_hash':idem,'correlation_id':'corr_'+uuid.uuid4().hex,'request_fingerprint':fingerprint,'parameter_keys':[],'artifact_refs':[],'evidence_refs':[],'runtime_adapter_id':'authoring.d.fenced.v1','errors':[],'result_summary':{},'coordination':{'contract':COORDINATED_D,'revision':0,'fence':0,'phase':'QUEUED','actor_sha256':_secret_hash(actor_id),'act_sha256':act_sha256,'request_sha256':request_sha256,'worker_sha256':None,'lease_until':None,'reservation':None,'checkpoint':None,'checkpoint_sha256':None}}
            self.store._save_coordinated(record)
            return self.store.coordinated_public(record)

    def _d_record(self, job_id, *, expected_revision, worker=None, fence=None):
        record=self.store.load(job_id); c=record.get('coordination',{})
        if c.get('contract')!=COORDINATED_D or type(expected_revision) is not int or c.get('revision')!=expected_revision: raise GovernedJobConflict('D revision mismatch.')
        if worker is not None and (c['worker_sha256']!=_secret_hash(worker) or type(fence) is not int or c['fence']!=fence or c['lease_until'] is None or time.time()>=c['lease_until']): raise GovernedJobConflict('D stale worker.')
        return record,c

    def _d_commit(self, record):
        record['coordination']['revision']+=1; record['updated_at']=_utc_now()
        self.store._save_coordinated(record)
        return self.store.coordinated_public(record)

    def claim_authoring_d(self, job_id, *, expected_revision, worker, lease_seconds=30):
        if not isinstance(worker,str) or len(worker)<32 or type(lease_seconds) is not int or not 1<=lease_seconds<=900: raise GovernedJobPolicyBlock('D lease invalid.')
        with self.store.writer():
            r,c=self._d_record(job_id,expected_revision=expected_revision)
            if r['status']!='queued' or c['phase']!='QUEUED': raise GovernedJobConflict('D claim denied.')
            c.update(fence=c['fence']+1,worker_sha256=_secret_hash(worker),lease_until=time.time()+lease_seconds,phase='CLAIMED');r['status']='running';r['last_heartbeat_at']=_utc_now()
            out=self._d_commit(r);return out,c['fence']

    def heartbeat_authoring_d(self, job_id, *, expected_revision, worker, fence, lease_seconds=30):
        if type(lease_seconds) is not int or not 1<=lease_seconds<=900: raise GovernedJobPolicyBlock('D lease invalid.')
        with self.store.writer():
            r,c=self._d_record(job_id,expected_revision=expected_revision,worker=worker,fence=fence)
            if r['status'] not in ('running','cancel-requested'): raise GovernedJobConflict('D heartbeat denied.')
            c['lease_until']=time.time()+lease_seconds;r['last_heartbeat_at']=_utc_now();r['heartbeat_sequence']+=1
            return self._d_commit(r)

    def intent_authoring_d(self, job_id, *, expected_revision, worker, fence, reservation):
        """Persist reservation and attempt binding BEFORE the adapter can run."""
        from devpilot_core.policy.authoring_budget import ROLES
        with self.store.writer():
            r,c=self._d_record(job_id,expected_revision=expected_revision,worker=worker,fence=fence)
            if r['status']!='running' or c['phase']!='CLAIMED': raise GovernedJobConflict('D intent denied.')
            if not isinstance(reservation,dict) or set(reservation)!={'reservation_id','policy_sha256','attempts','expires_at'} or not re.fullmatch(r'[a-f0-9]{32}',str(reservation['reservation_id'])) or not re.fullmatch(r'[a-f0-9]{64}',str(reservation['policy_sha256'])) or type(reservation['expires_at']) is not int or reservation['expires_at']<=time.time(): raise GovernedJobPolicyBlock('D reservation invalid.')
            attempts=reservation['attempts']
            if not isinstance(attempts,list) or len(attempts)!=3 or any(not isinstance(x,dict) or set(x)!={'attempt_id','role','request_sha256','route_sha256','token_cap','cap_usd'} or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',str(x['attempt_id'])) or not all(re.fullmatch(r'[a-f0-9]{64}',str(x[k])) for k in ('request_sha256','route_sha256')) or type(x['token_cap']) is not int or not 0<x['token_cap']<=16000000 or x['cap_usd'] not in ('0','0.0') for x in attempts) or {x['role'] for x in attempts}!={'AUTHOR','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY'} or len({x['attempt_id'] for x in attempts})!=3: raise GovernedJobPolicyBlock('D attempts invalid.')
            if next(x for x in attempts if x['role']=='AUTHOR')['request_sha256']!=c['request_sha256']: raise GovernedJobPolicyBlock('D request mismatch.')
            c['reservation']=reservation;c['phase']='ATTEMPT_INTENT';c['reservation_sha256']=_canonical_hash(reservation)
            return self._d_commit(r)

    def checkpoint_authoring_d(self, job_id, *, expected_revision, worker, fence, receipt, candidate_id=None, evidence=None):
        """One atomic job record contains private RAW+receipt and state.

        Only a trusted adapter result is passed here. No external callbacks or
        client JSON; recovery never repeats an attempt after durable intent.
        """
        with self.store.writer():
            r,c=self._d_record(job_id,expected_revision=expected_revision,worker=worker,fence=fence)
            if r['status'] not in ('running','cancel-requested') or c['phase']!='ATTEMPT_INTENT' or _canonical_hash(c['reservation'])!=c['reservation_sha256']: raise GovernedJobConflict('D checkpoint denied.')
            a=next(x for x in c['reservation']['attempts'] if x['role']=='AUTHOR'); raw=receipt.get('raw_bytes'); raw_hash=None if raw is None else hashlib.sha256(raw).hexdigest() if type(raw) is bytes else 'invalid'
            if (raw is not None and (type(raw) is not bytes or len(raw)>16_000_000)) or receipt.get('request_sha256')!=a['request_sha256'] or receipt.get('route_sha256')!=a['route_sha256'] or receipt.get('attempt_id')!=a['attempt_id'] or receipt.get('reservation_id')!=c['reservation']['reservation_id'] or receipt.get('response_sha256')!=raw_hash or receipt.get('transport')!='NO_HTTP' or receipt.get('retry_allowed') is not False or receipt.get('usage_real')!='UNKNOWN' or receipt.get('role')!='AUTHOR': raise GovernedJobPolicyBlock('D receipt mismatch.')
            capture=receipt.get('capture_status'); complete=receipt.get('status')=='MOCK_COMPLETED_NOT_QUALITY' and capture=='CAPTURED_COMPLETE' and raw is not None and receipt.get('finish_reason')=='MOCK_COMPLETE' and receipt.get('capture_trusted_adapter') is True
            if not complete and (receipt.get('status')!='RESULT_UNCERTAIN' or capture!=('NO_BYTES_RECEIVED' if raw is None else 'CAPTURED_INCOMPLETE')): raise GovernedJobPolicyBlock('D capture mismatch.')
            if complete and (not isinstance(candidate_id,str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}',candidate_id)): raise GovernedJobPolicyBlock('D candidate identity missing.')
            cp={k:receipt.get(k) for k in ('attempt_id','request_sha256','route_sha256','reservation_id','payload_sha256','finish_reason','capture_status','status','usage_real','transport')};cp.update(raw_b64=None if raw is None else base64.b64encode(raw).decode('ascii'),raw_sha256=raw_hash,candidate_id=candidate_id if complete else None)
            if evidence is not None:
                from devpilot_core.policy.authoring_budget import digest
                from devpilot_core.generation.contracts import ArtifactCandidateEnvelope
                try:
                    b=evidence['route_binding'];settle=evidence['settlement'];rows=settle['attempts'];author=next(x for x in rows if x['role']=='AUTHOR')
                    if digest(b)!=a['route_sha256'] or settle['reservation_id']!=c['reservation']['reservation_id'] or settle['policy_sha256']!=c['reservation']['policy_sha256'] or author['request_sha256']!=a['request_sha256'] or author['route_sha256']!=a['route_sha256']:raise ValueError()
                    if complete:
                        env=ArtifactCandidateEnvelope.from_dict(evidence['candidate_envelope'])
                        if env.candidate_id!=candidate_id or env.payload.encode('utf8')!=raw or not env.content_integrity_ok() or env.canonical_input_sha256!=a['request_sha256'] or env.origin.model_id!=b['model_id'] or author['state']!='SETTLED' or author['complete_raw_sha256']!=raw_hash or author['settled_simulated_usd'] not in ('0','0.0'):raise ValueError()
                    cp['evidence']=evidence
                except (ValueError,TypeError,AttributeError,KeyError,StopIteration):raise GovernedJobPolicyBlock('D private evidence mismatch.') from None
            c.update(checkpoint=cp,checkpoint_sha256=_canonical_hash(cp),phase='RAW_CAPTURED' if complete else 'RESULT_UNCERTAIN',lease_until=None,worker_sha256=None)
            r['status']='pass-with-gaps' if complete and r['status']!='cancel-requested' else 'error'
            r['result_summary']={'raw_sha256':raw_hash,'capture_status':capture,'professional_verified':False,'retry_allowed':False}
            return self._d_commit(r)

    def cancel_authoring_d(self, job_id, *, expected_revision, actor_id):
        with self.store.writer():
            r,c=self._d_record(job_id,expected_revision=expected_revision)
            if c['actor_sha256']!=_secret_hash(actor_id) or r['status'] not in ('queued','running'): raise GovernedJobPolicyBlock('D cancel denied.')
            if r['status']=='queued': r['status']='cancelled';c['phase']='CANCELLED_BEFORE_INTENT'
            else: r['status']='cancel-requested'
            return self._d_commit(r)

    def recover_authoring_d(self, job_id, *, expected_revision):
        with self.store.writer():
            r,c=self._d_record(job_id,expected_revision=expected_revision)
            if r['status'] not in ('running','cancel-requested') or c['lease_until'] is None or time.time()<c['lease_until']: raise GovernedJobConflict('D recovery denied.')
            if c['phase']=='ATTEMPT_INTENT':r['status']='error';c['phase']='RESULT_UNCERTAIN'
            elif r['status']=='cancel-requested':r['status']='cancelled';c['phase']='CANCELLED_BEFORE_INTENT'
            elif c['phase']=='CLAIMED':r['status']='queued';c['phase']='QUEUED'
            else:raise GovernedJobConflict('D recovery state invalid.')
            c.update(worker_sha256=None,lease_until=None,fence=c['fence']+1)
            return self._d_commit(r)
