import ast
from pathlib import Path

for path in Path('src/techscout/domain').glob('*.py'):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node,ast.Import): names=[a.name for a in node.names]
        elif isinstance(node,ast.ImportFrom): names=[node.module or '']
        else: continue
        for name in names:
            if name.startswith(('fastapi','asyncpg','aio_pika','redis','techscout.adapters','techscout.api','techscout.services')):
                raise SystemExit(f'Forbidden dependency: {path} -> {name}')
print('Domain boundaries OK')
