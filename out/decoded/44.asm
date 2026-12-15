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
    addl %ebx, %eax
    addl %ecx, %eax
    shll $4, %eax
    pushl %eax
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
