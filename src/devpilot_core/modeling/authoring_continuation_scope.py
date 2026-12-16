"""Request-local successor consent for a reviewed, already-paid cycle.
Never changes the historical act, proof, role fingerprints or cycle identity.
Only the authenticated coordinator enters this scope after exact plan confirmation.
"""
from contextvars import ContextVar
from contextlib import contextmanager
from pathlib import Path
import time
from devpilot_core.policy.authoring_budget import require
_WINDOW=ContextVar('reviewed_phase_continuation',default=None)

def active(root=None,binding=None):
    w=_WINDOW.get()
    if not w or time.time()>=w['expires_at']:return None
    if root is not None and str(Path(root).resolve())!=w['root']:return None
    if binding is not None and binding!=w['binding']:return None
    return w

@contextmanager
def window(root,act,binding,plan,*,preview):
    require(plan['binding']==binding and plan['cycle'] and act['mode']=='SINGLE_PILOT_UNCALIBRATED' and act['refinement'] and plan['max_cycle_units']<=340000 and plan['max_cycle_micro_usd']<=2000000,'E_CONTINUATION_SCOPE')
    w={'root':str(Path(root).resolve()),'key':act['artifact_key'],'binding':binding,'proof':act['limited_authority_sha256'],'old_expiry':act['expires_at'],'expires_at':int(time.time())+3600,'max_cycle_units':plan['max_cycle_units'],'preview':preview,'refiner_request':plan['refiner_request_sha256'],'reeval_request':plan['reeval_request_sha256']}
    token=_WINDOW.set(w)
    try:yield w
    finally:_WINDOW.reset(token)

def proof_valid(proof,key,expiry):
    w=active();return bool(w and proof==w['proof'] and key==w['key'] and expiry==w['old_expiry'])

def scope_valid(decision):
    return proof_valid(decision.get('single_scope_adjudication_sha256'),decision.get('artifact_key'),decision.get('expires_at'))

def effective_expiry(root,act,binding):
    w=active(root,binding)
    if w and act.get('artifact_key')==w['key'] and act.get('limited_authority_sha256')==w['proof'] and act.get('expires_at')==w['old_expiry']:return w['expires_at']
    return act['expires_at']

def valid_consent(root,act,auth,original):
    w=active(root,auth.binding_sha256)
    return bool(w and auth.enabled and auth.expires_at==effective_expiry(root,act,auth.binding_sha256)==w['expires_at'] and proof_valid(w['proof'],original['artifact_key'],original['expires_at']) and act['consent']['confirmed'] is True and act['consent']['expires_at']==act['expires_at'])

def limit(root,base,workspace_limit):
    w=active(root);return min(max(base,w['max_cycle_units']),workspace_limit) if w else base

def check_dispatch(root,auth,request):
    w=active(root,auth.binding_sha256)
    if w:
        from .authoring_e import request_fingerprint
        require(not w['preview'] and request.role in ('REFINER','REEVAL_PRIMARY'),'E_CONTINUATION_NO_INITIAL_DISPATCH')
        require(request_fingerprint(request,auth)==w['refiner_request' if request.role=='REFINER' else 'reeval_request'],'E_CONTINUATION_REQUEST_DRIFT')
