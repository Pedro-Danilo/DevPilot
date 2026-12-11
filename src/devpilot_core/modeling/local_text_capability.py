"""Installed metadata/canonical capability gates, independent of global routing."""
from .catalog import ModelCapabilityCatalog,ModelCapabilityCatalogError
from .ollama_adapter import OllamaAdapter

def require_text_capability(root,config,model):
    try:
        row=next((m for m in ModelCapabilityCatalog(root).payload['models'] if m['model_id']==model),{})
    except ModelCapabilityCatalogError:row={}
    known=row.get('capabilities',{}).get('text_generation')
    if known=='unsupported':raise ValueError('LOCAL_MODEL_TEXT_GENERATION_UNSUPPORTED')
    try:observed=OllamaAdapter(config,timeout_seconds=1.0,max_response_bytes=262144).model_capabilities(model)
    except (ValueError,OSError,TimeoutError):observed=[]
    if observed and 'completion' not in observed:raise ValueError('LOCAL_MODEL_TEXT_GENERATION_UNSUPPORTED')
    if not observed and known!='supported':raise ValueError('LOCAL_MODEL_TEXT_CAPABILITY_UNCONFIRMED')
