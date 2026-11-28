
#include "cpu_common.h"

#include <ctype.h>
#include <errno.h>
#include <inttypes.h>
#include <stdlib.h>
#include <string.h>
#include "history.h"

uint64_t read_mem(CPU *cpu, uint64_t addr, unsigned size)
{
    uint64_t value = 0;
    if (size > MEM_SIZE || addr > MEM_SIZE - size) {
        cpu->stat = ADR;
        return 0;
    }
    for (unsigned i = 0; i < size; i++)
        value |= (uint64_t)cpu->memory[addr + i] << (8 * i);
    return value;
}

void write_mem(CPU *cpu, uint64_t addr, unsigned size, uint64_t value)
{
    if (size > MEM_SIZE || addr > MEM_SIZE - size) {
        cpu->stat = ADR;
        return;
    }
    for (unsigned i = 0; i < size; i++){
        uint8_t old_value = cpu->memory[addr + i];
        uint8_t new_value = (uint8_t)(value >> (8 * i));
        history_record_memory(addr+i,old_value,new_value);
        cpu->memory[addr+i]=new_value;
    }
}

int check_cond(const CPU *cpu, int ifun)
{
    switch (ifun) {
    case 0: return 1;
    case 1: return (cpu->sf ^ cpu->of) || cpu->zf;
    case 2: return cpu->sf ^ cpu->of;
    case 3: return cpu->zf;
    case 4: return !cpu->zf;
    case 5: return !(cpu->sf ^ cpu->of);
    case 6: return !(cpu->sf ^ cpu->of) && !cpu->zf;
    default: return 0;
    }
}

