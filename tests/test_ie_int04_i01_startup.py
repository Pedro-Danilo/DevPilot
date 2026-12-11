import importlib.util,os,socket,sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('i41_start_local',ROOT/'scripts/start_local.py')
startup=importlib.util.module_from_spec(spec);spec.loader.exec_module(startup)

def test_frontend_never_receives_credentials(monkeypatch):
    for name in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','DEVPILOT_API_TOKEN','UNRELATED_SECRET','VITE_PROVIDER_KEY'):
        monkeypatch.setenv(name,'fixture-only-sensitive-value')
    assert 'fixture-only-sensitive-value' not in str(startup.frontend_environment())
    assert all(k.upper() in startup.OS_ENV for k in startup.frontend_environment())

def test_busy_port_does_not_stop_foreign_service(tmp_path):
    with socket.socket() as listener:
        try:listener.bind(('127.0.0.1',8787))
        except OSError:pytest.skip('Existing API owns port; never stop it')
        listener.listen()
        with pytest.raises(ValueError,match='occupied'):startup.validate([str(tmp_path)])
        assert listener.fileno()!=-1

def test_root_must_be_explicit_absolute_and_exist():
    with pytest.raises(ValueError):startup.validate(['relative-root'])

def test_check_starts_no_service(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(sys,'argv',['start_local.py','--workspace-root',str(tmp_path),'--check'])
    def forbidden(*a,**kw):raise AssertionError('Check must not start services')
    monkeypatch.setattr(startup.subprocess,'Popen',forbidden)
    try:assert startup.main()==0
    except ValueError as e:
        if 'occupied' in str(e):pytest.skip('Port already owned; check remains fail-closed')
        raise
    assert 'PASS' in capsys.readouterr().out

def test_child_diagnostics_are_sanitized_before_disk(tmp_path,monkeypatch):
    import io
    monkeypatch.setenv('ANTHROPIC_API_KEY','fixture-credential-without-token-shape')
    stream=io.StringIO('startup failed at config\nfixture-credential-without-token-shape\nsk-proj-abcdefghijklmnopqrstuv\n')
    path=tmp_path/'api.log'
    startup.sanitized_log(stream,path)
    log=path.read_text()
    assert 'startup failed at config' in log
    assert 'fixture-credential' not in log and 'sk-proj-' not in log
    assert '[REDACTED]' in log

def test_failed_child_reports_session_log_and_stops_only_owned(tmp_path,monkeypatch,capsys):
    import subprocess
    class Child:
        stdout=None
        def poll(self):return 3
        def wait(self,timeout):return 3
    monkeypatch.setattr(sys,'argv',['start_local.py','--workspace-root',str(tmp_path)])
    monkeypatch.setattr(startup,'validate',lambda roots:('node',tmp_path/'vite.js'))
    monkeypatch.setattr(startup.subprocess,'Popen',lambda *a,**kw:Child())
    monkeypatch.setattr(startup,'sanitized_log',lambda stream,path:path.write_text('fixture startup failure'))
    with pytest.raises(RuntimeError,match='sanitized logs:'):
        startup.main()
    assert 'Diagnóstico local sanitizado:' in capsys.readouterr().out
