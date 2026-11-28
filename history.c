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
}
void history_destroy(History *history){
    if(history==NULL) return;
    free(history->steps);
    free(history->changes);
    free(history->checkpoints);
    *history=(History){0};
    return;
}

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
    return 1;}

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
}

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
}

static int get_flow_type(const CPU *cpu){
    if(cpu->stat==HLT) return FLOW_HALT;
    if(cpu->stat==ADR||cpu->stat==INS) return FLOW_ERROR;
    if(cpu->icode==I_CALL) return FLOW_CALL;
    if(cpu->icode==I_RET) return FLOW_RET;
    if(cpu->icode==I_JMP&&cpu->ifun==0) return FLOW_JMP;
    if(cpu->icode==I_JMP&&cpu->ifun!=0&&cpu->cnd==1) return FLOW_JXX_TAKEN;
    if(cpu->icode==I_JMP&&cpu->ifun!=0&&cpu->cnd==0) return FLOW_JXX_NOT_TAKEN;
    return FLOW_NORMAL;
}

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
}

static int record_change(History *history, int type, int index, uint64_t old_value, uint64_t new_value){
    Change change;
    change.type=type;
    change.index=index;
    change.delta=old_value^new_value;
    return history_add_change(history,change);
}

void history_record_memory(uint64_t addr, uint8_t old_value, uint8_t new_value){
    if(active_history==NULL) return;
    if(memory_record_failed==1) return;
    if(record_change(active_history,CHANGE_MEM,(int)addr,old_value,new_value)==0){
    memory_record_failed=1;}}

int history_execute_step(History *history, CPU *cpu){
    if(history->interval==0) return 0;
    if(history==NULL||cpu==NULL||cpu->stat!=AOK) return 0;
    if(history->checkpoint_count==0) history_add_checkpoint(history,cpu,0);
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
    capture_fields(cpu,before_fields);
    active_history=history;
    memory_record_failed=0;
    cpu_step(cpu);
    active_history=NULL;
    if(memory_record_failed==1){
        history->change_count=record.change_start;return 0;
    }
    for(int i=0;i<16;i++){
    int temp;
    temp=record_change(history,CHANGE_REG,i,before_regs[i],cpu->reg[i]);
    if(temp==0){
        history->change_count=record.change_start;return 0;
    }
    }
    capture_fields(cpu,after_fields);
    for(int i=0;i<FIELD_COUNT;i++){
        int temp;
        temp=record_change(history,CHANGE_FIELD,i,before_fields[i],after_fields[i]);
        if(temp==0){
        history->change_count=record.change_start;return 0;
    }}
    record.pc_after=cpu->pc;
    record.change_count=history->change_count-record.change_start;
    if(record.pc_before>=MEM_SIZE){
    record.icode=-1;
    record.ifun=-1;}
    else{
    record.icode=cpu->icode;
    record.ifun=cpu->ifun;}
    record.flow_type=get_flow_type(cpu);
    if(history_add_step(history,record)==0){
    history->change_count=record.change_start;
    return 0;}
    if(history->step_count%history->interval==0) {
        int temp=history_add_checkpoint(history,cpu,history->step_count);
        if(!temp){
            history->step_count--;
            history->change_count=record.change_start;return 0;
        }}
    return 1;
}

