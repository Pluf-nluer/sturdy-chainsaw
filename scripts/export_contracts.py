# SPDX-License-Identifier: AGPL-3.0-only
"""Export reproducible GraphQL SDL, complete contracts and frontend operation modules.

Run with the backend interpreter and development environment; no database or network
calls occur. Generated documents describe contracts, never delivery status or QA runs.
"""
from pathlib import Path
import inspect
import json
import os
import re
import sys
import tomllib

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
import django
django.setup()
from django.apps import apps
from graphql import (print_schema, parse, validate, get_named_type, is_leaf_type,
    is_object_type, is_input_object_type, is_non_null_type, is_enum_type, Undefined)
from graphql.utilities import ast_from_value
from graphql.language import print_ast
from apps.core.schema import schema
from apps.core.errors import MESSAGES

S=schema.graphql_schema
CHECK='--check' in sys.argv

def dump(value):return json.dumps(value,ensure_ascii=True,indent=2,default=str)
def save(path,value):
    if CHECK:
        if not path.exists() or path.read_text(encoding='utf-8')!=value:
            raise SystemExit(f'Stale generated contract: {path.relative_to(ROOT)}')
        return
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(value,encoding='utf-8')
def document(path,title,body):
    nav=Path(os.path.relpath(ROOT/'NAVIGATION.md',path.parent)).as_posix()
    save(path,f'[🧭 Navigation]({nav})\n\n# {title}\n\n{body}\n\n[🧭 Navigation]({nav})\n')
def clean(value):return str(value or '').replace('|','\\|').replace('\n',' ')
def default(arg):
    if arg.default_value is Undefined:return '—'
    tree=ast_from_value(arg.default_value,arg.type)
    return print_ast(tree) if tree else 'null'
def selection(type_,depth=0,seen=()):
    named=get_named_type(type_)
    if is_leaf_type(named):return ''
    if not is_object_type(named):return '{ __typename }'
    fields=[]
    for key,field in named.fields.items():
        if any(is_non_null_type(v.type) and v.default_value is Undefined for v in field.args.values()):continue
        if key.lower() in ('base64','imagebase64','contentbase64','bodybase64','dataurl'):continue
        t=get_named_type(field.type)
        if is_leaf_type(t):fields.append(key)
        elif (depth<3 or named.name in ('TaxedAmount','TaxedMoney','Money') or t.name in ('TaxedAmount','TaxedMoney','Money')) and t.name not in seen:fields.append(key+' '+selection(t,depth+1,seen+(named.name,)))
    return '{ '+' '.join(fields or ['__typename'])+' }'

def source(root,key,field):
    fn=field.resolve
    return inspect.getmodule(fn).__name__ if fn and inspect.getmodule(fn) else 'apps.core.schema'

def group(module,name):
    if "notifications" in module:return "Notifications"
    if any(v in module for v in ('governance','cancellation','seller_order','admin_order','commerce.order','delivery','demo_shipping')):return 'Orders'
    if any(v in module for v in ('cod_','payment','sandbox')):return 'Payments'
    if 'grading' in module or 'warehouse' in module:return 'Grading & warehouse'
    if 'auction' in module:return 'Auctions'
    if 'activity' in module or 'reporting' in module:return 'Activity & reports'
    if any(v in module for v in ('moderation','conversation','buying_request','comment')):return 'Community & support'
    if 'account' in module:return 'Accounts'
    if 'store' in module:return 'Stores'
    if 'catalog' in module:return 'Catalog'
    if 'commerce' in module:return 'Cart & checkout'
    if name in ('myShipmentRecords','adminShipmentRecords','adminShipmentOrders','refreshMySellerOrderRecord','recordMySellerOrderPreparation','adminCreateShipmentRecord','adminRecordShipmentProgress'):return 'Orders'
    if 'Auction' in name or name.startswith('auction'):return 'Auctions'
    if 'Grading' in name or name.startswith('grading'):return 'Grading & warehouse'
    return 'Platform'

