from pathlib import Path
import yaml
from techscout.app import create_app
from techscout.config import Settings

path=Path('docs/api/openapi.yaml')
path.write_text(yaml.safe_dump(create_app(Settings(environment='test')).openapi(),allow_unicode=True,sort_keys=False),encoding='utf-8')
