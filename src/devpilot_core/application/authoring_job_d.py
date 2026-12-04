"""Internal D-only execution seam. Job record is the authority for intent
and RAW checkpoint. No new store, provider transport or approval."""
from __future__ import annotations
import secrets
from devpilot_core.application.governed_jobs import GovernedJobFramework, GovernedJobConflict
from devpilot_core.application.pre_code_wizard_service import PreCodeWizardApplicationService
from devpilot_core.application.authoring_engine_d import _bound_receipt
from devpilot_core.policy.authoring_budget import sha


def execute_claimed_d(framework: GovernedJobFramework, job, ctx, router, ledger, policy, request, slots, *, author_ref, expires_at, authorize_dispatch=None):
    """Trusted server-only worker; after durable intent no automatic retry."""
    if job['phase'] != 'QUEUED':
        return job
    jid=job['job_id'];worker=secrets.token_hex(32)
    state,fence=framework.claim_authoring_d(jid,expected_revision=job['revision'],worker=worker,lease_seconds=120)
    def before_dispatch(snapshot):
        nonlocal state
        if authorize_dispatch is not None: authorize_dispatch()
        reservation={k:snapshot[k] for k in ('reservation_id','policy_sha256','expires_at')}
        reservation['attempts']=[{k:a[k] for k in ('attempt_id','role','request_sha256','route_sha256','token_cap','cap_usd')} for a in snapshot['attempts']]
        state=framework.intent_authoring_d(jid,expected_revision=state['revision'],worker=worker,fence=fence,reservation=reservation)
    try:
        round_=PreCodeWizardApplicationService.begin_authoring_round_d(ctx,router,ledger,policy,request,slots,key=jid,expires_at=expires_at,author_ref=author_ref,enabled=True,before_dispatch=before_dispatch)
        candidate=round_.candidate;receipt=round_.receipt
        if receipt['status']=='MOCK_COMPLETED_NOT_QUALITY':
            _bound_receipt(request,receipt,ledger,round_.reservation_id)
            if candidate is None or candidate.physical_sha256!=sha(receipt['raw_bytes']):raise GovernedJobConflict('D candidate mismatch.')
        ledger.cancel(round_.reservation_id)
        evidence={'route_binding':receipt.get('route_binding'),'candidate_envelope':None if candidate is None else candidate.envelope.to_dict(),'source_set_sha256':request.source_set_sha256,'common_context_sha256':request.common_context_sha256,'settlement':ledger.snapshot(round_.reservation_id)}
        # Cancellation is not equivalent to aborting a sent request. Persist
        # available bytes even if the owner requested cancellation meanwhile.
        latest=framework.store.load(jid)
        return framework.checkpoint_authoring_d(jid,expected_revision=latest['coordination']['revision'],worker=worker,fence=fence,receipt=receipt,candidate_id=None if candidate is None else candidate.envelope.candidate_id,evidence=evidence)
    except Exception:
        raise GovernedJobConflict('D execution not confirmed; inspect/recover existing job.') from None