all_ops=[];api_dir=ROOT/'frontend-builtin/src/api/operations'
for root,kind in ((S.query_type,'query'),(S.mutation_type,'mutation')):
    blocks=[]
    for name,field in sorted(root.fields.items()):
        args=[dict(name=k,type=str(a.type),required=is_non_null_type(a.type) and a.default_value is Undefined,
                   default=None if a.default_value is Undefined else a.default_value,hasDefault=a.default_value is not Undefined,
                   description=a.description or '',scalar=get_named_type(a.type).name,
                   json=is_input_object_type(get_named_type(a.type)) or '[' in str(a.type),
                   options=list(get_named_type(a.type).values) if is_enum_type(get_named_type(a.type)) else []) for k,a in field.args.items()]
        variables=', '.join('$'+k+': '+str(a.type) for k,a in field.args.items())
        call=', '.join(k+': $'+k for k in field.args)
        op_name=name[0].upper()+name[1:]
        query=f'{kind} {op_name}'+('('+variables+')' if variables else '')+' { '+name+('('+call+')' if call else '')+' '+selection(field.type)+' }'
        query=print_ast(parse(query))
        issues=validate(S,parse(query))
        if issues:raise ValueError((name,issues))
        module=source(root,name,field);category=group(module,name)
        metadata=dict(name=name,operationName=op_name,kind=kind,group=category,module=module,description=field.description or '',args=args,document=query)
        all_ops.append(metadata)
        # The document and request for each API operation are deliberately in one named file.
        plain={key:value for key,value in metadata.items() if key!='document'}
        save(api_dir/f'{name}.js','// Copyright (C) 2026 cxtra contributors.\n// SPDX-License-Identifier: AGPL-3.0-only\n// Generated by scripts/export_contracts.py. One operation per file.\nimport { graphql } from \'../client.js\';\n\nexport const document = /* GraphQL */ `\n'+query+'\n`;\n\nconst metadata = '+dump(plain)+';\n\nexport const operation = { ...metadata, document };\nexport const execute = variables => graphql(document, variables, operation.operationName);\n')
        rows=['| Argument | GraphQL type | req/opt/def | Default | Description |','|---|---|---|---|---|']
        for key,arg in field.args.items():rows.append(f'| `{key}` | `{arg.type}` | '+('def' if arg.default_value is not Undefined else 'req' if is_non_null_type(arg.type) else 'opt')+f' | `{clean(default(arg))}` | {clean(arg.description)} |')
        blocks.append(f'## {name}\n\n`{kind}` → `{field.type}` · resolver: `{module}`.\n\n{clean(field.description)}\n\n'+ ('\n'.join(rows) if args else 'No arguments.')+'\n\n```graphql\n'+query+'\n```')
    pre='Generated from the Python schema by `scripts/export_contracts.py`. A `!` type rejects null; req has no default, opt may be omitted, and def applies only when omitted, never when null is supplied. Domain authorization, revision and policy checks remain mandatory; see [MODULE_REFERENCE](MODULE_REFERENCE.md). Selection examples may be reduced. No mutation is executed by this exporter. Response fields do not grant write access.\n\n'
    document(ROOT/f'documents/GRAPHQL_{kind.upper()}_REFERENCE.md',f'GraphQL {kind} reference',pre+'\n\n'.join(blocks))
# Detect orphan operation files after schema changes.
for old in api_dir.glob('*.js'):
    if old.stem not in {o['name'] for o in all_ops}:
        if CHECK:raise SystemExit(f'Orphan operation module: {old.name}')
        old.unlink()
save(ROOT/'frontend-builtin/src/api/catalog.json',dump([{k:v for k,v in o.items() if k!='document'} for o in all_ops])+'\n')
save(ROOT/'documents/graphql/schema.graphql',print_schema(S)+'\n')
save(ROOT/'frontend-builtin/src/api/schema.graphql',print_schema(S)+'\n')
types=[]
for name,t in sorted(S.type_map.items()):
    if name.startswith('__') or name in ('Query','Mutation'):continue
    description=clean(t.description)
    if is_object_type(t) or is_input_object_type(t):
        rows=['| Field | Type | Default for input | Description |','|---|---|---|---|']
        for key,f in t.fields.items():rows.append(f'| `{key}` | `{f.type}` | {clean(default(f)) if is_input_object_type(t) else "—"} | {clean(f.description)} |')
        types.append(f'## {name}\n\n{description}\n\n'+'\n'.join(rows))
    elif is_enum_type(t):types.append(f'## {name}\n\n{description}\n\n'+', '.join('`'+v+'`' for v in t.values))
    else:types.append(f'## {name}\n\n{description}')
