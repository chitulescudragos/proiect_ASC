.globl main
.section .rodata
L0:
    .asciz "%u\n"
.text
main:
    subl $4, %esp
    movl $44, %eax
    movl %eax, %edx
    decl %edx
    andl %edx, %eax
    pushl %eax
    pushl $L0
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
