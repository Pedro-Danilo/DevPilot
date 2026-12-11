import base64,io,json,os,zipfile
from pathlib import Path
import pytest
from devpilot_core.application.historical_authoring_import import inspect_bundle
from devpilot_core.policy.authoring_budget import sha
ROOT=Path(__file__).resolve().parents[1]
def inspect(raw,**kwargs):return inspect_bundle(base64.b64encode(raw).decode(),root=ROOT,workspace_id='fixture-b',expected_workspace=kwargs.get('expected_workspace','fixture-b'))

def test_original_cor05_exact_raw_cost_and_repeated_read_only():
    folder=os.environ.get('DEVPILOT_I41_HISTORICAL_DIR')
    if not folder:pytest.skip('Original sealed COR05 supplied separately; never reconstruct it')
    original=Path(folder)/'i45_17bdc5c0_serve.zip';raw=original.read_bytes()
    assert sha(raw)=='d76e436e8ccc663bc299ae81eb3fea68fd633fa224b1e9666af54b08c4c25c6b'
    result=inspect(raw);receipt=result['receipt']
    assert receipt['candidate_bytes']==15239 and receipt['candidate_sha256']=='56ec25a19b9de3708beea7479e63379c59c1d8e5b08d671610bc508e3b28d37f'
    assert receipt['cost_usd']=='0.094539' and receipt['cost_micro_usd']==94539
    assert not receipt['ledger_write'] and not receipt['source_write'] and not receipt['owner_approved'] and receipt['new_model_calls']==0
    assert inspect(raw)==result and result['owner_review']['status']=='REVIEW_OBSERVED_NOT_APPROVED'
    with pytest.raises(ValueError,match='WORKSPACE'):inspect(raw,expected_workspace='foreign')
    # Valid ZIP with a corrupted manifested member must fail before exposing RAW.
    buf=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z,zipfile.ZipFile(buf,'w') as out:
        for name in z.namelist():out.writestr(name,z.read(name)+(b' ' if name=='E_RESULT.json' else b''))
    with pytest.raises(ValueError,match='MANIFEST_HASH'):inspect(buf.getvalue())

@pytest.mark.parametrize('name',['../E_RESULT.json','/E_RESULT.json','C:/E_RESULT.json','x\\E_RESULT.json','auth.db','unplanned.txt'])
def test_unsafe_or_unplanned_members_denied(name):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:z.writestr(name,b'{}')
    with pytest.raises(ValueError,match='PATH_OR_MEMBER'):inspect(b.getvalue())

def test_links_duplicate_and_ratio_denied():
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        link=zipfile.ZipInfo('MANIFEST.json');link.create_system=3;link.external_attr=(0o120777<<16);z.writestr(link,'elsewhere')
    with pytest.raises(ValueError,match='LINK'):inspect(b.getvalue())
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED) as z:z.writestr('RAW.txt',b'x'*200000)
    with pytest.raises(ValueError,match='RATIO'):inspect(b.getvalue())
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        z.writestr('MANIFEST.json',b'{}');z.writestr('MANIFEST.json',b'{}')
    with pytest.raises(ValueError,match='PATH_OR_MEMBER'):inspect(b.getvalue())
