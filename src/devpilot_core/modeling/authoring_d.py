"""Versioned role/payload binding for the explicit offline authoring branch.
No transport capability is provided: L/E, redirects and health checks are denied.
"""
from dataclasses import dataclass, asdict
from devpilot_core.modeling.contracts import ModelRoutingRequest, ModelProviderConfig, ModelProviderKind, ModelCallRequest, ModelTask
from devpilot_core.modeling.model_router_v2 import RoutingRuntimeState
from devpilot_core.modeling.budget import estimate_text_tokens, TokenBudgetPolicy
from devpilot_core.modeling.mock_adapter import MockModelAdapter
from devpilot_core.policy.authoring_budget import ROLES, AttemptPlan, AuthoringDenied, require, digest, canonical, sha, hash_valid, amount
from devpilot_core.policy import SecretGuard, PromptInjectionGuard, ToolInjectionGuard, CostGuard, CostPolicy

@dataclass(frozen=True)
class AuthoringRequestD:
    workspace_id:str
    principal_ref:str
    role:str
    artifact_id:str
    profile_version:str
    source_set_sha256:str
    attempt_id:str
    system:str
    user:str
    max_input_tokens:int
    max_output_tokens:int
    route:str='D'
    professional:bool=False
    endpoint:str='none'
    data_class:str='SYNTHETIC_D'
    max_prompt_bytes:int=16000000
    condition_sha256:str='0'*64
    plan_sha256:str|None=None
    opportunities:int=1
    plan_arm:str|None=None
    common_context_sha256:str|None=None
    def validate(self):
        require(self.role in ROLES and all(isinstance(x,str) and bool(x) for x in (self.workspace_id,self.principal_ref,self.artifact_id,self.profile_version,self.attempt_id,self.system,self.user)) and hash_valid(self.source_set_sha256),'REQUEST_INVALID')
        require(self.route=='D' and self.professional is False and self.endpoint=='none' and self.data_class=='SYNTHETIC_D','ROUTE_OR_EGRESS_DENIED')
        require(type(self.max_input_tokens) is int and type(self.max_output_tokens) is int and 0<self.max_input_tokens<=16_000_000 and 0<self.max_output_tokens<=16_000_000,'CONTRACT_UNREPRESENTABLE')
        require(type(self.max_prompt_bytes) is int and 0<self.max_prompt_bytes<=16_000_000 and hash_valid(self.condition_sha256) and type(self.opportunities) is int and self.opportunities==1,'CONTRACT_UNREPRESENTABLE')
        require((self.plan_sha256 is None and self.plan_arm is None and self.common_context_sha256 is None) or (self.plan_sha256==digest({'system':self.system,'user':self.user}) and self.plan_arm in ('A0','B0-H') and hash_valid(self.common_context_sha256)),'PLAN_BINDING_INVALID')
        require(len(self.payload)<=self.max_prompt_bytes and estimate_text_tokens(self.payload.decode())<=self.max_input_tokens,'CONTRACT_UNREPRESENTABLE')
    @property
    def payload(self):return canonical({'system':self.system,'user':self.user})
    @property
    def request_sha256(self):return digest(asdict(self))
    @classmethod
    def from_prompt_plan(cls,plan,**binding):
        from devpilot_core.rag.authoring_context import PromptPlan
        require(type(plan) is PromptPlan,'PLAN_BINDING_INVALID');plan.budget.validate()
        require(plan.mock_only is True and digest({'system':plan.system,'user':plan.user})==plan.prompt_sha256,'PLAN_BINDING_INVALID')
        return cls(system=plan.system,user=plan.user,source_set_sha256=plan.source_set_sha256,max_input_tokens=plan.budget.max_estimated_input_tokens,max_output_tokens=plan.budget.max_output_tokens,max_prompt_bytes=plan.budget.max_prompt_bytes,condition_sha256=plan.budget.condition_sha256,plan_sha256=plan.prompt_sha256,opportunities=plan.budget.opportunities,plan_arm=plan.arm,common_context_sha256=plan.common_context_sha256,**binding)

