.section .rodata
format: .asciz "%u\n"

.text
.globl main
main:
    pushl %ebx

    movl $7, %eax
    movl $10, %ebx
    movl $4, %ecx

    addl %eax, %ebx
    xchgl %eax, %ebx
    xorl %edx, %edx
    divl %ecx
    incl %eax
    mull %ebx

rezultat:
    pushl %eax
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx

    xorl %eax, %eax
    ret
