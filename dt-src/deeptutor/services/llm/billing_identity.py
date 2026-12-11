"""A transport fingerprint contains no credentials or endpoint text."""
from hashlib import sha256
import json
from urllib.parse import urlsplit

from .attribution import safe_identifier


def transport_identity(config, selection=None):
    fields={k:getattr(config,k,None) for k in ['api_key','api_version','extra_headers']}
    raw=getattr(config,'effective_url',None) or getattr(config,'base_url',None) or ''
    fields['url']=str(raw).rstrip('/')
    fingerprint=sha256(json.dumps(fields,sort_keys=True,default=str).encode()).hexdigest()
    key=fields['api_key']
    result={'transport_revision':fingerprint,'credential_revision':None,'provider_id':None,'connection_revision':None,'channel':'unknown'}
    if isinstance(key,str) and key and key!='***':
        result['credential_revision']=sha256(key.encode()).hexdigest()
    try:
        url = urlsplit(raw)
        binding = getattr(config, "binding", None)
        provider_name = getattr(config, "provider_name", None)
        if (
            not raw
            and (provider_name in {"local_onnx", "os_native"} or binding in {"local_onnx", "os_native"})
            and not fields["extra_headers"]
        ):
            result["channel"] = "local"
        elif not any([url.username, url.password, url.query, url.fragment, fields["extra_headers"]]):
            if (
                binding in {"ollama", "vllm", "lm_studio", "llama_cpp"}
                and url.hostname in {"127.0.0.1", "::1", "localhost"}
                and url.scheme in {"http", "https"}
            ):
                result["channel"] = "local"
            elif url.scheme == "https" and url.port in (None, 443):
                if url.hostname == "api.siliconflow.cn" and url.path.rstrip("/") in ("", "/v1"):
                    result["channel"] = "siliconflow"
                else:
                    from deeptutor.services.provider_registry import find_by_name

                    spec = find_by_name(binding or "")
                    default = urlsplit(getattr(spec, "default_api_base", None) or "")
                    if (
                        default.scheme == "https"
                        and default.hostname == url.hostname
                        and default.path.rstrip("/") == url.path.rstrip("/")
                    ):
                        result["channel"] = spec.name
    except ValueError:
        pass
    if not result["credential_revision"]:
        if result["channel"] != "local":
            result["channel"] = "unknown"
        return result
    values=selection or {k:getattr(config,k,None) for k in ['service_name','profile_id','model_id']}
    try:
        from deeptutor.services.config.model_catalog import get_model_catalog_service
        from deeptutor.services.settings.provider_funds import load_source
        catalog=get_model_catalog_service().load()
        profile=next(p for p in catalog['services'][values['service_name']]['profiles'] if p['id']==values['profile_id'])
        model=next(m for m in profile['models'] if m['id']==values['model_id'])
        if model['model']!=getattr(config,'model',None):
            return result
        ref=model.get('provider_ref') or profile.get('provider_ref') or ({'connection_id':profile['connection_id']} if profile.get('connection_id') else {'service':values['service_name'],'profile_id':profile['id']})
        _,source,identity,revision,spec=load_source(ref)
        source_url=str(source.get('base_url') or '').rstrip('/')
        url_match=source_url==fields['url'] or (not source_url and spec['provider']==result['channel'] and result['channel']!='unknown')
        if source.get('api_key')==key and url_match and (source.get('extra_headers') or {})==(fields['extra_headers'] or {}) and (source.get('api_version') or '')==(fields['api_version'] or ''):
            result.update(provider_id=identity,connection_revision=revision)
    except (KeyError,TypeError,ValueError,StopIteration):
        pass
    return result


def safe_identity(value):
    if not isinstance(value,dict):
        return None
    result={}
    for name in ['transport_revision','credential_revision','connection_revision']:
        item=value.get(name)
        result[name]=item if isinstance(item,str) and len(item)==64 and all(c in '0123456789abcdef' for c in item) else None
    result['provider_id']=safe_identifier(value.get('provider_id'))
    from deeptutor.services.provider_registry import find_by_name

    channel = safe_identifier(value.get("channel"))
    result["channel"] = (
        channel
        if channel in {"siliconflow", "local"} or (channel and find_by_name(channel))
        else "unknown"
    )
    return result if result["transport_revision"] else None
