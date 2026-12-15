.globl main
.section .rodata
L0:
    .asciz "%u\n"
.text
main:
    pushl %ebx
    movl $10, %eax
    movl $41, %ebx
    movl $2, %ecx
    addl %eax, %ecx
    addl %ebx, %eax
    xorl %edx, %edx
    divl %ecx
    pushl %eax
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
