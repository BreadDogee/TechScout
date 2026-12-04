import {ref,shallowRef} from 'vue';
export function useAsyncState(loader){
 const loading=ref(false),error=ref(null),data=shallowRef(null);
 async function run(...args){loading.value=true;error.value=null;try{data.value=await loader(...args);return data.value;}catch(e){error.value=e;data.value=null;return null;}finally{loading.value=false;}}
 return {loading,error,data,run};
}
