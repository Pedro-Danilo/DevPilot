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
        require(isinstance(key,str) and bool(key) and isinstance(principal_ref,str) and bool(principal_ref) and type(expires_at) is int,'INVALID_RESERVATION')
        attempts=tuple(attempts); require(3<=len(attempts)<=5 and all(type(a) is AttemptPlan for a in attempts),'INVALID_PLAN')
        for a in attempts:a.validate()
        require(MANDATORY<=set(a.role for a in attempts) and len({a.role for a in attempts})==len(attempts) and len({a.attempt_id for a in attempts})==len(attempts),'ROLE_SET_INVALID')
        signature=digest({'principal':principal_ref,'attempts':[asdict(a) for a in attempts],'expires':expires_at,'policy':self.policy_sha256,'workspace':self.workspace_id})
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
            self._reservations[rid]={'expires':expires_at,'principal':principal_ref,'attempts':{a.attempt_id:{'plan':a,'state':'RESERVED'} for a in attempts}}
            return rid
    def permit(self,rid,attempt_id,*,principal_ref,allowed_roles):
        with self._lock:
            self._expire();r=self._reservations.get(rid);require(not self._kill and r is not None and r['principal']==principal_ref,'PERMIT_DENIED'); a=r['attempts'].get(attempt_id)
            require(a is not None and a['state']=='RESERVED' and a['plan'].role in allowed_roles,'PERMIT_DENIED')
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
            return {'reservation_id':rid,'policy_sha256':self.policy_sha256,'currency':'USD','states':{k:v['state'] for k,v in r['attempts'].items()},'held_or_settled_tokens':tokens,'held_or_settled_usd':str(money),'remaining_usd':{k:str(c-money) for k,(_,c) in self._limits.items() if k!='request'},'expires_at':r['expires'],'attempts':[{'attempt_id':a['plan'].attempt_id,'role':a['plan'].role,'request_sha256':a['plan'].request_sha256,'route_sha256':a['plan'].route_sha256,'price_ref':a['plan'].price_ref,'cap_usd':str(amount(a['plan'].cap_usd)),'token_cap':a['plan'].tokens,'state':a['state'],'settled_simulated_tokens':a.get('actual_tokens'),'settled_simulated_usd':None if 'actual_usd' not in a else str(a['actual_usd']),'reconciliation_sha256':a.get('reconciliation_sha256')} for a in r['attempts'].values()],'usage_scope':'D_PROCESS_FIXTURE_ONLY'}