document(ROOT/'documents/GRAPHQL_TYPE_REFERENCE.md','GraphQL objects, inputs, enums and scalars','All types in the fuzzy-pancake schema, distinct from the native Saleor schema. Send ID and exact Decimal values as strings, UUID in UUID format, and DateTime as timezone-aware ISO-8601. GenericScalar/JSONString must follow the module JSON contract. GraphQL type validation does not replace domain validation.\n\n'+'\n\n'.join(types))
# Database model attributes, constraints and dedicated permissions for every local app.
models=[]
for model in sorted(apps.get_models(),key=lambda m:m._meta.label):
    if not model.__module__.startswith('apps.'):continue
    rows=['| Attribute | Storage type | null / blank | Default | Limits / choices | Relation |','|---|---|---|---|---|---|']
    for f in model._meta.fields:
        d=f.default
        if callable(d):d=getattr(d,'__name__','callable')
        elif not f.has_default():d='—'
        relation=f.remote_field.model._meta.label if f.is_relation else ''
        limits=[key+'='+str(getattr(f,key)) for key in ('max_length','max_digits','decimal_places') if getattr(f,key,None) is not None]
        if f.choices:limits.append('choices='+','.join(str(key) for key,label in f.choices))
        rows.append(f'| `{f.name}` | `{f.get_internal_type()}` | {f.null} / {f.blank} | `{clean(d)}` | {clean('; '.join(limits))} | {relation} |')
    constraints='\n'.join('- `'+c.name+'`: `'+clean(c.deconstruct()[2])+'`' for c in model._meta.constraints)
    permissions='; '.join(k+': '+v for k,v in model._meta.permissions) or 'Django model permissions only; API scope still applies.'
    models.append(f'## {model._meta.label}\n\n{clean(model.__doc__)}\n\n'+'\n'.join(rows)+f'\n\nPermissions: {permissions}\n\n'+constraints)
document(ROOT/'documents/MODEL_REFERENCE.md','Local data model reference','Storage objects are not public API contracts. Knowing a primary key grants no access. Native Saleor references are private capabilities; never write Saleor tables through the application ORM. Constraints and permissions are generated from models; deploy schema changes through migrations.\n\n'+'\n\n'.join(models))
# Environment mapping from the single configuration manifests.
env={}
for line in (ROOT/'.env.template').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key,value=line.split('=',1);env[key]=value
policy=[]
def leaves(v,path=''):
    for key,item in v.items():
        current=path+'.'+key if path else key
        if isinstance(item,dict):yield from leaves(item,current)
        else:yield current,item
for path in sorted((ROOT/'backend/config/modules').glob('*.toml')):
    data=tomllib.loads(path.read_text());rows=['| Policy key | Environment variable | Template default |','|---|---|---|']
    for key,var in leaves(data):rows.append(f'| `{key}` | `{var}` | `{clean(env.get(var,"MISSING"))}` |')
    policy.append('## '+path.stem+'\n\n'+'\n'.join(rows))
document(ROOT/'documents/POLICY_REFERENCE.md','Module policy and environment reference','Defaults below come from the template, not the running environment. The server validates types and bounds at startup in apps/core/policy.py. Never expose secrets or app tokens through publicConfig. GraphQL req/opt/default contracts are in the GraphQL references.\n\n'+'\n\n'.join(policy))
document(ROOT/'documents/ERROR_REFERENCE.md','Domain error code registry','Stable machine codes are separate from translatable messages. ERROR rejects the operation; handle WARNING according to its module. A lost network response may contain no JSON error; keep the UUID and reconcile. GraphQL errors appear in errors[].extensions; domain mutation errors appear in the operation payload errors[].\n\n| Code | Default message |\n|---|---|\n'+'\n'.join(f'| `{key.value}` | {clean(value)} |' for key,value in sorted(MESSAGES.items(),key=lambda v:v[0].value)))
# Numbered frontends share the same generated contract; --check remains read-only.
for frontend in ROOT.glob('frontend-builtin-v[0-9]*'):
    if re.fullmatch(r"frontend-builtin-v[1-9][0-9]*",frontend.name) and frontend.is_dir() and not frontend.is_symlink():
        for source in (ROOT/'frontend-builtin/src/api/operations').glob('*.js'):
            save(frontend/'src/api/operations'/source.name, source.read_text(encoding='utf-8'))
        for filename in ('registry.js', 'schema.graphql', 'catalog.json'):
            source = ROOT/'frontend-builtin/src/api'/filename
            if source.exists():
                save(frontend/'src/api'/filename, source.read_text(encoding='utf-8'))

print(f'Exported {len(all_ops)} validated operation files, schema, types, models, policy and error references.')
