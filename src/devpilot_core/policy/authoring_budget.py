"""D-only joint reservation. Single server-process ledger, no real billing authority."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from decimal import Decimal, InvalidOperation
from threading import RLock
from time import time
from uuid import uuid4
import hashlib
import json
import re
from devpilot_core.modeling.budget import BUDGET_SCOPES, TokenBudgetPolicy

ROLES = frozenset({'AUTHOR','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY','REFINER','ADJUDICATOR'})
MANDATORY = frozenset({'AUTHOR','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY'})
class AuthoringDenied(ValueError): pass

def require(ok, code):
    if not ok: raise AuthoringDenied(code)

def sha(data): return hashlib.sha256(data).hexdigest()
def canonical(data): return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(',',':'), allow_nan=False).encode('utf-8')
def digest(data): return sha(canonical(data))
def hash_valid(value): return isinstance(value,str) and re.fullmatch('[0-9a-f]{64}',value) is not None
def amount(value):
    require(isinstance(value,(str,Decimal,int)) and not isinstance(value,bool),'UNKNOWN_OR_INVALID_MONEY')
    try: d=Decimal(value)
    except (InvalidOperation,ValueError): raise AuthoringDenied('UNKNOWN_OR_INVALID_MONEY') from None
    require(d.is_finite() and d>=0 and d<=Decimal('1000000') and d.as_tuple().exponent>=-12,'UNKNOWN_OR_INVALID_MONEY')
    return d

@dataclass(frozen=True)
class AttemptPlan:
    attempt_id: str
    role: str
    request_sha256: str
    input_tokens: int
    output_tokens: int
    cap_usd: str
    price_ref: str
    route_sha256: str
    def validate(self):
        require(isinstance(self.attempt_id,str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',self.attempt_id) and self.role in ROLES and hash_valid(self.request_sha256) and hash_valid(self.route_sha256),'INVALID_ATTEMPT')
        require(all(type(x) is int and 0<x<=16_000_000 for x in (self.input_tokens,self.output_tokens)),'INVALID_TOKEN_LIMIT')
        require(isinstance(self.price_ref,str) and self.price_ref=='D-FIXTURE-PRICE-v1','PRICE_UNKNOWN')
        amount(self.cap_usd)
    @property
    def tokens(self): return self.input_tokens+self.output_tokens


@dataclass(frozen=True)
class DeferredSlotD:
    attempt_id: str
    role: str
    workspace_id: str
    principal_ref: str
    artifact_id: str
    profile_version: str
    source_set_sha256: str
    root_request_sha256: str
    root_role: str
    input_tokens: int
    output_tokens: int
    cap_usd: str = '0'
    def validate(self):
        require(self.root_role in {'AUTHOR','REFINER'} and self.role in ROLES-{'AUTHOR',self.root_role} and all(isinstance(x,str) and x for x in (self.workspace_id,self.principal_ref,self.artifact_id,self.profile_version)) and hash_valid(self.source_set_sha256) and hash_valid(self.root_request_sha256),'INVALID_DEFERRED_SLOT')
        self.placeholder().validate()
    @property
    def sha256(self):return digest(asdict(self))
    def placeholder(self):
        return AttemptPlan(self.attempt_id,self.role,self.sha256,self.input_tokens,self.output_tokens,self.cap_usd,'D-FIXTURE-PRICE-v1',self.sha256)

@dataclass(frozen=True)
class AttemptPermit:
    permit_id: str
    reservation_id: str
    attempt_id: str
    role: str
    workspace_id: str
    principal_ref: str
    request_sha256: str
    route_sha256: str
    policy_sha256: str
    expires_at: int

class JointAuthoringBudget:
    """One shared D ledger per workspace fixture. Atomic under its lock; no L/E or restart credit.

    Reservations hold worst-case cap until known simulated settlement. UNKNOWN remains held;
    cancellation/expiry release only unstarted attempts. No caller-controlled retry.
    """
    def __init__(self, policy:TokenBudgetPolicy, *, workspace_id:str, clock=time):
        require(type(policy) is TokenBudgetPolicy and policy.currency=='USD' and policy.hard_stop and not policy.agent_may_expand and isinstance(workspace_id,str) and bool(workspace_id),'INVALID_POLICY')
        self.workspace_id=workspace_id; self._clock=clock; self._lock=RLock(); self._reservations={}; self._keys={}; self._attempt_ids=set(); self._permits={}; self._kill=False
        self.policy_sha256=digest(policy.to_dict()); self._limits={k:(v.max_tokens,amount(str(v.max_cost_usd))) for k,v in policy.scopes.items() if v.max_cost_usd is not None}; require(set(self._limits)==set(BUDGET_SCOPES),'UNKNOWN_POLICY_CAP')
    def kill(self):
        with self._lock: self._kill=True
    def _expire(self):
        for r in self._reservations.values():
            if self._clock()>=r['expires']:
                for a in r['attempts'].values():
                    if a['state']=='RESERVED': a['state']='EXPIRED'
                    elif a['state']=='INTENT': a['state']='UNCERTAIN'
    def _totals(self):
        tokens=0; money=Decimal(0)
        for r in self._reservations.values():
            for a in r['attempts'].values():
                if a['state'] in ('CANCELLED','EXPIRED'):continue
                tokens+=a['actual_tokens'] if a['state']=='SETTLED' else a['plan'].tokens
                money+=a['actual_usd'] if a['state']=='SETTLED' else amount(a['plan'].cap_usd)
        return tokens,money
    def reserve(self, *, key, principal_ref, attempts, expires_at):
        return self._reserve(key=key,principal_ref=principal_ref,attempts=attempts,expires_at=expires_at,deferred={},root_role="AUTHOR")
    def reserve_pipeline_d(self, *, key, principal_ref, root_attempt, deferred_slots, expires_at, q2_mode="DUAL"):
        """Reserve caps before RAW exists, without granting a generic permission.

        Each slot is a *server-internal D-only* template. Only an exact binding
        may subsequently acquire a permit. No changes to caps or role set.
        """
        from .authoring_eco import plan_d
        q2_plan=plan_d(q2_mode)
        slots=tuple(deferred_slots)
        require(type(root_attempt) is AttemptPlan and root_attempt.role in {'AUTHOR','REFINER'} and
                all(type(x) is DeferredSlotD for x in slots),'INVALID_PIPELINE_PLAN')
        for slot in slots: slot.validate()
        require(all(slot.workspace_id==self.workspace_id and slot.principal_ref==principal_ref and
                    slot.root_request_sha256==root_attempt.request_sha256 and slot.root_role==root_attempt.role and
                    slot.role not in {'AUTHOR',root_attempt.role} for slot in slots),'PIPELINE_SCOPE_MISMATCH')
        require(len({x.attempt_id for x in slots})==len(slots),'ROLE_SET_INVALID')
        require(set(q2_plan.roles)<={x.role for x in slots} and {x.role for x in slots if x.role.startswith('EVALUATOR_')}==set(q2_plan.roles),'ROLE_SET_INVALID')
        return self._reserve(key=key,principal_ref=principal_ref,attempts=(root_attempt,*[x.placeholder() for x in slots]),expires_at=expires_at,deferred={x.attempt_id:x for x in slots},root_role=root_attempt.role,q2_mode=q2_mode)
    def bind_pipeline_slot_d(self,rid,slot,request,binding,router,policy,*,parent_receipt):
        """Bind exactly once after author completion; still subject to permit.

        The coordinator, not a remote client, supplies the server-owned slot,
        actual request and original parent receipt. D only; no live grant.
        """
        from devpilot_core.modeling.authoring_d import AuthoringRequestD, select_d, attempt_plan
        require(type(slot) is DeferredSlotD and type(request) is AuthoringRequestD,'PIPELINE_SCOPE_MISMATCH')
        slot.validate(); request.validate()
        require(binding==select_d(router,request,policy) and binding.policy_sha256==self.policy_sha256,'STALE_ROUTE_OR_POLICY')
        require((request.attempt_id,request.role,request.workspace_id,request.principal_ref,request.artifact_id,request.profile_version,request.source_set_sha256,request.max_input_tokens,request.max_output_tokens)==(slot.attempt_id,slot.role,slot.workspace_id,slot.principal_ref,slot.artifact_id,slot.profile_version,slot.source_set_sha256,slot.input_tokens,slot.output_tokens),'PIPELINE_SCOPE_MISMATCH')
        require(type(parent_receipt) is dict and parent_receipt.get('status')=='MOCK_COMPLETED_NOT_QUALITY' and parent_receipt.get('role')==slot.root_role and parent_receipt.get('request_sha256')==slot.root_request_sha256 and parent_receipt.get('reservation_id')==rid and type(parent_receipt.get('raw_bytes')) is bytes and sha(parent_receipt['raw_bytes'])==parent_receipt.get('response_sha256'),'PARENT_RAW_NOT_COMPLETE')
        # A concrete, already constructed request must commit to its parent.
        # The application coordinator must independently validate packet bytes.
        require(request.condition_sha256==digest({'template_sha256':slot.sha256,'parent_raw_sha256':parent_receipt['response_sha256']}),'PARENT_RAW_BINDING_MISMATCH')
        plan=attempt_plan(request,binding,cap_usd=slot.cap_usd)
        with self._lock:
            self._expire();r=self._reservations.get(rid);require(not self._kill and r is not None and r['principal']==slot.principal_ref,'PERMIT_DENIED')
            a=r['attempts'].get(slot.attempt_id);require(a is not None and a['state']=='RESERVED' and a.get('deferred')==slot,'DEFERRED_SLOT_DENIED')
            author=r['attempts'].get(parent_receipt['attempt_id']);require(author is not None and author['plan'].role==slot.root_role and author['plan'].request_sha256==slot.root_request_sha256 and author['state']=='SETTLED' and author.get('complete_raw_sha256')==parent_receipt['response_sha256'],'PARENT_RAW_NOT_COMPLETE')
            require(a['plan']==slot.placeholder(),'DEFERRED_SLOT_ALREADY_BOUND')
            a['plan']=plan;a['deferred']=None;a['template_sha256']=slot.sha256;a['parent_raw_sha256']=parent_receipt['response_sha256']
            return plan
    def _reserve(self, *, key, principal_ref, attempts, expires_at,deferred,root_role,q2_mode='DUAL'):
        from .authoring_eco import plan_d
        q2_plan=plan_d(q2_mode)
        mandatory=set(q2_plan.roles)|{root_role}
        require(isinstance(key,str) and bool(key) and isinstance(principal_ref,str) and bool(principal_ref) and type(expires_at) is int,'INVALID_RESERVATION')
        attempts=tuple(attempts); require(len(mandatory)<=len(attempts)<=5 and all(type(a) is AttemptPlan for a in attempts),'INVALID_PLAN')
        for a in attempts:a.validate()
        require(mandatory<=set(a.role for a in attempts) and len({a.role for a in attempts})==len(attempts) and len({a.attempt_id for a in attempts})==len(attempts),'ROLE_SET_INVALID')
        signature=digest({'principal':principal_ref,'attempts':[asdict(a) for a in attempts],'expires':expires_at,'policy':self.policy_sha256,'workspace':self.workspace_id,'root_role':root_role,'q2_mode':q2_mode,'deferred':{k:asdict(v) for k,v in sorted(deferred.items())}})
        with self._lock:
            self._expire();require(not self._kill and self._clock()<expires_at,'KILLED_OR_EXPIRED')
            if key in self._keys:
                sig,rid=self._keys[key];require(sig==signature,'IDEMPOTENCY_CONFLICT');return rid
            require(not self._attempt_ids.intersection(a.attempt_id for a in attempts),'ATTEMPT_REUSE')
            tokens,money=self._totals();new_tokens=sum(a.tokens for a in attempts);new_money=sum((amount(a.cap_usd) for a in attempts),Decimal(0))
            # Conservative D fixture: all non-request scopes share the same cumulative counter.
            for k,(t,c) in self._limits.items():
                if k=='request':require(all(a.tokens<=t and amount(a.cap_usd)<=c for a in attempts),'REQUEST_CAP_EXCEEDED')
                else:require(tokens+new_tokens<=t and money+new_money<=c,'JOINT_CAP_EXCEEDED:'+k)
            rid=uuid4().hex;self._keys[key]=(signature,rid);self._attempt_ids.update(a.attempt_id for a in attempts)
            self._reservations[rid]={'expires':expires_at,'principal':principal_ref,'q2_mode':q2_mode,'attempts':{a.attempt_id:{'plan':a,'state':'RESERVED','deferred':deferred.get(a.attempt_id)} for a in attempts}}
            return rid
    def permit(self,rid,attempt_id,*,principal_ref,allowed_roles):
        with self._lock:
            self._expire();r=self._reservations.get(rid);require(not self._kill and r is not None and r['principal']==principal_ref,'PERMIT_DENIED'); a=r['attempts'].get(attempt_id)
            require(a is not None and a['state']=='RESERVED' and a.get('deferred') is None and a['plan'].role in allowed_roles,'PERMIT_DENIED')
            p=a['plan'];permit=AttemptPermit(uuid4().hex,rid,attempt_id,p.role,self.workspace_id,principal_ref,p.request_sha256,p.route_sha256,self.policy_sha256,r['expires']); self._permits[permit.permit_id]=permit;return permit
    def revoke(self,permit):
        with self._lock:
            require(type(permit) is AttemptPermit and self._permits.get(permit.permit_id)==permit,'PERMIT_DENIED')
            del self._permits[permit.permit_id]
    def begin(self,permit,*,principal_ref,role,workspace_id,request_sha256,route_sha256):
        with self._lock:
            self._expire();require(type(permit) is AttemptPermit and self._permits.get(permit.permit_id)==permit and not self._kill,'PERMIT_DENIED')
            require((principal_ref,role,workspace_id,request_sha256,route_sha256)==(permit.principal_ref,permit.role,permit.workspace_id,permit.request_sha256,permit.route_sha256) and self._clock()<permit.expires_at,'PERMIT_BINDING_MISMATCH')
            a=self._reservations[permit.reservation_id]['attempts'][permit.attempt_id];require(a['state']=='RESERVED','ATTEMPT_NOT_RETRYABLE');a['state']='INTENT';return a['plan']
    def _record_complete_raw_d(self,permit,raw_sha256):
        """Internal adapter boundary, before settlement; not a permission."""
        with self._lock:
            require(type(permit) is AttemptPermit and hash_valid(raw_sha256) and self._permits.get(permit.permit_id)==permit,'CAPTURE_BINDING_INVALID')
            a=self._reservations[permit.reservation_id]['attempts'][permit.attempt_id]
            require(a['state']=='INTENT' and a.get('complete_raw_sha256') is None,'CAPTURE_BINDING_INVALID')
            a['complete_raw_sha256']=raw_sha256
    def settle(self,rid,attempt_id,*,tokens,usd):
        with self._lock:
            self._expire();a=self._reservations[rid]['attempts'][attempt_id];require(a['state']=='INTENT','SETTLEMENT_STATE_INVALID')
            try: cost=amount(usd);require(type(tokens) is int and 0<=tokens<=a['plan'].tokens and cost<=amount(a['plan'].cap_usd),'USAGE_UNKNOWN_OR_EXCEEDED')
            except AuthoringDenied:a['state']='UNCERTAIN';return 'UNCERTAIN'
            a.update(state='SETTLED',actual_tokens=tokens,actual_usd=cost);return 'SETTLED'
    def uncertain(self,rid,attempt_id):
        with self._lock:
            a=self._reservations[rid]['attempts'][attempt_id];require(a['state'] in ('INTENT','UNCERTAIN'),'UNCERTAIN_STATE_INVALID');a['state']='UNCERTAIN'
    def reconcile(self,rid,attempt_id,*,tokens,usd,evidence_sha256):
        # Server-side simulated adjudication only. Never assert real invoice/usage.
        with self._lock:
            a=self._reservations[rid]['attempts'][attempt_id];require(a['state']=='UNCERTAIN' and hash_valid(evidence_sha256),'RECONCILIATION_DENIED');cost=amount(usd);require(type(tokens) is int and 0<=tokens<=a['plan'].tokens and cost<=amount(a['plan'].cap_usd),'USAGE_UNKNOWN_OR_EXCEEDED');a.update(state='SETTLED',actual_tokens=tokens,actual_usd=cost,reconciliation_sha256=evidence_sha256)
    def cancel(self,rid):
        with self._lock:
            self._expire()
            for a in self._reservations[rid]['attempts'].values():
                if a['state']=='RESERVED':a['state']='CANCELLED'
                elif a['state']=='INTENT':a['state']='UNCERTAIN'
    def snapshot(self,rid):
        with self._lock:
            self._expire();tokens,money=self._totals();r=self._reservations[rid]
            return {'reservation_id':rid,'policy_sha256':self.policy_sha256,'currency':'USD','states':{k:v['state'] for k,v in r['attempts'].items()},'held_or_settled_tokens':tokens,'held_or_settled_usd':str(money),'remaining_usd':{k:str(c-money) for k,(_,c) in self._limits.items() if k!='request'},'expires_at':r['expires'],'attempts':[{'attempt_id':a['plan'].attempt_id,'role':a['plan'].role,'request_sha256':a['plan'].request_sha256,'route_sha256':a['plan'].route_sha256,'price_ref':a['plan'].price_ref,'cap_usd':str(amount(a['plan'].cap_usd)),'token_cap':a['plan'].tokens,'state':a['state'],'binding_pending':a.get('deferred') is not None,'template_sha256':a.get('template_sha256'),'parent_raw_sha256':a.get('parent_raw_sha256'),'complete_raw_sha256':a.get('complete_raw_sha256'),'settled_simulated_tokens':a.get('actual_tokens'),'settled_simulated_usd':None if 'actual_usd' not in a else str(a['actual_usd']),'reconciliation_sha256':a.get('reconciliation_sha256')} for a in r['attempts'].values()],'usage_scope':'D_PROCESS_FIXTURE_ONLY','q2_mode':r['q2_mode']}


def durable_authoring_budget_e(path, *, workspace_id, cap_micro_usd):
    """Durable E implementation of this module's reservation boundary."""
    from .authoring_budget_e import DurableAuthoringBudget
    return DurableAuthoringBudget(path,workspace=workspace_id,cap=cap_micro_usd)
