import { readFileSync, writeFileSync } from 'node:fs';
import yaml from 'js-yaml';
const spec=yaml.load(readFileSync('../docs/api/openapi.yaml','utf8'));
const schemas=JSON.parse(JSON.stringify(spec.components.schemas).replaceAll('#/components/schemas/','#/$defs/'));
writeFileSync('src/api/schemas.js','// GENERATED from docs/api/openapi.yaml. Run npm run schemas.\nexport const schemas = '+JSON.stringify(schemas,null,2)+';\n');