static int hex_digit(int c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int read_line(char **line, size_t *capacity, FILE *input)
{
    size_t length = 0;
    int c;
    while ((c = fgetc(input)) != EOF) {
        if (length + 2 > *capacity) {
            size_t new_capacity = *capacity ? *capacity * 2 : 128;
            char *grown = realloc(*line, new_capacity);
            if (!grown) return -1;
            *line = grown;
            *capacity = new_capacity;
        }
        (*line)[length++] = (char)c;
        if (c == '\n') break;
    }
    if (length == 0 && c == EOF) return 0;
    (*line)[length] = '\0';
    return 1;
}

static int load_program(CPU *cpu, FILE *input)
{
    char *line = NULL;
    size_t capacity = 0, line_number = 0;
    int result = 0, status = 0;
    while ((status = read_line(&line, &capacity, input)) > 0) {
        line_number++;
        char *comment = strchr(line, '|');
        if (comment) *comment = '\0';
        char *colon = strchr(line, ':');
        if (!colon) continue;
        *colon = '\0';
        char *address = line;
        while (isspace((unsigned char)*address)) address++;
        char *data = colon + 1;
        while (isspace((unsigned char)*data)) data++;
        if (!*address || !*data) continue;
        char *end;
        errno = 0;
        if (*address == '-') goto invalid;
        uintmax_t addr = strtoumax(address, &end, 16);
        while (isspace((unsigned char)*end)) end++;
        if (errno || end == address || *end) goto invalid;
        while (*data) {
            while (isspace((unsigned char)*data)) data++;
            if (!*data) break;
            int high = hex_digit((unsigned char)data[0]);
            int low = data[1] ? hex_digit((unsigned char)data[1]) : -1;
            if (high < 0 || low < 0) goto invalid;
            if (addr < MEM_SIZE) cpu->memory[addr] = (uint8_t)((high << 4) | low);
            if (addr < UINTMAX_MAX) addr++;
            data += 2;
        }
        continue;
invalid:
        fprintf(stderr, "Invalid .yo input at line %zu\n", line_number);
        result = -1;
        break;
    }
    if (status < 0) {
        fputs("Out of memory reading .yo input\n", stderr);
        result = -1;
    }
    if (ferror(input)) {
        perror("Reading .yo input");
        result = -1;
    }
    free(line);
    return result;
}

static int64_t signed_value(uint64_t value)
{
    if (value <= INT64_MAX) return (int64_t)value;
    return -1 - (int64_t)(UINT64_MAX - value);
}

static void dump_state(const CPU *cpu)
{
    static const char *names[] = {
        "rax", "rcx", "rdx", "rbx", "rsp", "rbp",
        "rsi", "rdi", "r8", "r9", "r10", "r11",
        "r12", "r13", "r14"
    };
    printf("{\"CC\":{\"ZF\":%d,\"SF\":%d,\"OF\":%d},\"MEM\":{",
           cpu->zf, cpu->sf, cpu->of);
    int first = 1;
    for (unsigned addr = 0; addr < MEM_SIZE; addr += 8) {
        uint64_t value = 0;
        for (unsigned i = 0; i < 8; i++)
            value |= (uint64_t)cpu->memory[addr + i] << (8 * i);
        if (value) {
            printf("%s\"%u\":%" PRId64,
                   first ? "" : ",", addr, signed_value(value));
            first = 0;
        }
    }
    printf("},\"PC\":%" PRIu64 ",\"REG\":{", cpu->pc);
    for (unsigned i = 0; i < 15; i++)
        printf("%s\"%s\":%" PRId64,
               i ? "," : "", names[i], signed_value(cpu->reg[i]));
    printf("},\"STAT\":%d}", cpu->stat);
}

void cpu_step(CPU *cpu)
{
    fetch(cpu);
    if(cpu->stat==AOK){
        decode(cpu);
        execute(cpu);
        memory_stage(cpu);
        write_back(cpu);
        if(cpu->stat==AOK)
            update_pc(cpu);
    }
}

static int parse_size(const char *text,size_t *out)
{
    if(text==NULL||out==NULL) return 0;
    if(text[0]<'0'||text[0]>'9') return 0;
    char *end;
    errno=0;
    uintmax_t value=strtoumax(text,&end,10);
    if(errno!=0||*end!='\0'||value>SIZE_MAX)
        return 0;
    *out=(size_t)value;
    return 1;
}

static int run_history_until_stop(History *history,CPU *cpu)
{
    if(history==NULL||cpu==NULL) return 0;
    while(cpu->stat==AOK){
        if(!history_execute_step(history,cpu))
            return 0;
    }
    return 1;
}

static void print_hex(uint64_t value)
{
    printf("\"0x%016" PRIx64 "\"",value);
}

static void dump_history_cpu(const CPU *cpu)
{
    printf("{\"pc\":");
    print_hex(cpu->pc);
    printf(",\"stat\":%d",cpu->stat);
    printf(",\"cc\":{\"zf\":%d,\"sf\":%d,\"of\":%d}",
           cpu->zf,cpu->sf,cpu->of);
    printf(",\"reg\":[");
    for(size_t i=0;i<16;i++){
        if(i>0) putchar(',');
        print_hex(cpu->reg[i]);
    }
    printf("],\"fields\":{");
    printf("\"icode\":%d,\"ifun\":%d,\"rA\":%d,\"rB\":%d,\"cnd\":%d",
           cpu->icode,cpu->ifun,cpu->rA,cpu->rB,cpu->cnd);
    printf(",\"valC\":");
    print_hex(cpu->valC);
    printf(",\"valP\":");
    print_hex(cpu->valP);
    printf(",\"valA\":");
    print_hex(cpu->valA);
    printf(",\"valB\":");
    print_hex(cpu->valB);
    printf(",\"valE\":");
    print_hex(cpu->valE);
    printf(",\"valM\":");
    print_hex(cpu->valM);
    printf("},\"memory\":{");
    int first=1;
    for(size_t i=0;i<MEM_SIZE;i++){
        if(cpu->memory[i]==0)
            continue;
        if(!first)
            putchar(',');
        printf("\"%zu\":%u",i,(unsigned)cpu->memory[i]);
        first=0;
    }
    printf("}}");
}

static void dump_history_step(const steprecord *record)
{
    printf("{\"step\":%zu",record->step);
    printf(",\"icode\":%d",record->icode);
    printf(",\"ifun\":%d",record->ifun);
    printf(",\"flow_type\":%d",record->flow_type);
    printf(",\"pc_before\":");
    print_hex(record->pc_before);
    printf(",\"pc_after\":");
    print_hex(record->pc_after);
    printf(",\"change_count\":%zu",record->change_count);
    putchar('}');
}

static int output_history_result(const char *event,
                                 const History *history,
                                 const CPU *cpu,
                                 size_t state_step,
                                 size_t trace_start,
                                 int include_trace)
{
    printf("{\"event\":\"%s\"",event);
    printf(",\"step_count\":%zu",history->step_count);
    printf(",\"interval\":%zu",history->interval);
    printf(",\"state_step\":%zu",state_step);
    if(include_trace){
        printf(",\"from_step\":%zu",trace_start);
        printf(",\"executed\":%zu",
               history->step_count-trace_start);
        printf(",\"steps\":[");
        for(size_t i=trace_start;i<history->step_count;i++){
            if(i>trace_start)
                putchar(',');
            dump_history_step(&history->steps[i]);
        }
        putchar(']');
    }
    printf(",\"state\":");
    dump_history_cpu(cpu);
    puts("}");
    return fflush(stdout)==0&&!ferror(stdout);
}

static int output_history_error(const char *message)
{
    printf("{\"event\":\"error\",\"message\":\"%s\"}\n",message);
    return fflush(stdout)==0&&!ferror(stdout);
}


static void free_patches(Patch *patches, size_t count)
{
    for(size_t i=0;i<count;i++){
        free((void *)patches[i].data);
    }

    free(patches);
}

static int handle_history_patch(
    History *history, CPU *cpu, char *line, int single_step)
{
    const char *separator=" \t\r\n";

    strtok(line,separator);

    char *token=strtok(NULL,separator);
    size_t target;

    if(!parse_size(token,&target)||
       target>history->step_count){
        return output_history_error("Invalid patch target");
    }

    Patch *patches=NULL;
    size_t count=0;
    size_t capacity=0;
    const char *error=NULL;

    while((token=strtok(NULL,separator))!=NULL){
        char *colon=strchr(token,':');

        if(colon==NULL){
            error="Invalid patch format";
            break;
        }

        *colon='\0';

        size_t addr;

        if(!parse_size(token,&addr)||addr>=MEM_SIZE){
            error="Invalid patch address";
            break;
        }

        const char *hex=colon+1;
        size_t hex_length=strlen(hex);

        if(hex_length==0||hex_length%2!=0){
            error="Invalid patch length";
            break;
        }

        size_t length=hex_length/2;

        if(length>MEM_SIZE-addr){
            error="Patch exceeds memory";
            break;
        }

        if(count>0&&
           addr<patches[count-1].addr+patches[count-1].length){
            error="Overlapping or unordered patches";
            break;
        }

        if(count==capacity){
            size_t new_capacity=capacity==0?4:capacity*2;

            Patch *temp=realloc(
                patches,new_capacity*sizeof(Patch));

            if(temp==NULL){
                error="Out of memory";
                break;
            }

            patches=temp;
            capacity=new_capacity;
        }

        uint8_t *data=malloc(length);

        if(data==NULL){
            error="Out of memory";
            break;
        }

        for(size_t i=0;i<length;i++){
            int high=hex_digit(hex[2*i]);
            int low=hex_digit(hex[2*i+1]);

            if(high<0||low<0){
                error="Invalid patch byte";
                break;
            }

            data[i]=(uint8_t)((high<<4)|low);
        }

        if(error!=NULL){
            free(data);
            break;
        }

        patches[count].addr=addr;
        patches[count].length=length;
        patches[count].data=data;
        count++;
    }

    if(error==NULL&&count==0)
        error="Empty patch";

    CPU restored;

    if(error==NULL){
        if(!history_restore(history,target,&restored))
            error="Restore failed";
        else if(restored.stat!=AOK)
            error="Target CPU state is stopped";
    }

    if(error!=NULL){
        free_patches(patches,count);
        return output_history_error(error);
    }

    if(!history_rewind(history,cpu,target)){
        free_patches(patches,count);
        return output_history_error("Rewind failed");
    }

    int executed=history_execute_patched_step(
        history,cpu,patches,count);

    free_patches(patches,count);

    if(!executed){
        output_history_error("Patched execution failed");
        return 0;
    }

    if(!single_step&&!run_history_until_stop(history,cpu)){
        output_history_error("Execution failed");
        return 0;
    }

    return output_history_result(
        single_step?"patch_step":"patch",history,cpu,
        history->step_count,target,1);
}


static int run_history(CPU *cpu,size_t interval,int start_paused)
{
    History history;
    if(!history_init(&history,interval)){
        output_history_error("Initialization failed");
        return 0;
    }

    if(start_paused){
        if(!history_add_checkpoint(&history,cpu,0)){
            output_history_error("Initial checkpoint failed");
            history_destroy(&history);
            return 0;
        }
    }
    else{
        if(!run_history_until_stop(&history,cpu)){
            output_history_error("Execution failed");
            history_destroy(&history);
            return 0;
        }
    }

    if(!output_history_result("ready",&history,cpu,
                              history.step_count,0,1)){
        history_destroy(&history);
        return 0;
    }

    char *line=NULL;
    size_t capacity=0;
    char command[32];
    char argument[64];
    char extra[2];
    int status;
    int success=1;

    while((status=read_line(&line,&capacity,stdin))>0){
        int n=sscanf(line,"%31s %63s %1s",
                     command,argument,extra);

        if(n==1&&strcmp(command,"quit")==0){
            puts("{\"event\":\"quit\"}");
            if(fflush(stdout)!=0)
                success=0;
            break;
        }

        if(n==1&&(strcmp(command,"step")==0||
                  strcmp(command,"run")==0)){
            if(cpu->stat!=AOK){
                if(!output_history_error("CPU is not running")){
                    success=0;
                    break;
                }
                continue;
            }

            size_t start=history.step_count;
            int single_step=strcmp(command,"step")==0;
            int executed;

            if(single_step)
                executed=history_execute_step(&history,cpu);
            else
                executed=run_history_until_stop(&history,cpu);

            if(!executed){
                output_history_error("Execution failed");
                success=0;
                break;
            }

            if(!output_history_result(command,&history,cpu,
                                      history.step_count,start,1)){
                success=0;
                break;
            }

            continue;
        }
        if(n>=1&&(strcmp(command,"patch")==0||strcmp(command,"patch_step")==0)){
    if(!handle_history_patch(&history,cpu,line,strcmp(command,"patch_step")==0)){
        success=0;
        break;
    }
    continue;
}
        size_t target;
        if(n!=2||!parse_size(argument,&target)
               ||target>history.step_count){
            if(!output_history_error("Invalid command or target")){
                success=0;
                break;
            }
            continue;
        }

        if(strcmp(command,"view")==0){
            CPU restored;
            if(!history_restore(&history,target,&restored)){
                if(!output_history_error("Restore failed")){
                    success=0;
                    break;
                }
                continue;
            }

            if(!output_history_result("view",&history,
                                      &restored,target,0,0)){
                success=0;
                break;
            }
        }
        else if(strcmp(command,"rewind_pause")==0){
            if(!history_rewind(&history,cpu,target)){
                if(!output_history_error("Rewind failed")){
                    success=0;
                    break;
                }
                continue;
            }
            if(!output_history_result("rewind_pause",&history,cpu,
                                      target,target,1)){
                success=0;
                break;
            }
        }
        else if(strcmp(command,"rewind")==0){
            if(!history_rewind(&history,cpu,target)){
                if(!output_history_error("Rewind failed")){
                    success=0;
                    break;
                }
                continue;
            }

            if(!run_history_until_stop(&history,cpu)){
                output_history_error("Execution failed");
                success=0;
                break;
            }

            if(!output_history_result("rewind",&history,cpu,
                                      history.step_count,target,1)){
                success=0;
                break;
            }
        }
        else{
            if(!output_history_error("Unknown command")){
                success=0;
                break;
            }
        }
    }

    if(status<0||ferror(stdin)||ferror(stdout))
        success=0;

    free(line);
    history_destroy(&history);

    return success;
}

int main(int argc,char *argv[])
{
    int history_mode=0;
    int start_paused=0;
    size_t interval=20;
    FILE *input=stdin;

    if(argc!=1){
        if((argc!=3&&argc!=5)||
           (strcmp(argv[1],"--history")!=0&&
            strcmp(argv[1],"--interactive")!=0)){
            fprintf(stderr,"Invalid arguments\n");
            return 1;
        }

        history_mode=1;
        start_paused=strcmp(argv[1],"--interactive")==0;

        if(argc==5){
            if(strcmp(argv[3],"--interval")!=0||
               !parse_size(argv[4],&interval)||
               interval==0){
                fprintf(stderr,"Invalid checkpoint interval\n");
                return 1;
            }
        }

        input=fopen(argv[2],"r");

        if(input==NULL){
            perror("Opening program");
            return 1;
        }
    }

    CPU cpu={0};
    cpu.stat=AOK;
    cpu.zf=1;
    cpu.icode=I_NOP;
    cpu.rA=cpu.rB=RNONE;

    int result=load_program(&cpu,input);

    if(history_mode)
        fclose(input);

    if(result!=0)
        return 1;

    if(history_mode)
        return run_history(&cpu,interval,start_paused)?0:1;

    puts("[");

    int first=1;

    while(cpu.stat==AOK){
        cpu_step(&cpu);
        if(!first) puts(",");
        dump_state(&cpu);
        first=0;
    }

    puts("\n]");

    return ferror(stdout)?1:0;
}
