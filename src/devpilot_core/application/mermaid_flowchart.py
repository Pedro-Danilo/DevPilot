"""Bounded, inert Mermaid flowchart subset for governed architectural views.
No script, HTML, styling, link, directive, or arbitrary Mermaid grammar execution.
"""
import re

NODE = r'([A-Za-z][A-Za-z0-9_]{0,31})(?:\["([^"<>\\\[\]\x00-\x1f]{1,72})"\])?'
HEADER = re.compile(r'flowchart (TB|TD|LR)')
EDGE = re.compile(NODE + r'\s*-->\s*' + NODE)
SINGLE = re.compile(NODE)


def parse_flowchart(text):
    if not isinstance(text, str) or len(text.encode('utf8')) > 8192:
        raise ValueError('MERMAID_SUBSET_SIZE')
    lines = [x.strip() for x in text.split('\n') if x.strip()]
    if not lines or not (head := HEADER.fullmatch(lines[0])) or len(lines) > 65:
        raise ValueError('MERMAID_SUBSET_HEADER')
    nodes = {}; explicit = {}; edges = []
    def node(ident, label):
        if label is not None:
            if not label.strip() or (ident in explicit and explicit[ident] != label):
                raise ValueError('MERMAID_SUBSET_LABEL')
            explicit[ident] = label
        nodes[ident] = explicit.get(ident, ident)
    for line in lines[1:]:
        if m := EDGE.fullmatch(line):
            a, al, b, bl = m.groups(); node(a, al); node(b, bl)
            if a == b or (a,b) in edges: raise ValueError('MERMAID_SUBSET_EDGE')
            edges.append((a,b))
        elif m := SINGLE.fullmatch(line): node(*m.groups())
        else: raise ValueError('MERMAID_SUBSET_STATEMENT')
    if not 2 <= len(nodes) <= 24 or not 1 <= len(edges) <= 40:
        raise ValueError('MERMAID_SUBSET_GRAPH')
    return {'direction':head[1], 'nodes':[{'id':k,'label':v} for k,v in nodes.items()], 'edges':[list(e) for e in edges]}
