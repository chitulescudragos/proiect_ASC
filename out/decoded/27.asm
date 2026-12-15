.globl main
.data
L0:
    .long 8
L1:
    .long -3
L2:
    .long 5
L3:
    .asciz "%d\n"
.bss
L4:
    .space 4
.text
main:
    movl L0, %eax
    cmpl L1, %eax
    jle L5
    movl L1, %eax
L5:
    cmpl L2, %eax
    jle L6
    movl L2, %eax
L6:
    movl %eax, L4
    subl $4, %esp
    pushl L4
    pushl $L3
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
