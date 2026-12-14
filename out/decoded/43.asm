.section .rodata
format:
    .asciz "%u\n"
.text
.globl main
main:
    pushl %ebx
    movl $5, %eax
    movl $3, %ebx
    movl $7, %ecx
    leal (%ebx, %eax, 2), %ebx
    leal (%ecx, %ebx, 2), %ebx
    shrl $1, %ebx
rezultat:
    pushl %ebx
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
