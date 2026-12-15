.globl main
.data
L0:
    .long 1
L1:
    .asciz "%d\n"
.text
main:
    pushal
    movl L0, %eax
    addl $1, %eax
    movl %eax, L0
    popal
    subl $4, %esp
    pushl L0
    pushl $L1
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
