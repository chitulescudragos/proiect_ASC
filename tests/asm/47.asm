.section .rodata
format: .asciz "%u\n"

.text
.globl main
main:
    pushl %ebx

    movl $10, %eax
    movl $41, %ebx
    movl $2, %ecx

    addl %eax, %ecx
    addl %ebx, %eax
    xorl %edx, %edx
    divl %ecx

rezultat:
    pushl %eax
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx

    xorl %eax, %eax
    ret
