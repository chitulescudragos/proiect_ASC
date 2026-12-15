.globl main
.section .rodata
L0:
    .asciz "%u\n"
.text
main:
    subl $4, %esp
    movl $37, %eax
    andl $1, %eax
    pushl %eax
    pushl $L0
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
