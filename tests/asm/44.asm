.section .rodata
format: .asciz "%u\n"

.text
.globl main
main:
    pushl %ebx

    movl $5, %eax
    movl $3, %ebx
    movl $7, %ecx

    addl %ebx, %eax
    addl %ecx, %eax
    shll $4, %eax

rezultat:
    pushl %eax
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx

    xorl %eax, %eax
    ret
