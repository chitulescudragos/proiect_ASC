.globl main
.section .rodata
L0:
    .asciz "%u\n"
.text
main:
    pushl %ebx
    movl $100000, %eax
    movl $90000, %ebx
    movl $200, %ecx
    imull %ecx, %ecx
    mull %ebx
    divl %ecx
    pushl %eax
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
