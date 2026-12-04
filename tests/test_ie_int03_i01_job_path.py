"""Focal existing-store path hardening. Does not claim worker fencing."""
import json
import pytest
from devpilot_core.application.governed_jobs import GovernedJobStore, GovernedJobConflict, GovernedJobPolicyBlock

@pytest.mark.parametrize('job_id',['../escape','..\\escape','C:\\escape','job_'+'a'*32+':stream','/tmp/escape','job_A','job_'+'a'*33])
def test_bad_job_id_never_used_as_path(tmp_path,job_id):
    store=GovernedJobStore(tmp_path)
    with pytest.raises(KeyError):store.load(job_id)
    with pytest.raises(KeyError):store.save({'job_id':job_id})
    assert not store.jobs_root.exists()

def test_identity_mismatch(tmp_path):
    store=GovernedJobStore(tmp_path); a='job_'+'a'*32; b='job_'+'b'*32
    store.save({'job_id':a}); store._job_path(a).write_text(json.dumps({'job_id':b}))
    with pytest.raises(GovernedJobConflict):store.load(a)
    with pytest.raises(GovernedJobConflict):store.list()

def test_file_symlink_block(tmp_path):
    store=GovernedJobStore(tmp_path); a='job_'+'a'*32
    store._ensure(); external=tmp_path/'external.json'; external.write_text('{}')
    try: (store.jobs_root/f'{a}.json').symlink_to(external)
    except OSError as exc:
        if __import__('os').name=='nt' and getattr(exc,'winerror',None)==1314:
            pytest.skip('IE_FILE_SYMLINK_PRIVILEGE_1314')
        raise
    with pytest.raises(GovernedJobPolicyBlock):store.load(a)
    with pytest.raises(GovernedJobPolicyBlock):store.save({'job_id':a})
    assert external.read_text()=='{}'


def test_file_reparse_metadata_block(tmp_path, monkeypatch):
    # Deterministic unit test of the actual file-level Windows attribute branch.
    # The regular file is not itself a physical reparse point.
    from pathlib import Path
    from types import SimpleNamespace
    store=GovernedJobStore(tmp_path); a='job_'+'a'*32
    store.save({'job_id':a}); path=store.jobs_root/f'{a}.json'
    original=path.read_bytes(); real=Path.lstat
    def lstat(self, *args, **kwargs):
        st=real(self,*args,**kwargs)
        if self==path:
            return SimpleNamespace(st_mode=st.st_mode,st_file_attributes=0x400)
        return st
    with monkeypatch.context() as mp:
        mp.setattr(Path,'lstat',lstat)
        with pytest.raises(GovernedJobPolicyBlock):store.load(a)
        with pytest.raises(GovernedJobPolicyBlock):store.save({'job_id':a})
    assert path.read_bytes()==original


def test_physical_directory_reparse_block(tmp_path):
    # NTFS directory junction requires no file-symlink privilege. Real OS
    # object, not mocked. On POSIX use a physical directory symlink.
    import os
    from pathlib import Path
    store=GovernedJobStore(tmp_path); a='job_'+'a'*32
    external=tmp_path/'outside';external.mkdir(); sentinel=external/f'{a}.json';sentinel.write_text('{}')
    store.jobs_root.parent.mkdir(parents=True)
    if os.name=='nt':
        import _winapi
        _winapi.CreateJunction(str(external),str(store.jobs_root))
        remove=lambda:os.rmdir(store.jobs_root)
    else:
        store.jobs_root.symlink_to(external,target_is_directory=True)
        remove=lambda:store.jobs_root.unlink()
    try:
        st=store.jobs_root.lstat()
        assert store.jobs_root.is_symlink() or getattr(st,'st_file_attributes',0)&0x400
        with pytest.raises(GovernedJobPolicyBlock):store.load(a)
        with pytest.raises(GovernedJobPolicyBlock):store.save({'job_id':a})
        assert sentinel.read_text()=='{}'
    finally:remove()
