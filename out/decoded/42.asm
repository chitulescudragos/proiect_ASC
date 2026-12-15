.globl main
.section .rodata
L0:
    .asciz "%d\n"
.text
main:
    pushl %ebx
    movl $11, %eax
    movl $4, %ebx
    movl $21, %ecx
    negl %ecx
    addl %eax, %ecx
    addl %ebx, %ecx
    pushl %ecx
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
