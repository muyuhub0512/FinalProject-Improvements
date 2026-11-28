#include <stddef.h>
#include <stdlib.h>
#include "cpu_common.h"
#include "history.h"
static History *active_history=NULL;
static int memory_record_failed=0;

int history_init(History *history, size_t interval){
    if (history==NULL) return 0;
    *history = (History){0};
    if(interval==0) return 0;
    history->interval=interval;
    return 1;
}//初始化
void history_destroy(History *history){
    if(history==NULL) return;
    free(history->steps);
    free(history->changes);
    free(history->checkpoints);
    *history=(History){0};
    return;
}//销毁

int history_add_change(History *history, Change change)
{
    if(history == NULL) return 0;
    if(change.delta == 0) return 1;
    if(history->change_count == history->change_capacity){
        size_t new_capacity;
        if(history->change_capacity == 0)
            new_capacity = 32;
        else new_capacity = history->change_capacity * 2;
        Change *temp = realloc(history->changes, new_capacity * sizeof(change));
        if(temp == NULL) return 0;
        history->changes = temp;
        history->change_capacity = new_capacity;
    }
    history->changes[history->change_count] = change;
    history->change_count++;
    return 1;}//增加change

int history_add_step(History *history, steprecord step){
    if(history==NULL) return 0;
    if(history->step_count==history->step_capacity){
        size_t new_capacity;
        if(history->step_capacity==0) new_capacity=16;
        else new_capacity=history->step_capacity*2;
        steprecord* temp=realloc(history->steps,new_capacity*sizeof(steprecord));
        if(temp==NULL) return 0;
        history->steps=temp;
        history->step_capacity=new_capacity;
    }
    history->steps[history->step_count]=step;
    history->step_count++;
    return 1;
}//增加step

int history_add_checkpoint(History *history, const CPU *cpu, size_t step){
    if(history==NULL) return 0;
    if(cpu==NULL) return 0;
    if(history->checkpoint_count==history->checkpoint_capacity){
        size_t new_capacity;
        if(history->checkpoint_capacity==0) new_capacity=1;
        else new_capacity=history->checkpoint_capacity*2;
        checkpoint*temp =realloc(history->checkpoints,new_capacity*sizeof(checkpoint));
        if(temp==NULL) return 0;
        history->checkpoints=temp;
        history->checkpoint_capacity=new_capacity;
    }
    history->checkpoints[history->checkpoint_count].state=*cpu;
    history->checkpoints[history->checkpoint_count].step=step;
    history->checkpoint_count++;
    return 1;
}//增加检查点

static int get_flow_type(const CPU *cpu){
    if(cpu->stat==HLT) return FLOW_HALT;
    if(cpu->stat==ADR||cpu->stat==INS) return FLOW_ERROR;
    if(cpu->icode==I_CALL) return FLOW_CALL;
    if(cpu->icode==I_RET) return FLOW_RET;
    if(cpu->icode==I_JMP&&cpu->ifun==0) return FLOW_JMP;
    if(cpu->icode==I_JMP&&cpu->ifun!=0&&cpu->cnd==1) return FLOW_JXX_TAKEN;
    if(cpu->icode==I_JMP&&cpu->ifun!=0&&cpu->cnd==0) return FLOW_JXX_NOT_TAKEN;
    return FLOW_NORMAL;
}//获取flow_type

static void capture_fields(const CPU *cpu, uint64_t fields[])
{
    fields[FIELD_STAT]=cpu->stat;
    fields[FIELD_ZF]=cpu->zf;
    fields[FIELD_SF]=cpu->sf;
    fields[FIELD_OF]=cpu->of;
    fields[FIELD_ICODE]=cpu->icode;
    fields[FIELD_IFUN]=cpu->ifun;
    fields[FIELD_RA]=cpu->rA;
    fields[FIELD_RB]=cpu->rB;
    fields[FIELD_CND]=cpu->cnd;
    fields[FIELD_VALC]=cpu->valC;
    fields[FIELD_VALP]=cpu->valP;
    fields[FIELD_VALA]=cpu->valA;
    fields[FIELD_VALB]=cpu->valB;
    fields[FIELD_VALE]=cpu->valE;
    fields[FIELD_VALM]=cpu->valM;
}//把fields类型变为一个数组

static int record_change(History *history, int type, int index, uint64_t old_value, uint64_t new_value){
    Change change;
    change.type=type;
    change.index=index;
    change.delta=old_value^new_value;
    return history_add_change(history,change);
}//记录变化（增量）

void history_record_memory(uint64_t addr, uint8_t old_value, uint8_t new_value){
    if(active_history==NULL) return;
    if(memory_record_failed==1) return;
    if(record_change(active_history,CHANGE_MEM,(int)addr,old_value,new_value)==0){
    memory_record_failed=1;}}//记录内存变化