@dataclass(frozen=True)
class RouteBindingD:
    request_sha256:str
    policy_sha256:str
    catalog_sha256:str
    role:str
    profile_version:str
    provider_id:str
    model_id:str
    access_route_id:str
    gateway_adapter_id:str
    auth_adapter_id:str
    price_ref:str='D-FIXTURE-PRICE-v1'
    contract_version:str='AUTHORING-D/1'
    supported:bool=True
    configured:bool=True
    healthy:str='NOT_PROBED_OFFLINE_MOCK'
    evaluated:bool=False
    eligible_for_professional:bool=False
    eligible_for_d:bool=True
    @property
    def sha256(self):return digest(asdict(self))

def select_d(router,request,policy):
    require(type(request) is AuthoringRequestD,'REQUEST_INVALID');request.validate();require(type(policy) is TokenBudgetPolicy,'POLICY_REQUIRED');cat=router.catalog.access_route('mock')
    require(cat is not None and cat.runtime_enabled and cat.locality.value=='mock' and not cat.external_api and cat.endpoint_class=='none','MOCK_ROUTE_DISABLED')
    row=next((r for r in router.catalog.payload['models'] if r['model_id']==cat.model_id),None)
    window=None if row is None else row.get('context_window',{}).get('tokens')
    require(type(window) is int and request.max_input_tokens+request.max_output_tokens<=window,'CONTEXT_WINDOW_EXCEEDED')
    d=router.route(ModelRoutingRequest(workload_id=request.artifact_id,required_capabilities=('text_generation',),privacy_class='local-only',data_classes=('SYNTHETIC_D',),max_cost_usd=0,offline_required=True,preferred_locality='mock'),runtime={'mock':RoutingRuntimeState(True,healthy=True,benchmark_score=None,reason='D_FIXTURE')},budget_policy=policy,estimated_input_tokens=request.max_input_tokens,estimated_output_tokens=request.max_output_tokens,exact_access_route_id='mock')
    require(d.route_status=='selected' and d.access_route_id=='mock' and d.fallback_from_access_route_id is None and d.estimate is not None and d.estimate.cost_usd==0 and d.estimate.cost_state.value=='known','ROUTE_DENIED')
    return RouteBindingD(request.request_sha256,digest(policy.to_dict()),digest(router.catalog.payload),request.role,request.profile_version,d.provider_id,d.model_id,d.access_route_id,d.gateway_adapter_id,d.auth_adapter_id)

def attempt_plan(request,binding,*,cap_usd='0'):
    require(binding.request_sha256==request.request_sha256 and binding.role==request.role,'ROUTE_BINDING_MISMATCH');amount(cap_usd)
    return AttemptPlan(request.attempt_id,request.role,request.request_sha256,request.max_input_tokens,request.max_output_tokens,cap_usd,binding.price_ref,binding.sha256)

