.globl main
.section .rodata
L0:
    .asciz "%u\n"
.text
main:
    pushl %ebx
    movl $53, %eax
    movl $7, %ebx
    movl %eax, %ecx
    shrl $4, %ecx
    movl %ebx, %edx
    shll $4, %edx
    addl %edx, %ecx
    pushl %ecx
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
