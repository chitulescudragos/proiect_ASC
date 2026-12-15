.globl main
.section .rodata
L0:
    .long 479001600
L1:
    .long 1000000000
L2:
    .asciz "%u.%09u\n"
.text
main:
    pushl %ebx
    pushl %esi
    movl $1, %eax
    movl %eax, %ebx
    movl L0, %eax
    movl %eax, %esi
    movl $1, %ecx
L3:
    mull %ebx
    divl %ecx
    addl %eax, %esi
    incl %ecx
    cmpl $12, %ecx
    jbe L3
    movl %esi, %eax
    popl %esi
    popl %ebx
    xorl %edx, %edx
    divl L0
    movl %eax, %ecx
    movl %edx, %eax
    mull L1
    divl L0
    pushl %eax
    pushl %ecx
    pushl $L2
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
