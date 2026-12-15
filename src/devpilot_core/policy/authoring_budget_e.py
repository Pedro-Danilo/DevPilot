"""Durable implementation of the authoring budget port for E (micro-USD).
No network, credentials or automatic retry. SQLite transactions serialize claims
and reservations, including independent processes. Unknown attempts stay held.
"""
from contextlib import contextmanager,closing
from pathlib import Path
import sqlite3
import os,tempfile,time
from devpilot_core.policy.authoring_budget import require, digest, sha, hash_valid, canonical

class DurableAuthoringBudget:
    def __init__(self, path: Path, *, workspace: str, cap: int, read_only=False):
        require(type(cap) is int and 0 < cap <= 100_000_000 and bool(workspace),'E_BUDGET_INVALID')
        self.path=Path(path); self.workspace=workspace; self.cap=cap;self.read_only=read_only
        if read_only:
            require(self.path.is_file(),'E_LEDGER_NOT_FOUND')
            with self.tx(read_only=True) as c:
                require(c.execute('SELECT cap FROM budget WHERE workspace=?',(workspace,)).fetchone()[0]==cap,'E_BUDGET_POLICY_CHANGED')
            return
        self.path.parent.mkdir(parents=True,exist_ok=True)
        if self.path.is_file():
            with closing(sqlite3.connect(self.path)) as prior:
                if not prior.execute("SELECT 1 FROM sqlite_master WHERE name='job_controls'").fetchone() or not prior.execute("SELECT 1 FROM sqlite_master WHERE name='attempt_fences'").fetchone():
                    suffix='.pre-controls.bak' if not prior.execute("SELECT 1 FROM sqlite_master WHERE name='job_controls'").fetchone() else '.pre-fences.bak'
                    backup=self.path.with_name(self.path.name+suffix)
                    if not backup.exists():
                        fd,name=tempfile.mkstemp(prefix='.ledger-backup-',dir=self.path.parent);os.close(fd)
                        try:
                            with closing(sqlite3.connect(name)) as copy:prior.backup(copy)
                            os.replace(name,backup)
                        finally:
                            if os.path.exists(name):os.unlink(name)
        with self.tx() as c:
            c.execute('CREATE TABLE IF NOT EXISTS budget (workspace TEXT PRIMARY KEY, cap INTEGER NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS cycles (id TEXT PRIMARY KEY, workspace TEXT NOT NULL, binding TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS attempts (cycle TEXT NOT NULL, role TEXT NOT NULL, cap INTEGER NOT NULL, status TEXT NOT NULL, request TEXT, cost INTEGER, raw BLOB, receipt BLOB, PRIMARY KEY(cycle,role))')
            c.execute('CREATE TABLE IF NOT EXISTS job_pins (cycle TEXT PRIMARY KEY, payload BLOB NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS checkpoints (cycle TEXT NOT NULL, stage TEXT NOT NULL, fingerprint TEXT NOT NULL, payload BLOB NOT NULL, PRIMARY KEY(cycle,stage,fingerprint))')
            c.execute('CREATE TABLE IF NOT EXISTS job_controls (cycle TEXT NOT NULL, event_id TEXT NOT NULL, kind TEXT NOT NULL, payload BLOB NOT NULL, PRIMARY KEY(cycle,event_id))')
            c.execute('CREATE TABLE IF NOT EXISTS attempt_fences (cycle TEXT NOT NULL, role TEXT NOT NULL, token INTEGER NOT NULL, lease_expires INTEGER NOT NULL, PRIMARY KEY(cycle,role))')
            c.execute('INSERT OR IGNORE INTO budget VALUES (?,?)',(workspace,cap))
            require(c.execute('SELECT cap FROM budget WHERE workspace=?',(workspace,)).fetchone()[0]==cap,'E_BUDGET_POLICY_CHANGED')
    @contextmanager
    def tx(self,*,read_only=False):
        require(read_only or not self.read_only,'E_READ_ONLY_LEDGER')
        c=sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro' if read_only else self.path,uri=read_only,timeout=30,isolation_level=None)
        c.row_factory=sqlite3.Row
        try:
            if not read_only:c.execute('PRAGMA synchronous=FULL')
            c.execute('BEGIN' if read_only else 'BEGIN IMMEDIATE');yield c;c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()
    def _cycle(self,c,cycle):
        row=c.execute('SELECT * FROM cycles WHERE id=? AND workspace=?',(cycle,self.workspace)).fetchone()
        require(row is not None,'E_CYCLE_UNKNOWN');return row
    def _total(self,c):
        return c.execute("SELECT COALESCE(SUM(CASE WHEN a.status='SETTLED' THEN a.cost WHEN a.status='RELEASED' THEN 0 ELSE a.cap END),0) FROM attempts a JOIN cycles j ON a.cycle=j.id WHERE j.workspace=?",(self.workspace,)).fetchone()[0]
    def has_binding(self,binding):
        require(hash_valid(binding),'E_AUTHORITY_BINDING_DRIFT')
        with self.tx(read_only=True) as c:
            return c.execute('SELECT 1 FROM cycles WHERE workspace=? AND binding=?',(self.workspace,binding)).fetchone() is not None
    def reserve(self, cycle, binding, caps, *, limited_authority=None, phase_caps=None):
        require(hash_valid(cycle) and hash_valid(binding) and type(caps) is dict and 'AUTHOR' in caps and 'EVALUATOR_PRIMARY' in caps and all(type(v) is int and v>0 for v in caps.values()),'E_RESERVATION_INVALID')
        require(set(caps)<= {'AUTHOR','EVALUATOR_PRIMARY','EVALUATOR_SECONDARY','REFINER','REEVAL_PRIMARY','REEVAL_SECONDARY'},'E_ROLE_INVALID')
        if phase_caps is not None:
            require(set(caps)=={'AUTHOR','EVALUATOR_PRIMARY'} and (set(phase_caps)==set(caps)|{'REFINER','REEVAL_PRIMARY'} or set(phase_caps)==set(caps) and limited_authority and limited_authority.get('technical_accounting')=='SETTLED_RECEIPT_USAGE_PLUS_CURRENT_UPPER/1') and all(type(v) is int and v>0 for v in phase_caps.values()) and all(phase_caps[k]==v for k,v in caps.items()),'E_PHASE_PLAN_INVALID')
            require(limited_authority and (sum(caps.values())<=limited_authority['max_micro_usd'] and max(phase_caps.values())<=limited_authority['max_micro_usd'] if limited_authority.get('conditional_phase_caps') else sum(phase_caps.values())<=limited_authority['max_micro_usd']) and len(phase_caps)<=limited_authority['max_dispatches'],'E_PHASE_GRANT_INVALID')
        with self.tx() as c:
            prior=c.execute('SELECT * FROM cycles WHERE id=?',(cycle,)).fetchone()
            if prior is not None:
                require(prior['workspace']==self.workspace and prior['binding']==binding,'E_CYCLE_CONFLICT')
                existing={r['role']:r['cap'] for r in c.execute('SELECT role,cap FROM attempts WHERE cycle=?',(cycle,))}
                phase=self._phase(c,cycle,'PHASE_PLAN')
                if phase_caps is None:require(phase is None and existing==caps,'E_CYCLE_CONFLICT')
                else:require(phase and phase['caps']==phase_caps and phase['binding']==binding and phase['authority']==limited_authority['sha256'] and bool(phase.get('conditional_phase_caps'))==bool(limited_authority.get('conditional_phase_caps')) and phase.get('technical_accounting')==limited_authority.get('technical_accounting') and all(existing.get(k)==v for k,v in caps.items()) and all(k in phase_caps and v<=phase_caps[k] for k,v in existing.items()),'E_PHASE_PLAN_DRIFT')
                return False
            # Overrun/unknown pauses new cycles; never cancels in-flight calls.
            require(not c.execute("SELECT 1 FROM attempts a JOIN cycles j ON a.cycle=j.id WHERE j.workspace=? AND (a.status IN ('INTENT','UNCERTAIN','BOUNDED') OR (a.status='SETTLED' AND a.cost>a.cap)) LIMIT 1",(self.workspace,)).fetchone(),'E_BUDGET_RECONCILIATION_REQUIRED')
            require(self._total(c)+sum(caps.values())<=self.cap,'E_INSUFFICIENT_CYCLE_BUDGET')
            if limited_authority:
                grant=limited_authority
                require(hash_valid(grant['sha256']) and sum(caps.values())<=grant['max_micro_usd'] and len(caps)<=grant['max_dispatches'],'E_SINGLE_RESERVATION_SCOPE')
                c.execute('CREATE TABLE IF NOT EXISTS limited_authority_cycles (authority TEXT NOT NULL, workspace TEXT NOT NULL, cycle TEXT NOT NULL, binding TEXT NOT NULL, PRIMARY KEY(authority,workspace))')
                prior_grant=c.execute('SELECT cycle,binding FROM limited_authority_cycles WHERE authority=? AND workspace=?',(grant['sha256'],self.workspace)).fetchone()
                require(prior_grant is None or (prior_grant['cycle']==cycle and prior_grant['binding']==binding),'E_SINGLE_AUTHORITY_CYCLE_CONSUMED')
                c.execute('INSERT OR IGNORE INTO limited_authority_cycles VALUES (?,?,?,?)',(grant['sha256'],self.workspace,cycle,binding))
            c.execute('INSERT INTO cycles VALUES (?,?,?)',(cycle,self.workspace,binding))
            c.executemany("INSERT INTO attempts(cycle,role,cap,status) VALUES (?,?,?,'RESERVED')",[(cycle,r,v) for r,v in caps.items()])
            if phase_caps is not None:self._phase_write(c,cycle,{'kind':'PHASE_PLAN','binding':binding,'authority':limited_authority['sha256'],'caps':phase_caps,'max_micro_usd':limited_authority['max_micro_usd'],'max_dispatches':limited_authority['max_dispatches'],**({'conditional_phase_caps':True} if limited_authority.get('conditional_phase_caps') else {}),**({'technical_accounting':limited_authority['technical_accounting']} if limited_authority.get('technical_accounting') else {})})
            return True

    def _phase(self,c,cycle,kind):
        from devpilot_core.validation.authoring_identity import strict_json
        rows=c.execute('SELECT payload FROM job_controls WHERE cycle=? AND kind=?',(cycle,kind)).fetchall()
        require(len(rows)<=1,'E_PHASE_EVENT_DUPLICATE')
        return strict_json(rows[0]['payload']) if rows else None

    def _phase_write(self,c,cycle,event):
        previous=self._phase(c,cycle,event['kind'])
        require(previous is None or previous==event,'E_PHASE_EVENT_DRIFT')
        if previous is None:c.execute('INSERT INTO job_controls VALUES (?,?,?,?)',(cycle,digest(event),event['kind'],canonical(event)))

    def phase_state(self,cycle):
        with self.tx(read_only=True) as c:
            self._cycle(c,cycle)
            return {k:self._phase(c,cycle,k) for k in ('PHASE_PLAN','PHASE_CONTINUE','PHASE_REQUEST_AUTHOR','PHASE_REQUEST_EVALUATOR_PRIMARY','PHASE_REQUEST_REFINER','PHASE_REQUEST_REEVAL_PRIMARY')}

    def confirm_refinement(self,cycle,*,binding,raw_sha256,adjudication_sha256,refiner_request_sha256):
        require(hash_valid(raw_sha256) and hash_valid(adjudication_sha256) and hash_valid(refiner_request_sha256),'E_PHASE_CANDIDATE_INVALID')
        with self.tx() as c:
            require(self._cycle(c,cycle)['binding']==binding and self._phase(c,cycle,'PHASE_PLAN'),'E_PHASE_PLAN_MISSING')
            require(not self._phase(c,cycle,'CANCEL'),'E_JOB_CANCELLED')
            rows={r['role']:r for r in c.execute('SELECT * FROM attempts WHERE cycle=?',(cycle,))}
            require(all(rows.get(k) is not None and rows[k]['status']=='SETTLED' for k in ('AUTHOR','EVALUATOR_PRIMARY')),'E_PHASE_PARENT_NOT_SETTLED')
            from devpilot_core.validation.authoring_identity import strict_json
            require(strict_json(rows['AUTHOR']['receipt'])['raw_sha256']==raw_sha256,'E_PHASE_RAW_DRIFT')
            require(c.execute("SELECT 1 FROM checkpoints WHERE cycle=? AND stage='ADJUDICATION' AND fingerprint=?",(cycle,adjudication_sha256)).fetchone(),'E_PHASE_ADJUDICATION_DRIFT')
            self._phase_write(c,cycle,{'kind':'PHASE_CONTINUE','binding':binding,'raw_sha256':raw_sha256,'adjudication_sha256':adjudication_sha256,'refiner_request_sha256':refiner_request_sha256})

    def reserve_phase_request(self,cycle,*,binding,role,request,input_upper,output_upper,cost,token_limit):
        order=('AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY')
        require(role in order and hash_valid(request) and all(type(v) is int and v>0 for v in (input_upper,output_upper,cost,token_limit)),'E_PHASE_REQUEST_INVALID')
        with self.tx() as c:
            require(self._cycle(c,cycle)['binding']==binding,'E_AUTHORITY_BINDING_DRIFT')
            plan=self._phase(c,cycle,'PHASE_PLAN');require(plan and cost<=plan['caps'][role],'E_PHASE_COST_RESERVE')
            require(not self._phase(c,cycle,'CANCEL'),'E_JOB_CANCELLED')
            rows={r['role']:r for r in c.execute('SELECT * FROM attempts WHERE cycle=?',(cycle,))}
            require(all(rows.get(k) is not None and rows[k]['status']=='SETTLED' for k in order[:order.index(role)]),'E_PHASE_PARENT_NOT_SETTLED')
            confirmation=self._phase(c,cycle,'PHASE_CONTINUE')
            require(role in order[:2] or confirmation,'E_PHASE_CONFIRM_REQUIRED')
            if role=='REFINER':require(confirmation['refiner_request_sha256']==request,'E_PHASE_CONFIRM_REQUEST_DRIFT')
            require(not c.execute("SELECT 1 FROM attempts a JOIN cycles j ON a.cycle=j.id WHERE j.workspace=? AND (a.status IN ('INTENT','UNCERTAIN','BOUNDED') OR (a.status='SETTLED' AND a.cost>a.cap))",(self.workspace,)).fetchone(),'E_BUDGET_RECONCILIATION_REQUIRED')
            previous=[self._phase(c,cycle,'PHASE_REQUEST_'+k) for k in order[:order.index(role)]]
            require(all(previous),'E_PHASE_PRIOR_REQUEST_MISSING')
            from devpilot_core.modeling.authoring_capacity_profile import settled_usage,ACCOUNTING
            prior=sum(settled_usage(rows[k],event) if plan.get('technical_accounting')==ACCOUNTING else event['input_upper']+event['output_upper'] for k,event in zip(order[:order.index(role)],previous))
            require(prior+input_upper+output_upper<=token_limit,'E_PHASE_AGGREGATE_TOKEN_CAP')
            event={'kind':'PHASE_REQUEST_'+role,'binding':binding,'request_sha256':request,'input_upper':input_upper,'output_upper':output_upper,'cost_upper_micro_usd':cost}
            self._phase_write(c,cycle,event)
            row=rows.get(role)
            if row is not None:
                require(row['status']=='RESERVED' and row['cap']>=cost and row['request'] is None,'E_PHASE_NO_RETRY')
                return False
            require(role in order[2:] and len(rows)<plan['max_dispatches'],'E_PHASE_ROLE_LIMIT')
            consumed=sum(r['cost'] if r['status']=='SETTLED' else r['cap'] if r['status']!='RELEASED' else 0 for r in rows.values())
            require(consumed+cost<=plan['max_micro_usd'] and self._total(c)+cost<=self.cap,'E_PHASE_SUPPLEMENTAL_BUDGET')
            c.execute("INSERT INTO attempts(cycle,role,cap,status) VALUES (?,?,?,'RESERVED')",(cycle,role,cost));return True
    def reserve_same_raw_evaluation(self,decision,decision_sha256,request,upper_cost):
        """One supplemental REEVAL slot; never reopen the parent's terminal rows.

        Runtime validates the pinned Owner decision, sources and current route.
        The same transaction consumes it, links the child and reserves its cost.
        Existing claim/record/fences/accounting apply without a parallel ledger.
        """
        d=decision;parent=d['cycle'];binding=d['original_binding']
        require(hash_valid(decision_sha256) and hash_valid(request) and type(upper_cost) is int and 0<upper_cost<=d['max_additional_cost_micro_usd']<=203052,'E_SAME_RAW_COST_CAP')
        require(d['workspace_id']==self.workspace and d['max_additional_dispatches']==1 and d['role']=='REEVAL_PRIMARY' and d['author_calls_additional']==d['refiner_calls_additional']==0 and time.time()<d['expires_at'],'E_SAME_RAW_SCOPE')
        child=digest({'parent_cycle':parent,'same_raw_decision_sha256':decision_sha256})
        with self.tx() as c:
            require(self._cycle(c,parent)['binding']==binding and self.cap==d['original_cycle_cap_micro_usd']<=2000000,'E_SAME_RAW_PARENT')
            prior=c.execute("SELECT payload FROM job_controls WHERE cycle=? AND kind='SAME_RAW_EVALUATION'",(parent,)).fetchone()
            if prior:
                import json
                event=json.loads(prior['payload'])
                require(event['decision_sha256']==decision_sha256 and event['child_cycle']==child and event['request_sha256']==request and event['cap_micro_usd']==upper_cost,'E_SAME_RAW_ALREADY_CONSUMED')
                return child
            require(not c.execute("SELECT 1 FROM job_controls WHERE cycle=? AND kind='CANCEL'",(parent,)).fetchone(),'E_JOB_CANCELLED')
            rows=c.execute('SELECT * FROM attempts WHERE cycle=?',(parent,)).fetchall();by={r['role']:r for r in rows}
            require(set(by)=={'AUTHOR','EVALUATOR_PRIMARY','REFINER','REEVAL_PRIMARY'} and all(by[r]['status']=='SETTLED' for r in ('AUTHOR','EVALUATOR_PRIMARY')) and all(by[r]['status']=='RELEASED' and by[r]['request'] is None and by[r]['raw'] is None and by[r]['receipt'] is None for r in ('REFINER','REEVAL_PRIMARY')),'E_SAME_RAW_PARENT_NOT_TERMINAL')
            require(sum(r['cost'] or 0 for r in rows)==d['already_settled_micro_usd'],'E_SAME_RAW_COST_DRIFT')
            require(not c.execute("SELECT 1 FROM attempts a JOIN cycles j ON a.cycle=j.id WHERE j.workspace=? AND (a.status IN ('INTENT','UNCERTAIN','BOUNDED') OR (a.status='SETTLED' AND a.cost>a.cap))",(self.workspace,)).fetchone(),'E_BUDGET_RECONCILIATION_REQUIRED')
            require(self._total(c)+upper_cost<=self.cap,'E_INSUFFICIENT_CYCLE_BUDGET')
            import json
            pins=json.loads(c.execute('SELECT payload FROM job_pins WHERE cycle=?',(parent,)).fetchone()['payload'])
            require(pins['context_sha256']==d['original_context_sha256'] and pins['authorization_sha256']==binding,'E_SAME_RAW_CONTEXT_DRIFT')
            event={'kind':'SAME_RAW_EVALUATION','decision_sha256':decision_sha256,'parent_cycle':parent,'child_cycle':child,'raw_sha256':d['raw_sha256'],'request_sha256':request,'cap_micro_usd':upper_cost,'expires_at':d['expires_at']}
            c.execute('INSERT INTO cycles VALUES (?,?,?)',(child,self.workspace,binding))
            c.execute("INSERT INTO attempts(cycle,role,cap,status) VALUES (?,'REEVAL_PRIMARY',?,'RESERVED')",(child,upper_cost))
            c.execute('INSERT INTO job_pins VALUES (?,?)',(child,canonical(pins|{'same_raw':event})))
            c.execute('INSERT INTO job_controls VALUES (?,?,?,?)',(parent,decision_sha256,event['kind'],canonical(event)))
            return child

    def claim(self,cycle,role,request,upper_cost,*,binding):
        require(hash_valid(request) and type(upper_cost) is int and upper_cost>0,'E_REQUEST_INVALID')
        with self.tx() as c:
            require(self._cycle(c,cycle)['binding']==binding,'E_AUTHORITY_BINDING_DRIFT')
            pins=c.execute('SELECT payload FROM job_pins WHERE cycle=?',(cycle,)).fetchone()
            if pins:
                import json
                scope=json.loads(pins['payload']).get('same_raw')
                if scope:
                    require(role=='REEVAL_PRIMARY' and request==scope['request_sha256'] and upper_cost<=scope['cap_micro_usd'] and time.time()<scope['expires_at'],'E_SAME_RAW_CLAIM_SCOPE')
                    require(not c.execute("SELECT 1 FROM job_controls WHERE cycle=? AND kind='CANCEL'",(scope['parent_cycle'],)).fetchone(),'E_JOB_CANCELLED')
            require(not c.execute("SELECT 1 FROM job_controls WHERE cycle=? AND kind='CANCEL'",(cycle,)).fetchone(),'E_JOB_CANCELLED')
            if self._phase(c,cycle,'PHASE_PLAN'):
                event=self._phase(c,cycle,'PHASE_REQUEST_'+role)
                require(event and event['request_sha256']==request and event['cost_upper_micro_usd']==upper_cost,'E_PHASE_CLAIM_DRIFT')
            a=c.execute('SELECT * FROM attempts WHERE cycle=? AND role=?',(cycle,role)).fetchone()
            require(a is not None and a['status']=='RESERVED' and upper_cost<=a['cap'],'E_ATTEMPT_DENIED_NO_RETRY')
            require(not c.execute("SELECT 1 FROM attempts a JOIN cycles j ON a.cycle=j.id WHERE j.workspace=? AND a.status IN ('INTENT','UNCERTAIN')",(self.workspace,)).fetchone(),'E_ATTEMPT_RECONCILIATION_REQUIRED')
            overrun=c.execute("SELECT 1 FROM attempts a JOIN cycles j ON a.cycle=j.id WHERE j.workspace=? AND a.status='SETTLED' AND a.cost>a.cap",(self.workspace,)).fetchone()
            # Mandatory already-reserved Q2 can finish a known-cost cycle if
            # the project cap still covers all holds. No optional new spending.
            if overrun:
                require(role in ('EVALUATOR_PRIMARY','EVALUATOR_SECONDARY') and self._total(c)<=self.cap,'E_ATTEMPT_RECONCILIATION_REQUIRED')
            c.execute("UPDATE attempts SET status='INTENT',request=? WHERE cycle=? AND role=?",(request,cycle,role))
            token=c.execute('SELECT COALESCE(MAX(token),0)+1 FROM attempt_fences').fetchone()[0]
            c.execute('INSERT INTO attempt_fences VALUES (?,?,?,?)',(cycle,role,token,int(time.time())+600))
            return token
    def record(self,cycle,role,request,*,cost,raw,receipt,fence=None):
        require(type(raw) is bytes and type(receipt) is bytes and (cost is None or type(cost) is int and 0<=cost<=1_000_000_000),'E_RECEIPT_INVALID')
        with self.tx() as c:
            self._cycle(c,cycle)
            a=c.execute('SELECT * FROM attempts WHERE cycle=? AND role=?',(cycle,role)).fetchone()
            require(a and a['status']=='INTENT' and a['request']==request,'E_RECEIPT_BINDING_INVALID')
            owned=c.execute('SELECT token FROM attempt_fences WHERE cycle=? AND role=?',(cycle,role)).fetchone()
            require(fence is None or (owned is not None and owned['token']==fence),'E_FENCE_STALE')
            c.execute('UPDATE attempts SET status=?,cost=?,raw=?,receipt=? WHERE cycle=? AND role=?',('UNCERTAIN' if cost is None else 'SETTLED',cost,raw,receipt,cycle,role))
    def reconcile_completed_author(self,cycle,*,binding,expected_raw,expected_receipt,expected_request,expected_text):
        from devpilot_core.modeling.authoring_e import parse_response
        from devpilot_core.validation.authoring_identity import strict_json
        from devpilot_core.policy.authoring_budget import canonical
        with self.tx() as c:
            require(self._cycle(c,cycle)['binding']==binding,'E_RECONCILE_BINDING')
            a=c.execute("SELECT * FROM attempts WHERE cycle=? AND role='AUTHOR'",(cycle,)).fetchone()
            require(a is not None and a['request']==expected_request and a['raw'] is not None and sha(a['raw'])==expected_raw and a['receipt'] is not None,'E_RECONCILE_WIRE')
            c.execute('CREATE TABLE IF NOT EXISTS receipt_reconciliations (cycle TEXT PRIMARY KEY, prior_receipt BLOB NOT NULL, successor_receipt BLOB NOT NULL)')
            old=c.execute('SELECT * FROM receipt_reconciliations WHERE cycle=?',(cycle,)).fetchone()
            if old:
                require(a['status'] in ('SETTLED','BOUNDED') and sha(old['prior_receipt'])==expected_receipt and a['receipt']==old['successor_receipt'],'E_RECONCILE_DRIFT')
                return strict_json(a['receipt'])
            require(a['status']=='UNCERTAIN' and a['cost'] is None and sha(a['receipt'])==expected_receipt,'E_RECONCILE_PRIOR')
            prior=strict_json(a['receipt']);res=parse_response('openai',a['raw'])
            require(prior['role']=='AUTHOR' and prior['transport']=='HTTPS_POST' and prior['provider']=='openai' and prior['request_sha256']==expected_request and prior['wire_response_sha256']==expected_raw and prior['raw_sha256']==expected_text and prior['provider_response_id']==res['provider_response_id'] and res['complete'] and sha(res['text'])==expected_text,'E_RECONCILE_CONTENT')
            exact=res['cost_micro_usd'];bound=res.get('cost_upper_micro_usd')
            require((exact is not None and exact<=a['cap']) or (res.get('billing_status')=='BOUNDED' and type(bound) is int and bound<=a['cap']),'E_AUTHOR_BILLING_RECONCILIATION_REQUIRED')
            successor=prior|{k:v for k,v in res.items() if k!='text'}|{'prior_receipt_sha256':expected_receipt,'reconciliation':'COR05_LOCAL_WIRE_NO_HTTP'}
            rb=canonical(successor)
            c.execute('INSERT INTO receipt_reconciliations VALUES (?,?,?)',(cycle,a['receipt'],rb))
            c.execute("UPDATE attempts SET status=?,cost=?,receipt=? WHERE cycle=? AND role='AUTHOR'",('SETTLED' if exact is not None else 'BOUNDED',exact,rb,cycle))
            return successor
    def acknowledge_author_auth_rejection(self,cycle,*,binding,expected_request,expected_receipt,actor,expected_error='E_HTTP_STATUS_401'):
        """Terminal explicit AUTHOR 401 or local response-security block without candidate; retain full financial hold.

        No provider billing claim, no replay, no modification of the wire receipt.
        This is not a general uncertainty override. Future grants are separate.
        """
        from devpilot_core.validation.authoring_identity import strict_json
        require(type(actor) is str and bool(actor) and hash_valid(expected_request) and hash_valid(expected_receipt),'E_AUTH_REJECTION_IDENTITY')
        require(expected_error in ('E_HTTP_STATUS_401','E_RESPONSE_SECRET_BLOCK'),'E_AUTH_REJECTION_KIND')
        kind='AUTH_REJECTION_HELD' if expected_error=='E_HTTP_STATUS_401' else 'RESPONSE_SECRET_REJECTION_HELD'
        with self.tx() as c:
            require(self._cycle(c,cycle)['binding']==binding,'E_RECONCILE_BINDING')
            rows={x['role']:x for x in c.execute('SELECT * FROM attempts WHERE cycle=?',(cycle,))}
            a=rows.get('AUTHOR')
            require(a and a['status'] in ('UNCERTAIN','REJECTED_HELD') and a['cost'] is None and a['request']==expected_request and a['raw']==b'' and a['receipt'] and sha(a['receipt'])==expected_receipt,'E_AUTH_REJECTION_RECEIPT')
            rr=strict_json(a['receipt'])
            require(rr.get('role')=='AUTHOR' and rr.get('request_sha256')==expected_request and rr.get('transport')=='HTTPS_POST' and rr.get('transport_error')==expected_error and rr.get('complete') is False and rr.get('billing_status')=='UNKNOWN' and rr.get('cost_micro_usd') is None and rr.get('provider_response_id') is None and rr.get('raw_sha256')==rr.get('wire_response_sha256')==sha(b'') and rr.get('retry_allowed') is False,'E_AUTH_REJECTION_RECEIPT')
            require(all(v['status'] in ('RESERVED','RELEASED') and v['request'] is None and v['raw'] is None and v['receipt'] is None and v['cost'] is None for k,v in rows.items() if k!='AUTHOR'),'E_AUTH_REJECTION_OTHER_DISPATCH')
            if a['status']=='REJECTED_HELD':
                prior=c.execute("SELECT payload FROM job_controls WHERE cycle=? AND kind=?",(cycle,kind)).fetchone()
                require(prior is not None,'E_AUTH_REJECTION_HISTORY');return strict_json(prior['payload'])
            event={'kind':kind,'binding':binding,'actor_id':actor,'role':'AUTHOR','request_sha256':expected_request,'receipt_sha256':expected_receipt,'retained_micro_usd':a['cap'],'cost_micro_usd':None,'billing_status':'UNKNOWN','provider_http_status':401 if expected_error=='E_HTTP_STATUS_401' else None,'automatic_retry':False,'timestamp':int(time.time())}
            if expected_error=='E_RESPONSE_SECRET_BLOCK':event['diagnostic']=expected_error
            c.execute('INSERT INTO job_controls VALUES (?,?,?,?)',(cycle,digest(event),event['kind'],canonical(event)))
            c.execute("UPDATE attempts SET status='REJECTED_HELD' WHERE cycle=? AND role='AUTHOR'",(cycle,))
            c.execute("UPDATE attempts SET status='RELEASED' WHERE cycle=? AND status='RESERVED'",(cycle,))
            return event

    def rejected_hold_for_artifact(self,key):
        from devpilot_core.validation.authoring_identity import strict_json
        with self.tx(read_only=True) as c:
            rows=c.execute("SELECT a.cap,p.payload FROM attempts a JOIN cycles j ON a.cycle=j.id JOIN job_pins p ON p.cycle=a.cycle WHERE j.workspace=? AND a.status='REJECTED_HELD'",(self.workspace,))
            return sum(row['cap'] for row in rows if strict_json(row['payload']).get('artifact_key')==key)

    def release_unused(self,cycle):
        with self.tx() as c:
            self._cycle(c,cycle);c.execute("UPDATE attempts SET status='RELEASED' WHERE cycle=? AND status='RESERVED'",(cycle,))
    def view(self,cycle=None):
        with self.tx(read_only=True) as c:
            if cycle is not None:self._cycle(c,cycle)
            rows=c.execute('SELECT a.* FROM attempts a JOIN cycles j ON a.cycle=j.id WHERE j.workspace=?'+(' AND a.cycle=?' if cycle is not None else ''),(self.workspace,cycle) if cycle is not None else (self.workspace,)).fetchall()
            return {'cap_micro_usd':self.cap,'held_or_settled_micro_usd':self._total(c),'remaining_micro_usd':self.cap-self._total(c),'attempts':[{'cycle':r['cycle'],'role':r['role'],'status':r['status'],'cap_micro_usd':r['cap'],'cost_micro_usd':r['cost'],'request_sha256':r['request'],'raw_sha256':sha(r['raw']) if r['raw'] is not None else None,'receipt_sha256':sha(r['receipt']) if r['receipt'] is not None else None} for r in rows]}
    def read_attempt(self,cycle,role):
        with self.tx(read_only=True) as c:
            self._cycle(c,cycle);r=c.execute('SELECT * FROM attempts WHERE cycle=? AND role=?',(cycle,role)).fetchone();require(r is not None,'E_ATTEMPT_UNKNOWN');return dict(r)

    def pin_job(self,cycle,pins):
        """Bind source/profile/policy snapshot to the existing durable cycle."""
        require(type(pins) is dict,'E_JOB_PINS_INVALID');raw=canonical(pins)
        with self.tx() as c:
            self._cycle(c,cycle)
            prior=c.execute('SELECT payload FROM job_pins WHERE cycle=?',(cycle,)).fetchone()
            require(prior is None or prior['payload']==raw,'E_JOB_SNAPSHOT_DRIFT')
            c.execute('INSERT OR IGNORE INTO job_pins VALUES (?,?)',(cycle,raw))

    def checkpoint(self,cycle,stage,payload):
        """Immutable derivation history; replay appends no duplicate checkpoint.

        A checkpoint is never a transport receipt or permission to resend.
        """
        require(stage in ('Q1','Q2_PRIMARY','Q2_SECONDARY','CHILD_Q1','CHILD_Q2_PRIMARY','CHILD_Q2_SECONDARY','ADJUDICATION','CHILD_ADJUDICATION','REFINEMENT_DELTA','TECHNICAL_TOKEN_SCOPE'),'E_CHECKPOINT_STAGE_INVALID')
        raw=canonical(payload);fingerprint=sha(raw)
        with self.tx() as c:
            self._cycle(c,cycle)
            c.execute('INSERT OR IGNORE INTO checkpoints VALUES (?,?,?,?)',(cycle,stage,fingerprint,raw))
        return fingerprint

    def job_view(self,cycle):
        from devpilot_core.validation.authoring_identity import strict_json
        with self.tx(read_only=True) as c:
            row=self._cycle(c,cycle);pins=c.execute('SELECT payload FROM job_pins WHERE cycle=?',(cycle,)).fetchone()
            checkpoints=c.execute('SELECT stage,fingerprint FROM checkpoints WHERE cycle=? ORDER BY stage,fingerprint',(cycle,)).fetchall()
            events=[strict_json(r['payload']) for r in c.execute('SELECT payload FROM job_controls WHERE cycle=? ORDER BY rowid',(cycle,))]
            fences=[{'role':r['role'],'fence_counter':r['token'],'lease_expires_at':r['lease_expires'],'expiry_never_allows_retry':True} for r in c.execute('SELECT * FROM attempt_fences WHERE cycle=?',(cycle,))]
            return {'cycle':cycle,'workspace':self.workspace,'binding':row['binding'],'pins':strict_json(pins['payload']) if pins else None,'checkpoints':[dict(r) for r in checkpoints],'events':events,'fences':fences,'cancelled':any(e['kind']=='CANCEL' for e in events)}

    def cancel(self,cycle,*,actor,reason):
        require(type(actor) is str and actor and type(reason) is str and 10<=len(reason.strip())<=1000,'E_JOB_REASON_REQUIRED')
        with self.tx() as c:
            self._cycle(c,cycle)
            prior=c.execute("SELECT payload FROM job_controls WHERE cycle=? AND kind='CANCEL'",(cycle,)).fetchone()
            if prior:return False
            rows=c.execute('SELECT status FROM attempts WHERE cycle=?',(cycle,)).fetchall()
            uncertain=any(x['status'] in ('INTENT','UNCERTAIN','BOUNDED') for x in rows)
            event={'kind':'CANCEL','actor_id':actor,'reason':reason,'timestamp':int(time.time()),'unknown_or_inflight_preserved':uncertain,'provider_processing_cancelled':False}
            c.execute('INSERT INTO job_controls VALUES (?,?,?,?)',(cycle,digest(event),'CANCEL',canonical(event)))
            c.execute("UPDATE attempts SET status='RELEASED' WHERE cycle=? AND status='RESERVED'",(cycle,))
            return True

    def review_uncertainty(self,cycle,*,role,actor,reason,expected_request):
        require(type(reason) is str and 10<=len(reason.strip())<=1000,'E_JOB_REASON_REQUIRED')
        with self.tx() as c:
            self._cycle(c,cycle)
            row=c.execute('SELECT * FROM attempts WHERE cycle=? AND role=?',(cycle,role)).fetchone()
            require(row and row['status'] in ('INTENT','UNCERTAIN','BOUNDED') and row['request']==expected_request,'E_RECONCILE_BINDING')
            event={'kind':'UNCERTAINTY_REVIEW','role':role,'actor_id':actor,'reason':reason,'request_sha256':expected_request,'hold_retained':True,'settled':False}
            c.execute('INSERT OR IGNORE INTO job_controls VALUES (?,?,?,?)',(cycle,digest(event),event['kind'],canonical(event)))
            return event

    def reconcile_evidence(self,cycle,role,*,actor,reason,expected_request,raw,receipt,evidence_ref):
        """Explicit local-evidence reconciliation; no provider query and no retry."""
        from devpilot_core.modeling.authoring_e import parse_response,MODELS,PRICE_REF,WORKSPACE_PRICE_REF,NATIVE_PRICE_REF
        from devpilot_core.validation.authoring_identity import strict_json
        require(type(evidence_ref) is dict and evidence_ref.get('authority')=='OWNER_FROZEN_SOURCE' and type(reason) is str and len(reason.strip())>=10,'E_RECONCILE_EVIDENCE_REQUIRED')
        r=strict_json(receipt);provider=r.get('provider')
        from devpilot_core.modeling.authoring_role_binding import resolved_route
        selected=resolved_route(provider)
        prices=(selected['price_ref'],) if selected else (PRICE_REF,WORKSPACE_PRICE_REF,NATIVE_PRICE_REF)
        require(provider in MODELS and r.get('model')==MODELS[provider][0] and r.get('role')==role and r.get('transport')=='HTTPS_POST' and r.get('request_sha256')==expected_request and r.get('wire_response_sha256')==sha(raw) and r.get('price_ref') in prices,'E_RECONCILE_RECEIPT_DRIFT')
        parsed=parse_response(provider,raw)
        require(parsed['provider_response_id'] and parsed['provider_response_id']==r.get('provider_response_id') and sha(parsed['text'])==r.get('raw_sha256'),'E_RECONCILE_RESPONSE_DRIFT')
        cost=parsed['cost_micro_usd'];require(cost==r.get('cost_micro_usd'),'E_RECONCILE_USAGE_DRIFT')
        with self.tx() as c:
            self._cycle(c,cycle);a=c.execute('SELECT * FROM attempts WHERE cycle=? AND role=?',(cycle,role)).fetchone()
            require(a and a['request']==expected_request,'E_RECONCILE_BINDING')
            event={'kind':'RECONCILE_EVIDENCE','role':role,'actor_id':actor,'reason':reason,'evidence':evidence_ref,'wire_sha256':sha(raw),'receipt_sha256':sha(receipt),'request_sha256':expected_request,'cost_micro_usd':cost,'evidence_authenticity':'Owner-attested registered source; no provider signature claimed'}
            if a['status']=='SETTLED':
                require(a['raw']==raw and a['receipt']==receipt and a['cost']==cost,'E_RECONCILE_ALREADY_SETTLED_DRIFT');return event
            require(a['status'] in ('INTENT','UNCERTAIN','BOUNDED') and (a['raw'] in (None,b'') or a['raw']==raw),'E_RECONCILE_PRIOR_DRIFT')
            if a['receipt']:
                prior=strict_json(a['receipt'])
                require(all(prior.get(k)==r.get(k) for k in ('provider','model','role','request_sha256','price_ref')),'E_RECONCILE_PRIOR_IDENTITY_DRIFT')
                import base64
                event['prior_receipt_base64']=base64.b64encode(a['receipt']).decode('ascii')
                event['prior_receipt_sha256']=sha(a['receipt'])
                event['prior_wire_sha256']=sha(a['raw']) if a['raw'] is not None else None
            c.execute('INSERT OR IGNORE INTO job_controls VALUES (?,?,?,?)',(cycle,digest(event),event['kind'],canonical(event)))
            c.execute('UPDATE attempts SET status=?,cost=?,raw=?,receipt=? WHERE cycle=? AND role=?',('SETTLED' if cost is not None else 'UNCERTAIN',cost,raw,receipt,cycle,role))
            return event
