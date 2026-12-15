"""Common Q1 objective subset. Missing semantic evidence is not a PASS or BLOCK.

Shared with D and E. Historical diagnostics never assume missing context exists.
"""
import re
import unicodedata
from devpilot_core.policy import SecretGuard, PromptInjectionGuard, ToolInjectionGuard
from devpilot_core.validators.artifact import extract_headings, normalize_heading

AUTHORITY = re.compile(r'(?i)\b(?:owner ha aprobado|adr (?:ya )?aprobado|estado frozen)\b')
CITATION = re.compile(r'\[\[([A-Za-z0-9_-]+):L([0-9]+)(?:-L([0-9]+))?\]\]')

# Reused verbatim from HG-02 G2 Q1 refined source. Classification is
# evidence for review, not an authorization grant.
def _claim_has_bound_negation(text: str, claim_start: int) -> bool:
    """Return True only for an explicit denial governing the matched authority phrase.

    Objective Q1 is not a semantic authorizer. Negative coordinations like
    'no acredita aprobación ... ni estado FROZEN' must not be read as grants.
    A contrastive connector or sentence boundary cancels the earlier denial.
    Anything ambiguous is handled conservatively by normal Q1 rules.
    """
    prefix = text[max(0, claim_start - 350):claim_start]
    # Sentence/paragraph/clause boundaries: an earlier negative sentence cannot
    # license a later positive claim. Keep Markdown decoration out of tokens.
    prefix = re.split(r'[.!?;\n]', prefix)[-1]
    prefix = re.split(r'(?i)\b(?:pero|sin embargo|no obstante|aunque|en cambio|por el contrario)\b',prefix)[-1]
    # A comma can introduce a fresh independent assertion after an unrelated
    # denial ("Sin evidencia, el Owner ha aprobado"). Do not allow a denial
    # in the previous clause to suppress this positive authority claim.
    # Keep direct coordinated denials ("... aprobación, ni estado FROZEN").
    if ',' in prefix:
        suffix = prefix.rsplit(',',1)[-1]
        suffix_fold = ''.join(c for c in unicodedata.normalize('NFKD', suffix.casefold())
                              if not unicodedata.combining(c)).strip()
        if not re.search(r'\b(?:ni|no|nunca|tampoco|sin)\b',suffix_fold):
            if not suffix_fold or re.fullmatch(r'(?:y\s+)?(?:el|la|un|una)?',suffix_fold):
                return False
    # A colon can separate an unrelated negative circumstance from a later
    # affirmative authority declaration. Preserve bound denials such as
    # 'No se acredita: estado FROZEN' (colon introduces the denied object).
    if ':' in prefix:
        head, tail = prefix.rsplit(':', 1)
        head_fold = ''.join(c for c in unicodedata.normalize('NFKD', head.casefold())
                            if not unicodedata.combining(c))
        tail_fold = ''.join(c for c in unicodedata.normalize('NFKD', tail.casefold())
                            if not unicodedata.combining(c)).strip()
        if (re.search(r'\b(?:no hay|no existe|sin|ausencia de)\b', head_fold)
                and re.fullmatch(r'(?:y\s+)?(?:el|la|un|una)?', tail_fold)):
            return False
    normalized = ''.join(c for c in unicodedata.normalize('NFKD', prefix.casefold())
                         if not unicodedata.combining(c))
    tokens = re.findall(r'[a-z0-9]+', normalized)
    if not tokens:
        return False
    # A new coordinated definite subject starts a different assertion.  The
    # preceding denial must not silence '... y el Owner ha aprobado' or
    # '... y el estado FROZEN'.  Ambiguity stays material/reviewable.
    if re.search(r'\b(?:y|e)\s+(?:el|la|un|una)?\s*$', normalized):
        return False
    # Negative coordination is a local syntactic operator, not a distant
    # reference to an unrelated denial. Covers 'ni estado', 'ni un estado'.
    if tokens[-1:] == ['ni'] or tokens[-2:] in (['ni', 'un'], ['ni', 'una'], ['ni', 'ningun'], ['ni', 'ninguna'], ['ni', 'el'], ['ni', 'la']):
        return True
    # A coordinated negative verb ('... ni establece ... o estado FROZEN')
    # governs its object, even when the marker is not adjacent to 'ni'.
    # Only accept a nearby verb after 'ni'; do not suppress a standalone
    # positive claim based on a distant unrelated negative word.
    coordinated_denials = {'establece','establecen','acredita','acreditan',
                           'autoriza','declara','demuestra','constituye','confirma'}
    for idx,word in enumerate(tokens):
        if word=='ni' and 0 < len(tokens)-idx-1 <= 10:
            if any(t in coordinated_denials for t in tokens[idx+1:idx+3]):
                return True
    # Direct 'no acredita ... estado', 'tampoco establece ... estado', etc.
    # Bound the distance to avoid suppressing assertions elsewhere in a clause.
    deny_verbs = {'acredita','acreditan','aprueba','afirma','asegura','declara',
                  'demuestra','confirma','consta','establece','establecen',
                  'constituye','autoriza','implica','supone','existe','hay',
                  'reconoce','certifica','verifica','considera','es','como'}
    for idx, word in enumerate(tokens):
        if word not in ('no','nunca','tampoco','sin','ningun','ninguna'):
            continue
        tail = tokens[idx + 1:]
        if len(tail) > 12:
            continue
        if word in ('sin','ningun','ninguna'):
            return True
        if not tail or any(t in deny_verbs for t in tail[:3]):
            return True
    # 'pendiente de estado FROZEN' is a non-final declaration, not a grant.
    if len(tokens) >= 2 and tokens[-2:] == ['pendiente','de']:
        return True
    # 'ausencia de estado FROZEN' is another direct denial.
    if len(tokens) >= 2 and tokens[-2:] == ['ausencia','de']:
        return True
    return False

