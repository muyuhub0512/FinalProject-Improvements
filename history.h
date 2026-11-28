#include <stddef.h>
#include "cpu_common.h"
#ifndef HISTORY_H
#define HISTORY_H
enum{CHANGE_REG,CHANGE_MEM,CHANGE_FIELD};
enum{FIELD_STAT,FIELD_ZF,FIELD_SF,FIELD_OF,FIELD_ICODE,FIELD_IFUN,FIELD_RA,FIELD_RB,FIELD_CND,FIELD_VALC,FIELD_VALP,FIELD_VALA,FIELD_VALB,FIELD_VALE,FIELD_VALM,FIELD_COUNT};
enum{FLOW_NORMAL,FLOW_JMP,FLOW_JXX_TAKEN,FLOW_JXX_NOT_TAKEN,FLOW_CALL,FLOW_RET,FLOW_HALT,FLOW_ERROR};
typedef struct{
    int type;//数据类别
    int index;//具体位置
    uint64_t delta;//异或增量
}Change;//变化
typedef struct{
    uint64_t addr;
    size_t length;
    const uint8_t *data;
}Patch;
typedef struct{
    int icode;
    int ifun;
    int flow_type;
    size_t step;
    uint64_t pc_before;
    uint64_t pc_after;
    size_t change_start;//增量记录起始下标
    size_t change_count;//增量记录数量
}steprecord;//单步运行记录
typedef struct{
    size_t step;
    CPU state;
}checkpoint;//检查点
typedef struct{
    steprecord* steps;
    size_t step_count;
    size_t step_capacity;
    Change* changes;
    size_t change_count;
    size_t change_capacity;
    checkpoint* checkpoints;
    size_t checkpoint_count;
    size_t checkpoint_capacity;
    size_t interval;//检查点间隔
}History;


int history_init(History *history, size_t interval);
void history_destroy(History *history);
int history_add_change(History *history, Change change);
int history_add_step(History *history, steprecord step);
int history_add_checkpoint(History *history, const CPU *cpu, size_t step);
void history_record_memory(uint64_t addr, uint8_t old_value, uint8_t new_value);
int history_execute_step(History *history, CPU *cpu);
int history_execute_patched_step(History *history, CPU *cpu,const Patch *patches, size_t patch_count);
int history_restore(const History *history,size_t target,CPU *out);
int history_rewind(History *history,CPU *cpu,size_t target);

#endif

