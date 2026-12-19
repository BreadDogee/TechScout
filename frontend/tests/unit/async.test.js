import {mount} from '@vue/test-utils';
import {describe,it,expect} from 'vitest';
import AsyncBoundary from '../../src/components/AsyncBoundary.vue';
import {validateResponse} from '../../src/api/client.js';
describe('screen states',()=>{
 it('loading',()=>expect(mount(AsyncBoundary,{props:{loading:true}}).find('[role=status]').exists()).toBe(true));
 it('empty',()=>expect(mount(AsyncBoundary,{props:{empty:true,emptyMessage:'Нет моделей'}}).text()).toContain('Нет моделей'));
 it('error',()=>expect(mount(AsyncBoundary,{props:{error:{message:'Ошибка',status:503}}}).find('[role=alert]').exists()).toBe(true));
 it('does not retry validation errors',()=>expect(mount(AsyncBoundary,{props:{error:{message:'Поля',status:422}}}).find('button').exists()).toBe(false));
 it('success slot',()=>expect(mount(AsyncBoundary,{slots:{default:'Результат'}}).text()).toContain('Результат'));
 it('broken contract',()=>expect(()=>validateResponse('Selection',{id:'a'})).toThrow());
});
