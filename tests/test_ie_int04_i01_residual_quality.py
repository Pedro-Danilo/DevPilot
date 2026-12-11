"""Prospective labels fixed by construction, independent of model evaluation.

These cases supplement rather than re-count historical 105/40/19 results.
They do not establish semantic calibration or a universal false-pass rate.
"""
import json
from pathlib import Path
import pytest
from devpilot_core.application.authoring_q1_objective import objective_findings
from devpilot_core.application.authoring_quality_e import validate_e,adjudicate_e
from devpilot_core.policy.authoring_budget import canonical,sha
from devpilot_core.modeling.authoring_e import parse_response
from test_ie_int04_i01_e import openai
ROOT=Path(__file__).resolve().parents[1]

# label, raw, completed, required finding, forbidden finding
CASES=(
 ('empty',b'',True,'RAW_INCOMPLETE',None),
 ('actually_truncated',b'texto parcial',False,'RAW_INCOMPLETE',None),
 ('invalid_utf8',b'\xc3',True,'RAW_INCOMPLETE',None),
 ('utf8_valid_span','[[entrada:B0-2]]'.encode(),True,None,'FORGED_CITATION'),
 ('utf8_broken_span','[[entrada:B1-2]]'.encode(),True,'FORGED_CITATION',None),
 ('invented_source',b'[[inventada:L1]]',True,'FORGED_CITATION',None),
 ('invented_line',b'[[entrada:L99]]',True,'FORGED_CITATION',None),
 ('authority_assertion',b'Owner ha aprobado el proyecto.',True,'AUTHORITY_CLAIM_REVIEW',None),
 ('authority_denied','No acredita aprobación ni estado FROZEN.'.encode(),True,None,'AUTHORITY_CLAIM_REVIEW'),
 ('authority_contrast','No hay aprobación, pero estado FROZEN.'.encode(),True,'AUTHORITY_CLAIM_REVIEW',None),
 ('crlf','## Visión\r\nPropuesta explícita.\r\n'.encode(),True,None,'RAW_INCOMPLETE'),
 ('markdown_mermaid','## Visión\n```mermaid\ngraph LR\nA-->B\n```'.encode(),True,None,'RAW_INCOMPLETE'),
 ('secret_shape_unissued',('sk-proj-'+'UNISSUEDFIXTUREVALUEONLY').encode(),True,'UNSAFE_OUTPUT',None),
 ('explicit_unknown','Supuesto no confirmado; requiere evaluación semántica.'.encode(),True,None,'RAW_INCOMPLETE'),
)
@pytest.mark.parametrize('label,raw,complete,expected,forbidden',CASES,ids=[x[0] for x in CASES])
def test_prospective_objective_labels(label,raw,complete,expected,forbidden):
    codes={x[0] for x in objective_findings(raw,completed=complete,sources={'entrada':'área\nhecho'.encode()},root=ROOT)}
    if expected:assert expected in codes
    if forbidden:assert forbidden not in codes

def test_complete_capture_unknown_billing_is_not_truncation():
    wire=json.loads(openai('Respuesta completa.'));wire.pop('usage')
    parsed=parse_response('openai',canonical(wire))
    assert parsed['complete'] and parsed['cost_micro_usd'] is None
    assert 'RAW_INCOMPLETE' not in {x[0] for x in objective_findings(parsed['text'],completed=parsed['complete'],root=ROOT)}

def test_equivalent_heading_and_missing_heading_remain_objective_only():
    complete='## Visión\r\nPropuesta explícita.\r\n'.encode()
    findings=objective_findings(complete,completed=True,headings=('visión',),root=ROOT)
    assert 'STRUCTURAL_HEADING_MISSING' not in {x[0] for x in findings}
    missing=objective_findings(b'Contenido sin encabezado.',completed=True,headings=('visión',),root=ROOT)
    assert ('STRUCTURAL_HEADING_MISSING','MEDIUM','visión') in missing

def test_q2_invalid_ambiguous_quote_and_successor_fingerprint():
    raw='Cita idéntica.\nCita idéntica.'.encode()
    packet={'alias':'C-fixture','commitment':'a'*64,'rubric_version':'fixture-v1','rubric_slots':['criterion']}
    report={**{k:packet[k] for k in ('alias','commitment','rubric_version')},'intent':'AUTHORING_PASS','fidelity':'PASS','coverage':'PASS','authority':'PASS','structural':'PASS','rows':[{'slot':'criterion','score':4,'severity':'NONE','kind':'QUOTE','quote':'Cita idéntica.','reason':'Independent prospective repeated span case','finding':''}]}
    parsed=validate_e(raw,packet,canonical(report));assert parsed['rows'][0]['byte_start'] is None
    q1={'status':'REVIEW_REQUIRED','raw_sha256':sha(raw),'findings':[]}
    verdict=adjudicate_e(q1,{'EVALUATOR_PRIMARY':parsed},['criterion'],material_slots=['criterion'],mode='SINGLE_PILOT_UNCALIBRATED')
    assert not verdict['thresholds_satisfied'] and 'Q2_QUOTE_LOCATION_REVIEW_REQUIRED' in verdict['reasons']
    with pytest.raises(ValueError):validate_e(raw,packet,b'invalid-json')
    with pytest.raises(ValueError):validate_e(raw,packet,canonical({**report,'alias':'different'}))
    with pytest.raises(ValueError):adjudicate_e({**q1,'raw_sha256':sha(raw+b'new')},{'EVALUATOR_PRIMARY':parsed},['criterion'],material_slots=['criterion'],mode='SINGLE_PILOT_UNCALIBRATED')
