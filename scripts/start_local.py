"""Standard local startup using existing Python, API CLI and Vite. No installers.

Run from a new console with the industrial virtualenv Python and one or more
explicit authorized workspace roots. Ctrl+C stops only children started here.
"""
from __future__ import annotations
import argparse,importlib.util,os,pathlib,runpy,secrets,shutil,socket,subprocess,sys,time,urllib.request,tempfile,threading,stat

ROOT=pathlib.Path(__file__).resolve().parents[1]
OS_ENV={'SYSTEMROOT','WINDIR','TEMP','TMP','PATH','PATHEXT','COMSPEC','USERPROFILE','APPDATA','LOCALAPPDATA','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMDATA','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS','OS','HOMEDRIVE','HOMEPATH'}
def frontend_environment():
    # Node/browser never receive provider or API credentials from the console.
    return {k:v for k,v in os.environ.items() if k.upper() in OS_ENV}

def linked(path):
    """Windows junctions are reparse points even when is_symlink() is false."""
    return path.is_symlink() or bool(getattr(path.lstat(),'st_file_attributes',0) & getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0x400))

def sanitized_log(stream, path):
    # Never persist a raw child stream. Redact inherited credential values too,
    # including values which do not match one of the catalog's token patterns.
    from devpilot_core.policy.secrets import SecretGuard
    import re
    sensitive=[v for k,v in os.environ.items() if v and re.search(r'(?i)(key|secret|token|password|credential)',k)]
    guard=SecretGuard(ROOT)
    with path.open('w',encoding='utf-8',newline='\n') as log:
        try:
            for line in iter(stream.readline,''):
                if len(line)>16384:line='[oversized service diagnostic omitted]\n'
                for value in sensitive:line=line.replace(value,'[REDACTED]')
                try:line=guard.redact(line).value
                except Exception:line='[service diagnostic omitted: sanitizer unavailable]\n'
                log.write(line);log.flush()
                if line.startswith('DEVPILOT_OP '):
                    try: print(line.rstrip('\r\n'),flush=True)
                    except (OSError,UnicodeError): pass  # retain sanitized file even if console cannot display
        finally:stream.close()

def validate(roots):
    if sys.version_info<(3,11):raise ValueError('Python 3.11+ required; use the existing industrial virtualenv')
    for value in roots:
        path=pathlib.Path(value)
        if not path.is_absolute() or not path.is_dir() or linked(path):raise ValueError('Workspace roots must be existing absolute directories without links')
        for parent in path.parents:
            if linked(parent):raise ValueError('Linked workspace root rejected')
    sys.path.insert(0,str(ROOT/'src'))
    spec=importlib.util.find_spec('devpilot_core')
    if not spec or pathlib.Path(spec.origin).resolve()!=ROOT/'src/devpilot_core/__init__.py':raise ValueError('Industrial worktree import required')
    for name in ('uvicorn','fastapi'):
        if importlib.util.find_spec(name) is None:raise ValueError('Use the existing industrial virtualenv; missing '+name)
    node=shutil.which('node')
    vite=ROOT/'ui/web/node_modules/vite/bin/vite.js'
    if not node or not vite.is_file():raise ValueError('Existing Node/Vite dependencies required; no installation attempted')
    for port in (8787,5173):
        with socket.socket() as probe:
            if os.name=='nt':probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            try:probe.bind(('127.0.0.1',port))
            except OSError:raise ValueError('Loopback port '+str(port)+' is occupied; no process was stopped') from None
    return node,vite

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace-root',action='append',required=True)
    p.add_argument('--check',action='store_true',help='Validate paths, imports and free ports without starting processes')
    p.add_argument('--api-child',action='store_true',help=argparse.SUPPRESS)
    args=p.parse_args()
    if args.api_child:
        # Created in the API child only: never printed, saved or given to Node.
        os.environ['DEVPILOT_API_TOKEN']=secrets.token_urlsafe(48)
        os.environ['DEVPILOT_ALLOWED_WORKSPACE_ROOTS']=os.pathsep.join(str(pathlib.Path(x).resolve()) for x in args.workspace_root)
        for name in ('DEVPILOT_UI_ACTIVE_WORKSPACE_ROOT','DEVPILOT_UI_WORKSPACE_REGISTRY_PATH','DEVPILOT_GUIDED_SDLC_WORKSPACE_REGISTRY_PATH','DEVPILOT_IE_I41_E_ACT_SHA256','DEVPILOT_IE_AUTHORING_D_ACT_SHA256','DEVPILOT_IE_I41_COR05_SHA256'):
            os.environ.pop(name,None)
        os.chdir(ROOT);sys.path.insert(0,str(ROOT/'src'))
        sys.argv=['devpilot_core','api','serve','--execute','--host','127.0.0.1','--port','8787']
        runpy.run_module('devpilot_core',run_name='__main__');return 0
    node,vite=validate(args.workspace_root)
    if args.check:
        print('PASS: industrial imports, dependencies, workspace roots and loopback ports. No services or model calls started.');return 0
    children=[];threads=[];flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    logs=pathlib.Path(tempfile.mkdtemp(prefix='devpilot-start-'))
    print('Diagnóstico local sanitizado: '+str(logs),flush=True)
    def spawn(command,cwd,name,env=None):
        child=subprocess.Popen(command,cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',creationflags=flags)
        children.append(child)
        worker=threading.Thread(target=sanitized_log,args=(child.stdout,logs/(name+'.log')),daemon=True)
        threads.append(worker);worker.start()
    try:
        command=[sys.executable,str(pathlib.Path(__file__).resolve()),'--api-child']
        for root in args.workspace_root:command.extend(['--workspace-root',root])
        spawn(command,ROOT,'api')
        spawn([node,str(vite),'--host','127.0.0.1','--port','5173','--strictPort'],ROOT/'ui/web','web',frontend_environment())
        deadline=time.monotonic()+45
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        while time.monotonic()<deadline:
            if any(child.poll() is not None for child in children):raise RuntimeError('A local service exited during startup; sanitized logs: '+str(logs))
            try:
                for url in ('http://127.0.0.1:8787/api/v1/health','http://127.0.0.1:5173/'):
                    with opener.open(url,timeout=1) as response:
                        if response.status!=200:raise RuntimeError('Loopback service not ready')
                break
            except (OSError,RuntimeError):time.sleep(.25)
        else:raise RuntimeError('Local startup timed out; sanitized logs: '+str(logs))
        print('DevPilot ready: http://127.0.0.1:5173/ — sign in normally. Ctrl+C stops these services. No automatic generation.')
        while all(child.poll() is None for child in children):time.sleep(.5)
        raise RuntimeError('A local service stopped; sanitized logs: '+str(logs))
    finally:
        for child in reversed(children):
            if child.poll() is None:child.terminate()
        for child in children:
            try:child.wait(timeout=10)
            except subprocess.TimeoutExpired:raise RuntimeError('A process started here did not stop; inspect its PID '+str(child.pid)) from None
        for worker in threads:worker.join(timeout=3)

if __name__=='__main__':
    try:sys.exit(main())
    except KeyboardInterrupt:print('Stopped local services started by this console.');sys.exit(0)
    except (ValueError,RuntimeError) as exc:print('BLOCK: '+str(exc),file=sys.stderr);sys.exit(2)
