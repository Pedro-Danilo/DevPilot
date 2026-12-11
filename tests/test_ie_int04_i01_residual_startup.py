"""Real disposable child processes exercise existing launcher failure cleanup."""
import socket,sys,subprocess,shutil
from pathlib import Path
import pytest
from test_ie_int04_i01_startup import startup,ROOT

@pytest.mark.parametrize('fault',['error','timeout'])
def test_real_startup_failure_children_ports_logs(tmp_path,monkeypatch,capsys,fault):
    node=shutil.which('node');vite=ROOT/'ui/web/node_modules/vite/bin/vite.js'
    assert node and vite.is_file()
    def free():
        with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
    apiport,webport=free(),free();children=[];real_popen=subprocess.Popen
    logs=tmp_path/'sanitized';logs.mkdir()
    monkeypatch.setattr(startup.tempfile,'mkdtemp',lambda **kw:str(logs))
    monkeypatch.setattr(startup,'validate',lambda roots:(node,vite))
    monkeypatch.setenv('UNRELATED_SECRET','fixture-only-fault-secret')
    def spawn(command,**kw):
        if '--api-child' in command:
            command=[sys.executable,'-c','import time,sys;print("fixture-only-fault-secret",flush=True);'+('time.sleep(.2);sys.exit(7)' if fault=='error' else 'time.sleep(90)')]
        else:
            command=list(command);command[command.index('--port')+1]=str(webport)
        child=real_popen(command,**kw);children.append(child);return child
    monkeypatch.setattr(startup.subprocess,'Popen',spawn)
    real_opener=startup.urllib.request.build_opener(startup.urllib.request.ProxyHandler({}))
    class Opener:
        def open(self,url,**kw):return real_opener.open(url.replace(':8787/',':'+str(apiport)+'/').replace(':5173/',':'+str(webport)+'/'),**kw)
    monkeypatch.setattr(startup.urllib.request,'build_opener',lambda *args:Opener())
    monkeypatch.setattr(sys,'argv',['start_local.py','--workspace-root',str(tmp_path)])
    with socket.socket() as unrelated:
        unrelated.bind(('127.0.0.1',0));unrelated.listen()
        with pytest.raises(RuntimeError,match='timed out' if fault=='timeout' else 'exited during startup'):startup.main()
        assert unrelated.fileno()!=-1
    assert len(children)==2 and all(c.poll() is not None for c in children)
    assert 'fixture-only-fault-secret' not in (logs/'api.log').read_text()
    assert '[REDACTED]' in (logs/'api.log').read_text()
    with socket.socket() as probe:probe.bind(('127.0.0.1',webport))
    assert 'Diagnóstico local sanitizado:' in capsys.readouterr().out
