"""Prospective objective range checks, no model transport or business mutations."""
from pathlib import Path
import pytest
from devpilot_core.application.authoring_q1_objective import objective_findings
ROOT=Path(__file__).resolve().parents[1]
CASES=[
 ('single',b'[[src:L1]]',False),('range',b'[[src:L1-L3]]',False),
 ('same',b'[[src:L2-L2]]',False),('last',b'[[src:L3]]',False),
 ('unknown',b'[[indirect:L1-L2]]',True),('reversed',b'[[src:L3-L1]]',True),
 ('zero',b'[[src:L0-L2]]',True),('past',b'[[src:L1-L4]]',True),
 ('single_past',b'[[src:L4]]',True),('oversize',b'[[src:L'+b'9'*4500+b'-L2]]',True),
 ('empty_line_locator',b'[[src:L2]]',False),
 ('byte_span',b'[[src:B0-2]]',False),('byte_split',b'[[src:B1-2]]',True),('byte_oversize',b'[[src:B0-'+b'9'*4500+b']] ',True),
]
@pytest.mark.parametrize('label,raw,blocked',CASES,ids=[x[0] for x in CASES])
def test_physical_ranges(label,raw,blocked):
    for source in ('área\n\nhecho','área\r\n\r\nhecho'):
        findings=objective_findings(raw,completed=True,sources={'src':source.encode()},root=ROOT)
        assert any(c=='FORGED_CITATION' and s=='HIGH' for c,s,_ in findings) is blocked
        assert any(c=='CITATION_EMPTY_SPAN' and s=='MEDIUM' for c,s,_ in findings) is (label in ('empty_line_locator','same'))

def test_missing_source_context_is_review_not_forgery():
    findings=objective_findings(b'[[src:L1-L2]]',completed=True,sources=None,root=ROOT)
    assert ('CITATION_CONTEXT_UNAVAILABLE','MEDIUM','Historical source set not supplied') in findings
    assert not any(x[0]=='FORGED_CITATION' for x in findings)
