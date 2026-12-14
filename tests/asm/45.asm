.section .rodata
format: .asciz "%u\n"

.text
.globl main
main:
    pushl %ebx

    movl $53, %eax
    movl $7, %ebx

    movl %eax, %ecx
    shrl $4, %ecx
    movl %ebx, %edx
    shll $4, %edx
    addl %edx, %ecx

rezultat:
    pushl %ecx
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx

    xorl %eax, %eax
    ret
