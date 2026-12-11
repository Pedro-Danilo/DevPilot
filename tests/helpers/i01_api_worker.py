"""Disposable two-process API test worker; all external sockets are denied."""
import sys,json,os,time,socket,ipaddress
from pathlib import Path
root=Path(sys.argv[1]);port=int(sys.argv[2]);control=Path(sys.argv[3]);source=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(source/'src'),str(source/'tests')]
connect=socket.socket.connect
def guarded(self,address):
    if isinstance(address,tuple) and address[0] not in ('localhost','127.0.0.1','::1'):raise RuntimeError('I01_FIXTURE_EXTERNAL_EGRESS_DENIED')
    return connect(self,address)
socket.socket.connect=guarded
from devpilot_core.interfaces.api.app import create_app
from devpilot_core.application.auth_service import AuthApplicationService
from devpilot_core.application import authoring_workspace_e as workspace
from devpilot_core.modeling import authoring_e
from devpilot_core.modeling.authoring_role_binding import provider_kind
from devpilot_core.policy.authoring_budget import canonical

def spy(identity,body,key):
    wire=json.loads(body);user=wire['input'] if provider_kind(identity)=='openai-responses' else wire['messages'][0]['content'];packet=json.loads(user) if user.startswith('{') else {}
    role='EVALUATOR_PRIMARY' if 'alias' in packet else 'AUTHOR'
    phase=json.loads((control/'control.json').read_bytes())['phase']
    with (control/('calls-'+str(os.getpid())+'.jsonl')).open('ab') as f:f.write(canonical({'phase':phase,'role':role,'model':wire['model'],'pid':os.getpid()})+b'\n')
    if role=='AUTHOR':text='\n'.join('## '+v+'\nPropuesta documentada número '+str(i)+'.' for i,v in enumerate(workspace.profile_row(root)['required_headings']))
    else:text=json.dumps({**{k:packet[k] for k in ('alias','commitment','rubric_version')},'intent':'AUTHORING_PASS','fidelity':'PASS','coverage':'PASS','authority':'PASS','structural':'PASS','rows':[dict(slot=s,score=4,severity='NONE',kind='QUOTE',quote='Propuesta documentada número 0.',reason='Offline multi-process fixture',finding='') for s in packet['rubric_slots']]},ensure_ascii=False)
    if provider_kind(identity)=='openai-responses':raw=canonical({'id':'fixture-original-'+phase,'model':wire['model'],'status':'completed','service_tier':'default','output':[{'type':'message','content':[{'type':'output_text','text':text}]}],'usage':{'input_tokens':100,'output_tokens':20,'input_tokens_details':{'cached_tokens':0,'cache_write_tokens':0}}})
    else:raw=canonical({'id':'fixture-original-'+phase,'model':wire['model'],'stop_reason':'end_turn','content':[{'type':'text','text':text}],'usage':{'input_tokens':100,'output_tokens':20,'cache_read_input_tokens':0,'cache_creation_input_tokens':0}})
    if role=='AUTHOR':
        (control/('wire-'+phase+'.json')).write_bytes(raw);(control/('entered-'+phase)).write_text('entered',encoding='utf-8')
        deadline=time.monotonic()+90
        while not (control/('release-'+phase)).exists():
            if time.monotonic()>deadline:raise TimeoutError('Controlled fixture hold expired')
            time.sleep(.02)
    return raw
authoring_e._https_post=spy
import uvicorn
uvicorn.run(create_app(root,api_token='fixture-only-token',auth_service=AuthApplicationService(root)),host='127.0.0.1',port=port,log_level='warning',access_log=False)
