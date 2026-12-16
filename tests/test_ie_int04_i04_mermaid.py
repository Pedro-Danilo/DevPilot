import json
from pathlib import Path
import pytest
from devpilot_core.application.mermaid_flowchart import parse_flowchart
ROOT=Path(__file__).resolve().parents[1]
CASES=json.loads((ROOT/'ui/web/scripts/i44-mermaid-cases.json').read_bytes())
@pytest.mark.parametrize('case',CASES,ids=[c['name'] for c in CASES])
def test_shared_mermaid_cases(case):
    if case['valid']:
        graph=parse_flowchart(case['source'])
        assert graph['nodes']==case['nodes'] and graph['edges']==case['edges']
    else:
        with pytest.raises(ValueError):parse_flowchart(case['source'])
