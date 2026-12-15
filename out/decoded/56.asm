.globl main
.section .rodata
L0:
    .asciz "%u\n"
.data
L1:
    .long 891
.text
main:
    movl L1, %eax
    xorl %ecx, %ecx
    testl %eax, %eax
    je L3
L2:
    movl %eax, %edx
    shrl $1, %edx
    incl %ecx
    andl %edx, %eax
    jne L2
L3:
    subl $4, %esp
    pushl %ecx
    pushl $L0
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
