.data
v:          .long 1245, 342, 543523, 342, 4234, 1245, 543523
.equ n, (. - v) / 4

.section .rodata
format:     .asciz "%d\n"

.text
.globl main
main:
    xorl %eax, %eax
    xorl %ecx, %ecx

parcurge:
    xorl v(,%ecx,4), %eax
    incl %ecx
    cmpl $n, %ecx
    jb parcurge

rezultat:
    subl $4, %esp
    pushl %eax
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
