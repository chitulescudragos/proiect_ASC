.globl main
.section .rodata
L0:
    .asciz "DA"
L1:
    .asciz "NU"
.data
L2:
    .long 45
.text
main:
    movl L2, %eax
    xorl %edx, %edx
L3:
    shrl $1, %eax
    rcll $1, %edx
    testl %eax, %eax
    jne L3
    movl $L0, %ecx
    cmpl L2, %edx
    je L4
    movl $L1, %ecx
L4:
    subl $8, %esp
    pushl %ecx
    call puts
    addl $12, %esp
    xorl %eax, %eax
    ret
