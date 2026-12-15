.globl main
.section .rodata
L0:
    .asciz "%u\n"
.text
main:
    subl $4, %esp
    movl $1234, %eax
    xorl %eax, %eax
    pushl %eax
    pushl $L0
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