static int history_execute_step_internal(
    History *history, CPU *cpu,
    const Patch *patches, size_t patch_count)
{
    if(history==NULL||cpu==NULL||cpu->stat!=AOK)
        return 0;
    if(history->interval==0)
        return 0;//参数合法性检查
    if(patch_count>0&&patches==NULL)
        return 0;
    for(size_t i=0;i<patch_count;i++){
        if(patches[i].data==NULL||
           patches[i].length==0||
           patches[i].addr>=MEM_SIZE||
           patches[i].length>MEM_SIZE-patches[i].addr)
            return 0;
    }//检查所有待修改内存区间的合法性
    if(history->checkpoint_count==0){
        if(!history_add_checkpoint(history,cpu,0))
            return 0;
    }//保存初始检查点
    steprecord record={0};
    record.step=history->step_count+1;
    record.pc_before=cpu->pc;
    record.change_start=history->change_count;
    uint64_t before_regs[16];
    uint64_t before_fields[FIELD_COUNT];
    uint64_t after_fields[FIELD_COUNT];
    for(int i=0;i<16;i++){
        before_regs[i]=cpu->reg[i];
    }
    capture_fields(cpu,before_fields);//保存指令执行前状态
    active_history=history;
    memory_record_failed=0;//开启内存增量记录
    for(size_t i=0;i<patch_count&&!memory_record_failed;i++){
        for(size_t j=0;j<patches[i].length&&!memory_record_failed;j++){
            write_mem(cpu,patches[i].addr+j,1,
                      patches[i].data[j]);
        }
    }//遍历待修改内存区间，写入新机器码并记录内存增量
    if(!memory_record_failed)
        cpu_step(cpu);//执行指令并捕获内存增量（写在write函数内部）

    active_history=NULL;//关闭内存增量记录
    if(memory_record_failed){
        history->change_count=record.change_start;
        return 0;
    }//记录失败时撤销本步已存储的增量
    for(int i=0;i<16;i++){
        if(!record_change(history,CHANGE_REG,i,
                          before_regs[i],cpu->reg[i])){
            history->change_count=record.change_start;
            return 0;
        }
    }
    capture_fields(cpu,after_fields);
    for(int i=0;i<FIELD_COUNT;i++){
        if(!record_change(history,CHANGE_FIELD,i,
                          before_fields[i],after_fields[i])){
            history->change_count=record.change_start;
            return 0;
        }
    }//计算并保存单步非内存增量
    record.pc_after=cpu->pc;
    record.change_count=history->change_count-record.change_start;
    if(record.pc_before>=MEM_SIZE){
        record.icode=-1;
        record.ifun=-1;
    }
    else{
        record.icode=cpu->icode;
        record.ifun=cpu->ifun;
    }
    record.flow_type=get_flow_type(cpu);
    if(!history_add_step(history,record)){
        history->change_count=record.change_start;
        return 0;
    }//完善并提交单步执行记录

    if(history->step_count%history->interval==0){
        if(!history_add_checkpoint(history,cpu,
                                   history->step_count)){
            history->step_count--;
            history->change_count=record.change_start;
            return 0;
        }
    }//周期性检查点

    return 1;
}//单步执行与增量记录的通用函数

int history_execute_step(History *history, CPU *cpu)
{
    return history_execute_step_internal(
        history,cpu,NULL,0);
}//普通单步执行，不修改程序机器码

int history_execute_patched_step(
    History *history, CPU *cpu,
    const Patch *patches, size_t patch_count)
{
    if(patches==NULL||patch_count==0)
        return 0;//修改参数合法性检查
    return history_execute_step_internal(
        history,cpu,patches,patch_count);
}//修改程序机器码后单步执行


static void apply_field_change(CPU *cpu,int index,uint64_t delta)
{
    switch(index){
        case FIELD_STAT: cpu->stat^=(int)delta;break;
        case FIELD_ZF: cpu->zf^=(int)delta;break;
        case FIELD_SF: cpu->sf^=(int)delta;break;
        case FIELD_OF: cpu->of^=(int)delta;break;
        case FIELD_ICODE: cpu->icode^=(int)delta;break;
        case FIELD_IFUN: cpu->ifun^=(int)delta;break;
        case FIELD_RA: cpu->rA^=(int)delta;break;
        case FIELD_RB: cpu->rB^=(int)delta;break;
        case FIELD_CND: cpu->cnd^=(int)delta;break;
        case FIELD_VALC: cpu->valC^=delta;break;
        case FIELD_VALP: cpu->valP^=delta;break;
        case FIELD_VALA: cpu->valA^=delta;break;
        case FIELD_VALB: cpu->valB^=delta;break;
        case FIELD_VALE: cpu->valE^=delta;break;
        case FIELD_VALM: cpu->valM^=delta;break;
    }
}

static void apply_change(CPU *cpu,Change change){
    switch(change.type){
        case(CHANGE_REG):cpu->reg[change.index]^=change.delta;break;
        case(CHANGE_MEM):cpu->memory[change.index]^=change.delta;break;
        case(CHANGE_FIELD):apply_field_change(cpu,change.index,change.delta);break;
    }}//恢复一条change记录

int history_restore(const History *history,size_t target,CPU *out){
    if(history==NULL||out==NULL||target>history->step_count||history->checkpoint_count==0||history->interval==0) return 0;
    size_t checkpoint_index=target/history->interval;
    CPU restored=history->checkpoints[checkpoint_index].state;
    size_t start=history->checkpoints[checkpoint_index].step;
    for(size_t i=start;i<target;i++){
        steprecord record=history->steps[i];
        for(size_t k=0;k<record.change_count;k++){
            apply_change(&restored,history->changes[record.change_start+k]);
        }
        restored.pc=record.pc_after;
    }
    *out=restored;
    return 1;
}//任意历史时刻的cpu状态恢复

static int history_truncate(History *history,size_t target){
    if(history==0||target>history->step_count||history->interval==0||history->checkpoint_count==0) return 0;
    if(target==0) history->change_count=0;
    else history->change_count=history->steps[target-1].change_start+history->steps[target-1].change_count;
    history->step_count=target;
    history->checkpoint_count=target/history->interval+1;
    return 1;
}//history截断

int history_rewind(History *history,CPU *cpu,size_t target){
    if(history==NULL||cpu==NULL) return 0;
    CPU restored;
    if(!history_restore(history,target,&restored)) return 0;
    if(!history_truncate(history,target)) return 0;
    *cpu=restored;
    return 1;
}//将cpu恢复至任意时刻

