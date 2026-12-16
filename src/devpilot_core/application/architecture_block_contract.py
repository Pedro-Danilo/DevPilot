"""I04 staging-only architecture contracts, no publication or model authority.

A structural precheck cannot assert semantic completeness, valid Mermaid grammar,
or an Owner technology decision. Projections preserve exact source bytes.
"""
from __future__ import annotations
import re
import json
from pathlib import Path
from devpilot_core.policy.authoring_budget import sha, digest, require, canonical
from .mermaid_flowchart import parse_flowchart

_FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
_ADR = re.compile(r'^### (ADR-[0-9]{3,5}) [—-] (.+)$')
_ADR_FIELDS = ('Contexto', 'Drivers', 'Alternativas', 'Propuesta', 'Consecuencias adversas', 'Reversibilidad', 'Verificación')


def diagram_structure(raw: bytes) -> dict:
    """Locate closed Mermaid fences, never execute markup. No grammar claim."""
    text=raw.decode('utf8'); active=None; diagrams=[]; findings=[]; section=''; lines=text.splitlines(keepends=True);offset=0
    for lineno,line in enumerate(lines,1):
        content=line.rstrip('\r\n'); match=_FENCE.fullmatch(content)
        if active:
            fence,lang,start,first,heading=active
            if match and match[1][0]==fence[0] and len(match[1])>=len(fence) and not match[2].strip():
                if lang=='mermaid':
                    body=raw[start:offset]; body_text=body.decode('utf8');
                    if not body_text.strip():findings.append('MERMAID_EMPTY')
                    if re.search(r'(?im)^\s*(?:click\s|%%\{|<\s*/?script\b)',body_text):findings.append('MERMAID_UNSAFE_DIRECTIVE')
                    try: graph = parse_flowchart(body_text)
                    except ValueError as exc: findings.append(str(exc)); graph = None
                    diagrams.append({'subset_verified':graph is not None,'section':heading,'start_line':first,'end_line':lineno,'body_sha256':sha(body),'body_bytes':len(body)})
                active=None
        elif match:
            active=(match[1],match[2].strip().casefold(),offset+len(line.encode('utf8')),lineno,section)
        elif re.match(r'^#{1,6}\s',content):section=content
        offset+=len(line.encode('utf8'))
    if active and active[1]=='mermaid':findings.append('MERMAID_UNCLOSED')
    levels={level for item in diagrams for level in ('C1','C2') if re.search(r'\b'+level+r'\b',item['section'],re.I)}
    if not {'C1','C2'}<=levels or len(diagrams)<2:findings.append('ARCHITECTURE_C1_C2_MISSING')
    if len({d['body_sha256'] for d in diagrams})!=len(diagrams):findings.append('MERMAID_DUPLICATE_BODY')
    return {'status':'BLOCK' if findings else 'STRUCTURE_ONLY_PASS','findings':sorted(set(findings)),'diagrams':diagrams,'grammar_verified':False,'supported_subset_verified':bool(diagrams) and not findings,'render_verified':False,'source_write':False}


def proposal_index(raw: bytes) -> dict:
    """Parse only a preregistered Markdown contract, not arbitrary ADR prose.
    Every record must explicitly be pending; cannot grant business approval.
    """
    text=raw.decode('utf8'); lines=text.splitlines(keepends=True); entries=[]; active=None; fence=None; pos=0
    for line in lines:
        value=line.rstrip('\r\n'); m=_FENCE.fullmatch(value)
        if fence:
            if m and m[1][0]==fence[0] and len(m[1])>=len(fence) and not m[2].strip():fence=None
        elif m:fence=m[1]
        else:
            match=_ADR.fullmatch(value)
            if match or (active and re.match(r'^#{1,3}\s',value)):
                if active:entries.append((*active,pos));active=None
                if match:active=(match[1],match[2],pos)
        pos+=len(line.encode('utf8'))
    if active:entries.append((*active,pos))
    require(fence is None,'I04_ADR_UNCLOSED_FENCE')
    require(bool(entries) and len(entries)<=64,'I04_ADR_RECORDS_REQUIRED')
    seen=set();out=[]
    for ident,title,start,end in entries:
        require(ident not in seen,'I04_ADR_DUPLICATE');seen.add(ident)
        require(0<len(title.encode('utf8'))<=240,'I04_ADR_TITLE_INVALID')
        body=raw[start:end]; body_text=body.decode('utf8')
        # Metadata is explicit. The parser never treats 'FROZEN' as an approved decision.
        status=re.findall(r'^\*\*Estado:\*\*\s*(.*?)\s*$',body_text,re.M|re.I)
        require(len(status)==1 and status[0].casefold()=='propuesta pendiente de owner','I04_ADR_DECISION_STATE')
        for name in _ADR_FIELDS:
            require(re.search(r'^\*\*'+re.escape(name)+r':\*\*[ \t]+\S',body_text,re.M|re.I) is not None,'I04_ADR_FIELD_MISSING: '+name)
        out.append({'adr_id':ident,'title':title,'byte_start':start,'byte_end':end,'raw_sha256':sha(body),'status':'PROPOSED_PENDING_OWNER'})
    return {'schema':'IE-I04-ADR-PROPOSAL-INDEX/1','index_sha256':sha(raw),'entries':out,'decision_approved':False,'source_write':False}


def contract_findings(artifact_type,raw):
    if artifact_type=='architecture-document':return diagram_structure(raw)['findings']
    if artifact_type=='adr-index':
        try:proposal_index(raw)
        except (ValueError,UnicodeError) as exc:return [str(exc).split(':')[0]]
    return []


def proposal_companion_plan(index_raw: bytes, *, architecture_sha256: str, technology_sha256: str, index_approval_id: str) -> dict:
    """Read-only exact projection for a future approval-bound writer.

    A freeze approval for the index is not approval of a technology decision.
    No new file, no approval request, no standalone ADR authority is granted.
    """
    require(all(re.fullmatch(r'[0-9a-f]{64}',v) for v in (architecture_sha256,technology_sha256)),'I04_ADR_SOURCE_PIN')
    require(bool(re.fullmatch(r'APPROVAL-[A-Z0-9]+',index_approval_id)),'I04_ADR_INDEX_APPROVAL_PIN')
    idx=proposal_index(index_raw);rows=[]
    for entry in idx['entries']:
        original=index_raw[entry['byte_start']:entry['byte_end']]
        require(sha(original)==entry['raw_sha256'],'I04_ADR_RAW_DRIFT')
        # Fixed safe filename; no user-controlled pathname and no approval inference.
        prefix=f'<!-- I04 proposal; index {idx["index_sha256"]}; decision not approved -->\n'
        suffix=f'\n## Proveniencia de propuesta\n\n- Architecture SHA-256: `{architecture_sha256}`.\n- Technology Options SHA-256: `{technology_sha256}`.\n- ADR Index SHA-256: `{idx["index_sha256"]}`.\n- Aprobación documental del índice: `{index_approval_id}` (no aprueba la decisión).\n'
        output=prefix.encode()+original+suffix.encode()
        rows.append({**entry,'relative_path':'docs/02_architecture/adrs/'+entry['adr_id']+'-proposal.md','content':output.decode('utf8'),'proposed_sha256':sha(output)})
    core={'schema':'IE-I04-ADR-PROPOSAL-PLAN/1','architecture_sha256':architecture_sha256,'technology_sha256':technology_sha256,'index_sha256':idx['index_sha256'],'index_approval_id':index_approval_id,'changes':rows,'requires_separate_apply_approval':True,'source_write':False,'decision_approved':False}
    return {**core,'plan_sha256':digest(core)}
