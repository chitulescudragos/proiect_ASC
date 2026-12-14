.section .rodata
format: .asciz "%u\n"

.text
.globl main
main:
    pushl %ebx

    movl $100000, %eax
    movl $90000, %ebx
    movl $200, %ecx

    imull %ecx, %ecx
    mull %ebx
    divl %ecx

rezultat:
    pushl %eax
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx

    xorl %eax, %eax
    ret
