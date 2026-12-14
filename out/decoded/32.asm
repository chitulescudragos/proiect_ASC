.section .rodata
format:
    .asciz "%u\n"
.text
.globl main
main:
    subl $4, %esp
    movl $37, %eax
    andl $1, %eax
rezultat:
    pushl %eax
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
