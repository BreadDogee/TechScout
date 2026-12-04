import http from 'k6/http';
import {check} from 'k6';
export const options={stages:[{duration:'30s',target:5},{duration:'30s',target:20},{duration:'30s',target:50},{duration:'10s',target:0}]};
export default function(){const r=http.post(`${__ENV.BASE_URL||'http://localhost:8080'}/v1/selections`,JSON.stringify({budget_rub:30000,confirmed:true}),{headers:{'Content-Type':'application/json'}});check(r,{'created':r=>r.status===201});}
