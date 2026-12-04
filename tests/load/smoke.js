import http from 'k6/http';
import {check} from 'k6';
export const options={scenarios:{selection:{executor:'constant-arrival-rate',rate:5,timeUnit:'1s',duration:'30s',preAllocatedVUs:5,maxVUs:30}},thresholds:{http_req_duration:['p(95)<300'],http_req_failed:['rate==0']}};
export default function(){const r=http.post(`${__ENV.BASE_URL||'http://localhost:8080'}/v1/selections`,JSON.stringify({budget_rub:30000,confirmed:true}),{headers:{'Content-Type':'application/json'}});check(r,{'created':r=>r.status===201});}
