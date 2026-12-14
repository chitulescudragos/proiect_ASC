.section .rodata
format: .asciz "%d\n"

.text
.globl main
main:
    pushl %ebx

    movl $11, %eax
    movl $4, %ebx
    movl $21, %ecx

    negl %ecx
    addl %eax, %ecx
    addl %ebx, %ecx

rezultat:
    pushl %ecx
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx

    xorl %eax, %eax
    ret
