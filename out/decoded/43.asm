.globl main
.section .rodata
L0:
    .asciz "%u\n"
.text
main:
    pushl %ebx
    movl $5, %eax
    movl $3, %ebx
    movl $7, %ecx
    leal (%ebx, %eax, 2), %ebx
    leal (%ecx, %ebx, 2), %ebx
    shrl $1, %ebx
    pushl %ebx
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
