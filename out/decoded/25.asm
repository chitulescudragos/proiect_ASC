.globl main
.data
L0:
    .long 99
L1:
    .long 7
L2:
    .long 16
L3:
    .asciz "div, mul = %u\nshr, shl = %u\n"
.bss
L4:
    .space 4
L5:
    .space 4
.text
main:
    movl L0, %eax
    xorl %edx, %edx
    divl L2
    movl %eax, %ecx
    movl L1, %eax
    mull L2
    addl %ecx, %eax
    movl %eax, L4
    movl L0, %eax
    movl L1, %edx
    shrl $4, %eax
    shll $4, %edx
    addl %edx, %eax
    movl %eax, L5
    pushl L5
    pushl L4
    pushl $L3
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
