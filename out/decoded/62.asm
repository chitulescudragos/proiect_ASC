.globl main
.section .rodata
L0:
    .asciz "%u\n"
L1:
    .asciz "Factorialul nu încape în EAX."
.data
L2:
    .long 6
.text
main:
    movl L2, %eax
    movl %eax, %ecx
    movl $1, %eax
    cmpl $1, %ecx
    jbe L4
L3:
    mull %ecx
    jb L5
    decl %ecx
    cmpl $1, %ecx
    ja L3
L4:
    subl $4, %esp
    pushl %eax
    pushl $L0
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
L5:
    subl $8, %esp
    pushl $L1
    call puts
    addl $12, %esp
    movl $1, %eax
    ret
