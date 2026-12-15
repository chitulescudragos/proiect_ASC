.globl main
.section .rodata
L0:
    .asciz "%u\n"
.text
main:
    pushl %ebx
    movl $7, %eax
    movl $10, %ebx
    movl $4, %ecx
    addl %eax, %ebx
    xchgl %eax, %ebx
    xorl %edx, %edx
    divl %ecx
    incl %eax
    mull %ebx
    pushl %eax
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
