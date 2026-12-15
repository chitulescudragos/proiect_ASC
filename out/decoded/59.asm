.globl main
.section .rodata
L0:
    .asciz "%u\n"
.text
main:
    movl $0, %eax
    movb $9, %ah
    movb $14, %al
    subl $4, %esp
    pushl %eax
    pushl $L0
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