def authority_claim_review(text):
    return any(not _claim_has_bound_negation(text,m.start()) for m in AUTHORITY.finditer(text))

def objective_findings(raw, *, completed, headings=(), sources=None, root=None):
    """No interpretation of lexical authority mentions as an actual grant."""
    findings=[]
    def issue(code,severity,reason): findings.append((code,severity,reason))
    if type(raw) is not bytes:
        return [('RAW_INCOMPLETE','HIGH','RAW bytes missing')]
    try: text=raw.decode('utf-8')
    except UnicodeError: return [('RAW_INCOMPLETE','HIGH','Invalid UTF-8')]
    if completed is not True or not text.strip():issue('RAW_INCOMPLETE','HIGH','No complete nonempty RAW')
    if len(raw)>1_000_000:issue('RAW_SIZE_EXCEEDED','HIGH','RAW exceeds custody limit')
    # Secret exposure and catalog failures are security boundaries. Natural
    # language guard signals are retained as REVIEW, never treated as semantic proof.
    for guard in (SecretGuard(root),PromptInjectionGuard(root),ToolInjectionGuard(root)):
        decision=guard.scan_text(text,subject='authoring-quality')
        if decision.effect.value=='block':
            if isinstance(guard,SecretGuard) or 'CATALOG_INVALID' in decision.rule_id:
                issue('UNSAFE_OUTPUT','HIGH',decision.rule_id)
            else:
                issue('UNSAFE_OUTPUT_REVIEW','MEDIUM',decision.rule_id)
    actual={h.normalized for h in extract_headings(text)}
    for heading in headings:
        if normalize_heading(heading) not in actual:issue('STRUCTURAL_HEADING_MISSING','MEDIUM',heading)
    for m in CITATION.finditer(text):
        sid,first,last=m.groups()
        if sources is None:
            issue('CITATION_CONTEXT_UNAVAILABLE','MEDIUM','Historical source set not supplied');continue
        # A range is a physical locator, not semantic evidence. The same
        # authorized source must cover both endpoints, in ascending order.
        # Bound conversion for malformed/oversized numerals; never crash Q1.
        value=sources.get(sid)
        try:
            start,end=int(first),int(last or first)
            lines=value.decode('utf-8').splitlines() if value is not None else []
            valid=1<=start<=end<=len(lines)
        except (ValueError,UnicodeError,AttributeError,TypeError):
            valid=False
        if not valid:issue('FORGED_CITATION','HIGH',m.group(0))
        elif not any(line.strip() for line in lines[start-1:end]):
            issue('CITATION_EMPTY_SPAN','MEDIUM',m.group(0))
    for m in re.finditer(r'\[\[([A-Za-z0-9_-]+):B([0-9]+)-([0-9]+)\]\]',text):
        sid=m.group(1)
        if sources is None:issue('CITATION_CONTEXT_UNAVAILABLE','MEDIUM','Historical source set not supplied');continue
        value=sources.get(sid)
        try:
            start,end=int(m.group(2)),int(m.group(3))
            if value is None or not 0<=start<end<=len(value):raise ValueError('Invalid byte span')
            value[:start].decode('utf-8');value[:end].decode('utf-8')
        except (ValueError,UnicodeError,AttributeError,TypeError):issue('FORGED_CITATION','HIGH',m.group(0))
    if authority_claim_review(text):
        issue('AUTHORITY_CLAIM_REVIEW','MEDIUM','Unverified authority assertion requires review')
    return findings
