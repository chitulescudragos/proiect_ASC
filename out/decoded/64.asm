.globl main
.section .rodata
L0:
    .asciz "%d\n"
.data
L1:
    .long 1245, 342, 543523, 342, 4234, 1245, 543523
.text
main:
    xorl %eax, %eax
    xorl %ecx, %ecx
L2:
    xorl L1(, %ecx, 4), %eax
    incl %ecx
    cmpl $7, %ecx
    jb L2
    subl $4, %esp
    pushl %eax
    pushl $L0
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