def generate_d(router,request,binding,ledger,permit,policy):
    # Re-resolve the SAME exact route, not fallback; rejects stale catalog/policy.
    require(binding==select_d(router,request,policy) and ledger.policy_sha256==binding.policy_sha256,'STALE_ROUTE_OR_POLICY')
    for guard in (SecretGuard(),PromptInjectionGuard(),ToolInjectionGuard()):
        require(guard.scan_text(request.payload.decode(),subject='authoring:D').effect.value!='block','INPUT_GUARD_BLOCK')
    require(CostGuard(CostPolicy()).evaluate(external_api=False,provider='mock',estimated_cost_usd=0).effect.value=='allow','COST_BLOCK')
    planned=ledger.begin(permit,principal_ref=request.principal_ref,role=request.role,workspace_id=request.workspace_id,request_sha256=request.request_sha256,route_sha256=binding.sha256)
    # Preserve exactly the UTF-8 bytes delivered by the D adapter BEFORE
    # checking completion, output limits or accounting. An empty response is
    # distinct from no response. No stream reconstruction or retry.
    raw=None
    finish='NO_RESPONSE'
    trusted=False
    try:
        require(planned.attempt_id==request.attempt_id and planned.input_tokens==request.max_input_tokens and planned.output_tokens==request.max_output_tokens,'ATTEMPT_BINDING_INVALID')
        config=ModelProviderConfig('mock',ModelProviderKind.MOCK,True,binding.model_id)
        call=ModelCallRequest(task=ModelTask.GENERATE,prompt=request.payload.decode(),provider='mock',model=binding.model_id,dry_run=True)
        result=MockModelAdapter(config).generate(call)
        if isinstance(result.content,str):
            raw=result.content.encode('utf-8',errors='strict')
        trusted=(not result.external_api_used and result.provider=='mock' and result.model==binding.model_id and result.task==ModelTask.GENERATE)
        finish=result.metadata.get('finish_reason','MOCK_COMPLETE' if result.ok else 'FAILED')
        require(trusted and result.ok and raw is not None,'MOCK_RESULT_INVALID')
        require(finish=='MOCK_COMPLETE','GENERATION_INCOMPLETE')
        output=estimate_text_tokens(result.content)
        require(output<=request.max_output_tokens,'OUTPUT_CAP_EXCEEDED')
        simulated=estimate_text_tokens(request.payload.decode())+output
        ledger._record_complete_raw_d(permit,sha(raw))
        settlement=ledger.settle(permit.reservation_id,permit.attempt_id,tokens=simulated,usd='0');require(settlement=='SETTLED','SETTLEMENT_UNCERTAIN')
    except Exception as exc:
        ledger.uncertain(permit.reservation_id,permit.attempt_id)
        # Failure receipts are diagnostics, never eligible as candidates ready
        # for evaluation. Do not leak exception payloads or use caller data as
        # an authoritative finish reason.
        return {'status':'RESULT_UNCERTAIN','attempt_id':request.attempt_id,'role':request.role,'request_sha256':request.request_sha256,'payload_sha256':sha(request.payload),'response_sha256':sha(raw) if raw is not None else None,'raw_bytes':raw,'raw_ref':'D-IN_MEMORY:'+sha(raw) if raw is not None else None,'finish_reason':finish if finish in ('NO_RESPONSE','MOCK_COMPLETE','TRUNCATED','FAILED','PARTIAL','TIMEOUT') else 'UNKNOWN','capture_status':'CAPTURED_INCOMPLETE' if raw is not None else 'NO_BYTES_RECEIVED','capture_trusted_adapter':trusted,'failure_code':str(exc) if type(exc) is AuthoringDenied and str(exc) in ('MOCK_RESULT_INVALID','GENERATION_INCOMPLETE','OUTPUT_CAP_EXCEEDED','SETTLEMENT_UNCERTAIN','ATTEMPT_BINDING_INVALID') else type(exc).__name__,'usage_real':'UNKNOWN','transport':'NO_HTTP','retry_allowed':False,'reservation_id':permit.reservation_id,'route_binding':asdict(binding),'route_sha256':binding.sha256}
    return {'status':'MOCK_COMPLETED_NOT_QUALITY','result':result,'attempt_id':request.attempt_id,'role':request.role,'request_sha256':request.request_sha256,'payload_sha256':sha(request.payload),'response_sha256':sha(raw),'raw_bytes':raw,'raw_ref':'D-IN_MEMORY:'+sha(raw),'finish_reason':'MOCK_COMPLETE','capture_status':'CAPTURED_COMPLETE','capture_trusted_adapter':True,'adapter_provider_id':'mock','catalog_provider_id':binding.provider_id,'usage_real':'UNKNOWN','simulated_tokens':simulated,'external_charge_usd':'0','transport':'NO_HTTP','retry_allowed':False,'reservation_id':permit.reservation_id,'route_binding':asdict(binding),'route_sha256':binding.sha256}
