#include "history.h"
#include <assert.h>
#include <stdio.h>

static int has_change(const History *h, size_t step,
                      int type, int index, uint64_t delta)
{
    steprecord s=h->steps[step-1];
    for(size_t i=s.change_start;i<s.change_start+s.change_count;i++){
        Change c=h->changes[i];
        if(c.type==type&&c.index==index&&c.delta==delta)
            return 1;
    }
    return 0;
}

static size_t count_memory_changes(const History *h,size_t step)
{
    steprecord s=h->steps[step-1];
    size_t count=0;
    for(size_t i=s.change_start;i<s.change_start+s.change_count;i++){
        if(h->changes[i].type==CHANGE_MEM)
            count++;
    }
    return count;
}

int main(void)
{
    CPU cpu={0};
    History history;
    assert(history_init(&history,20));

    cpu.stat=AOK;
    cpu.zf=1;
    cpu.icode=I_NOP;
    cpu.rA=cpu.rB=RNONE;
    cpu.reg[RSP]=0x203;

    uint8_t program[]={
        [0]=0x30,[1]=0xf0,[2]=0x34,[3]=0x12,
        [10]=0xa0,[11]=0x0f,
        [12]=0x40,[13]=0x04,
        [22]=0xb0,[23]=0x1f,
        [24]=0x74,[25]=33,
        [33]=0x73,[34]=42,
        [42]=0x70,[43]=51,
        [51]=0x80,[52]=61,
        [60]=0x00,
        [61]=0x90
    };

    for(size_t i=0;i<sizeof(program);i++)
        cpu.memory[i]=program[i];

    int expected_flow[]={
        FLOW_NORMAL,FLOW_NORMAL,FLOW_NORMAL,
        FLOW_NORMAL,FLOW_JXX_NOT_TAKEN,
        FLOW_JXX_TAKEN,FLOW_JMP,
        FLOW_CALL,FLOW_RET,FLOW_HALT
    };

    uint64_t expected_pc[]={
        10,12,22,24,33,42,51,61,60,60
    };

    for(size_t i=0;i<10;i++){
        assert(history_execute_step(&history,&cpu));
        assert(history.steps[i].step==i+1);
        assert(history.steps[i].flow_type==expected_flow[i]);
        assert(history.steps[i].pc_after==expected_pc[i]);
    }

    assert(history.step_count==10);
    assert(cpu.stat==HLT);
    puts("PASS: Control flow tracking");

    assert(has_change(&history,1,CHANGE_REG,RAX,0x1234));
    assert(has_change(&history,1,CHANGE_FIELD,FIELD_VALE,0x1234));
    puts("PASS: Register and field delta recording");

    assert(count_memory_changes(&history,1)==0);
    assert(count_memory_changes(&history,2)==2);
    assert(has_change(&history,2,CHANGE_MEM,0x1fb,0x34));
    assert(has_change(&history,2,CHANGE_MEM,0x1fc,0x12));
    assert(count_memory_changes(&history,3)==0);
    assert(count_memory_changes(&history,8)==2);
    assert(has_change(&history,8,CHANGE_MEM,0x1fb,0x08));
    assert(has_change(&history,8,CHANGE_MEM,0x1fc,0x12));
    puts("PASS: Memory delta recording");

    cpu.stat=AOK;
    cpu.pc=MEM_SIZE;
    assert(history_execute_step(&history,&cpu));
    assert(history.steps[10].flow_type==FLOW_ERROR);
    assert(history.steps[10].icode==-1);
    assert(history.steps[10].ifun==-1);
    puts("PASS: Invalid instruction address");

    history_destroy(&history);
    assert(history.steps==NULL);
    assert(history.changes==NULL);
    assert(history.checkpoints==NULL);
    puts("PASS: History destruction");

    puts("ALL HISTORY TESTS PASSED");
    return 0;
}