.section .rodata
        .balign 4
jt:     .long case0, case1, case2, case3

.text
.globl main

fn_inc:
    incl %eax
    ret

fn_dbl:
    addl %eax, %eax
    ret

main:
    movl  $3, %eax
    movl  $fn_inc, %ecx
    call  *%ecx

    pushl $fn_dbl
    call  *(%esp)
    addl  $4, %esp

    movl  $2, %eax
    cmpl  $3, %eax
    ja    case_default
    jmp   *jt(,%eax,4)

case0:
    movl $10, %edx
    jmp  done_jt
case1:
    movl $20, %edx
    jmp  done_jt
case2:
    movl $30, %edx
    jmp  done_jt
case3:
    movl $40, %edx
    jmp  done_jt
case_default:
    xorl %edx, %edx

done_jt:
    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
