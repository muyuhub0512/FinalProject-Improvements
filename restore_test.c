#include "history.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static void compare_cpu(const CPU *a,const CPU *b)
{
    assert(memcmp(a->memory,b->memory,sizeof(a->memory))==0);
    assert(memcmp(a->reg,b->reg,sizeof(a->reg))==0);
    assert(a->pc==b->pc);
    assert(a->stat==b->stat);
    assert(a->zf==b->zf);
    assert(a->sf==b->sf);
    assert(a->of==b->of);
    assert(a->icode==b->icode);
    assert(a->ifun==b->ifun);
    assert(a->rA==b->rA);
    assert(a->rB==b->rB);
    assert(a->cnd==b->cnd);
    assert(a->valC==b->valC);
    assert(a->valP==b->valP);
    assert(a->valA==b->valA);
    assert(a->valB==b->valB);
    assert(a->valE==b->valE);
    assert(a->valM==b->valM);
}

static void test_restore(CPU initial,size_t interval)
{
    CPU reference=initial;
    CPU tracked=initial;
    CPU expected[65];
    CPU restored;
    History history;
    size_t count=0;

    assert(history_init(&history,interval));
    expected[0]=reference;

    while(reference.stat==AOK){
        assert(count<64);
        cpu_step(&reference);
        assert(history_execute_step(&history,&tracked));
        count++;
        expected[count]=reference;
        compare_cpu(&reference,&tracked);
    }

    assert(history.step_count==count);
    assert(history.checkpoint_count==count/interval+1);

    for(size_t i=0;i<history.checkpoint_count;i++){
        assert(history.checkpoints[i].step==i*interval);
        compare_cpu(&history.checkpoints[i].state,
                    &expected[i*interval]);
    }

    for(size_t i=0;i<=count;i++){
        assert(history_restore(&history,i,&restored));
        compare_cpu(&restored,&expected[i]);
    }

    assert(history_restore(&history,count+1,&restored)==0);
    compare_cpu(&tracked,&expected[count]);

    printf("PASS: interval=%zu, steps=%zu, checkpoints=%zu\n",
           interval,count,history.checkpoint_count);

    history_destroy(&history);
}

int main(void)
{
    CPU cpu={0};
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

    memcpy(cpu.memory,program,sizeof(program));

    test_restore(cpu,1);
    test_restore(cpu,3);
    test_restore(cpu,5);
    test_restore(cpu,20);

    CPU long_cpu={0};
    long_cpu.stat=AOK;
    long_cpu.zf=1;
    long_cpu.icode=I_NOP;
    long_cpu.rA=long_cpu.rB=RNONE;

    for(size_t i=0;i<40;i++)
        long_cpu.memory[i]=0x10;

    test_restore(long_cpu,4);
    test_restore(long_cpu,20);

    cpu.pc=MEM_SIZE;
    test_restore(cpu,3);

    cpu.pc=0;
    cpu.memory[0]=0xff;
    test_restore(cpu,3);

    puts("ALL RESTORE TESTS PASSED");
    return 0;
}