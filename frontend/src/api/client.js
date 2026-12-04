import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';
import { schemas } from './schemas.js';
const ajv=new Ajv2020({strict:false,allErrors:true}); addFormats(ajv);
const validators=new Map();
export function validateResponse(schema,payload){
  if(!schema) return payload;
  if(!validators.has(schema)) validators.set(schema,ajv.compile({...schemas[schema],$defs:schemas}));
  if(!validators.get(schema)(payload)) throw new Error('Ответ сервера не соответствует контракту. Сообщите администратору.');
  return payload;
}
export async function request(path,{method='GET',body,schema,token,key,timeoutMs=12000}={}){
  const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),timeoutMs);
  const headers={Accept:'application/json'};
  if(token)headers.Authorization=`Bearer ${token}`;
  if(key)headers['Idempotency-Key']=key;
  if(body && !(body instanceof FormData))headers['Content-Type']='application/json';
  try{
    const response=await fetch('/api'+path,{method,headers,body:body instanceof FormData?body:body?JSON.stringify(body):undefined,signal:controller.signal});
    const payload=await response.json().catch(()=>({}));
    if(!response.ok){const e=new Error(payload.title||'Сервис недоступен. Повторите позже.');e.status=response.status;e.requestId=payload.request_id||response.headers.get('X-Request-Id');throw e;}
    return validateResponse(schema,payload);
  }catch(e){if(e.name==='AbortError')throw new Error('Сервер не ответил вовремя. Повторите.');throw e;}
  finally{clearTimeout(timeout);}
}
